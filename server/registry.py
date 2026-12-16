"""Add reviewed publisher feeds without disturbing prior operator decisions."""

import csv
from collections import defaultdict
from urllib.parse import urlsplit

from sqlalchemy import select

from server.db import LANG, NAMES, candidates, create_source, health, now, root, sources
from server.network import public


def endpoint(url):
    p = urlsplit(url)
    return (p.hostname or "").lower().removeprefix("www."), p.path.rstrip("/"), p.query


def register(c, path):
    known = {endpoint(url) for url in c.scalars(select(sources.c.url))}
    pending = {endpoint(row.url): row for row in c.execute(select(candidates))}
    added = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            url = row["url"]
            public(url)
            key = endpoint(url)
            if key in known or (key in pending and pending[key].dismissed):
                continue
            seconds = int(row["interval"])
            if (
                row["country"] not in NAMES
                or row["language"] not in LANG
                or row["kind"]
                not in {"Public", "Commercial", "Independent", "Government"}
                or not 600 <= seconds <= 604800
                or not row["name"].strip()
            ):
                raise ValueError(f"Invalid source record: {url}")
            # A new publisher starts with text and original links. Enable pictures
            # separately after checking the publisher's reuse policy.
            sid = create_source(c, dict(row, interval=seconds, images=0))
            added[url] = sid
            known.add(key)
            if key in pending:
                c.execute(
                    candidates.update()
                    .where(candidates.c.id == pending[key].id)
                    .values(dismissed=1)
                )
    return added


def schedule_regional(c, path):
    """Schedule first checks gradually, one per country before secondary feeds."""

    ids = register(c, path)
    queue = defaultdict(list)
    for sid, code in c.execute(
        select(sources.c.id, sources.c.country)
        .where(sources.c.id.in_(ids.values()))
        .order_by(sources.c.id)
    ):
        queue[code].append(sid)
    start = now()
    order = [
        group[i]
        for i in range(max(map(len, queue.values()), default=0))
        for group in queue.values()
        if i < len(group)
    ]
    for index, sid in enumerate(order):
        c.execute(
            health.update().where(health.c.source == sid).values(due=start + index * 30)
        )
    return ids


def regional_endpoints():
    with (root / "regional.csv").open(encoding="utf-8") as f:
        return frozenset(row["url"] for row in csv.DictReader(f))


def validate_regional(items, source):
    """Only accept same-publisher article links for feeds awaiting their first success."""

    host = endpoint(source["url"])[0]
    valid = {}
    for a, geo in items:
        article_host, path, query = endpoint(a["url"])
        if article_host != host and not article_host.endswith("." + host):
            continue
        if not (path or query) or endpoint(a["url"]) == endpoint(source["url"]):
            continue
        valid[a["url"]] = (a, geo)
    if not source.get("verified"):
        recent = {
            a["digest"] for a, _ in valid.values() if a["published"] > now() - 604800
        }
        if len(recent) < 2:
            raise ValueError("Awaiting two distinct recent stories on publisher domain")
    return list(valid.values())
