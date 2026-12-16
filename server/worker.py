import asyncio
import json
import logging
import os
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime

from rapidfuzz import fuzz
from rapidfuzz import process as ratios
from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError

from server.db import (
    activity,
    articles,
    engine,
    events,
    health,
    jobs,
    mentions,
    migrate,
    notifications,
    now,
    preferences,
    sessions,
    sources,
    sqlite,
    translations,
    write_transaction,
)
from server.network import Collector
from server.process import normalize, parse_items, process
from server.registry import regional_endpoints, validate_regional

REGIONAL = regional_endpoints()


def claim():
    with engine.begin() as c:
        t = now()
        stmt = (
            select(sources, health)
            .join(health)
            .where(sources.c.enabled == 1, health.c.due <= t)
            .order_by(health.c.due, sources.c.id)
            .limit(1)
        )
        if not sqlite:
            stmt = stmt.with_for_update(skip_locked=True)
        row = c.execute(stmt).mappings().first()
        if not row:
            return
        if not c.execute(
            health.update()
            .where(health.c.source == row.id, health.c.due <= t)
            .values(due=t + 300)
        ).rowcount:
            return
        jid = c.execute(
            jobs.insert().values(source=row.id, started=t, status="running")
        ).inserted_primary_key[0]
        return dict(row), jid


class EventIndex:
    """Compare titles within the time window, using a token index for partial matches."""

    def __init__(self, rows):
        self.sorted_titles = []
        self.rows = []
        self.postings = defaultdict(list)
        for row in rows:
            self.add(row.id, row.title, row.published)

    def add(self, eid, title, published):
        normalized = normalize(title)
        words = normalized.split()
        index = len(self.rows)
        self.rows.append((eid, normalized, published))
        self.sorted_titles.append(" ".join(sorted(words)))
        for word in set(words):
            self.postings[word].append(index)

    def match(self, article):
        text = normalize(article["title"])
        words = text.split()
        t = article["published"]
        # Sorting once at insertion preserves the original token_sort_ratio rule.
        first = len(self.rows)
        for _, _, index in ratios.extract_iter(
            " ".join(sorted(words)),
            self.sorted_titles,
            scorer=fuzz.ratio,
            score_cutoff=83,
        ):
            if abs(t - self.rows[index][2]) <= 129600:
                first = index
                break
        if len(set(words)) >= 5:
            overlap = defaultdict(int)
            for word in set(words):
                for index in self.postings.get(word, ()):
                    if index >= first:
                        break
                    overlap[index] += 1
                    if overlap[index] == 5:
                        _, title, pub = self.rows[index]
                        if (
                            abs(t - pub) <= 129600
                            and fuzz.token_set_ratio(text, title) >= 87
                        ):
                            first = index
        return self.rows[first][0] if first < len(self.rows) else None


def store_items(c, items):
    if not items:
        return 0
    recent = None
    added = 0
    for a, geo in items:
        row = c.execute(
            select(
                articles.c.id,
                articles.c.digest,
                articles.c.source,
                articles.c.event,
                articles.c.url,
            ).where((articles.c.url == a["url"]) | (articles.c.digest == a["digest"]))
        ).first()
        if row and row.source != a["source"]:
            continue
        if row and row.digest == a["digest"]:
            if row.url == a["url"]:
                c.execute(
                    articles.update()
                    .where(articles.c.id == row.id)
                    .values(
                        image=a["image"], language=a["language"], category=a["category"]
                    )
                )
            continue
        try:
            with c.begin_nested():
                if row:
                    aid = row.id
                    c.execute(articles.update().where(articles.c.id == aid).values(**a))
                    for tbl in [mentions, translations]:
                        c.execute(tbl.delete().where(tbl.c.article == aid))
                else:
                    if recent is None:
                        recent = EventIndex(
                            c.execute(
                                select(events)
                                .where(events.c.published > now() - 259200)
                                .order_by(events.c.published.desc())
                                .limit(4500)
                            )
                        )
                    eid = recent.match(a)
                    if not eid:
                        eid = c.execute(
                            events.insert().values(
                                title=a["title"], published=a["published"]
                            )
                        ).inserted_primary_key[0]
                    aid = c.execute(
                        articles.insert().values(event=eid, **a)
                    ).inserted_primary_key[0]
                if geo:
                    c.execute(
                        mentions.insert(), [dict(article=aid, country=k) for k in geo]
                    )
            if not row:
                added += 1
                recent.add(eid, a["title"], a["published"])
        except IntegrityError:
            continue
    return added


def parse_batch(raw, s):
    items = []
    rows = list(parse_items(raw, s))[:200]
    if not rows:
        raise ValueError("No recognizable items")
    for d in rows:
        try:
            items.append(process(d, s))
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            continue
    if s["url"] in REGIONAL:
        items = validate_regional(items, s)
    return items, len(rows)


def finish(s, jid, items=(), received=0, headers=None, error=None, unchanged=False):
    t = now()
    with write_transaction() as c:
        sid = s["id"]
        src = c.execute(select(sources).where(sources.c.id == sid)).mappings().one()
        if src["url"] != s["url"] or not src["enabled"]:
            c.execute(
                jobs.update()
                .where(jobs.c.id == jid)
                .values(status="cancelled", finished=t)
            )
            return
        added = store_items(c, items)
        vals = dict(
            attempts=s["attempts"] + 1,
            received=s["received"] + received,
            parsed=s["parsed"] + len(items),
        )
        if error:
            msg = (type(error).__name__ + " " + str(error))[:220]
            retry = getattr(error, "retry", "")
            try:
                retry = int(retry)
            except ValueError:
                try:
                    retry = int(parsedate_to_datetime(retry).timestamp() - t)
                except Exception:
                    retry = 0
            wait = max(retry, min(86400, src["interval"] * 2 ** min(7, s["failures"])))
            vals.update(failures=s["failures"] + 1, error=msg)
            status = "error"
        else:
            wait = (
                src["interval"]
                if added
                else min(src["interval"] * 6, max(s["delay"] * 1.4, src["interval"]))
            )
            msg = None if unchanged or items else "No recent items with valid dates"
            status = "unchanged" if unchanged else "ok" if items else "inactive"
            vals.update(
                successes=s["successes"] + 1,
                last_ok=t,
                failures=0,
                error=msg,
                delay=int(wait),
            )
            if not unchanged:
                vals.update(
                    etag=headers.get("etag"), modified=headers.get("last-modified")
                )
            if items:
                c.execute(
                    sources.update().where(sources.c.id == sid).values(verified=1)
                )
        vals.update(due=t + int(wait) + random.randint(0, 40))
        c.execute(health.update().where(health.c.source == sid).values(**vals))
        c.execute(
            jobs.update()
            .where(jobs.c.id == jid)
            .values(finished=t, status=status, added=added, message=msg)
        )
        print(
            json.dumps(dict(publisher=s["name"], status=status, new=added, error=msg)),
            flush=True,
        )


async def collect(net, s, jid, pool):
    headers = {
        key: s[k]
        for key, k in [("If-None-Match", "etag"), ("If-Modified-Since", "modified")]
        if s.get(k)
    }
    try:
        status, hd, raw = await asyncio.wait_for(net.get(s["url"], headers), 60)
        items, n = (
            await asyncio.to_thread(parse_batch, raw, s) if status == 200 else ([], 0)
        )
        args = (items, n, hd, None, status == 304)
    except Exception as e:
        args = ([], 0, None, e)
    await asyncio.get_running_loop().run_in_executor(pool, finish, s, jid, *args)


def maintenance():
    t = now()
    with engine.begin() as c:
        c.execute(
            jobs.update()
            .where(jobs.c.status == "running", jobs.c.started < t - 300)
            .values(status="expired", finished=t)
        )
        for tbl, cond in [
            (jobs, jobs.c.started < t - 2592000),
            (sessions, sessions.c.expires < t),
            (notifications, notifications.c.created < t - 2592000),
            (
                activity,
                (activity.c.saved == 0)
                & (activity.c.seen < t - 7776000)
                & (activity.c.opened < t - 7776000),
            ),
            (
                articles,
                (
                    articles.c.published
                    < t - int(os.getenv("RETENTION_DAYS", "90")) * 86400
                )
                & ~exists(
                    select(activity.c.article).where(
                        activity.c.article == articles.c.id, activity.c.saved > 0
                    )
                ),
            ),
            (
                events,
                ~exists(select(articles.c.id).where(articles.c.event == events.c.id)),
            ),
        ]:
            c.execute(tbl.delete().where(cond))
        for uid, p in c.execute(select(preferences)):
            settings = json.loads(p)
            if not settings.get("notify"):
                continue
            prev = (
                c.scalar(
                    select(func.max(notifications.c.created)).where(
                        notifications.c.user == uid
                    )
                )
                or t - 86400
            )
            if prev > t - 86400:
                continue
            stmt = (
                select(func.count())
                .select_from(articles.join(sources))
                .where(articles.c.updated > prev, articles.c.hidden == 0)
            )
            for field, k in [
                (sources.c.country, "countries"),
                (articles.c.category, "categories"),
            ]:
                if settings.get(k):
                    stmt = stmt.where(field.in_(settings[k]))
            count = c.scalar(stmt)
            if count:
                c.execute(
                    notifications.insert().values(
                        user=uid,
                        created=t,
                        message=f"{count} new stories in your daily briefing.",
                    )
                )


async def main(once=False):
    migrate()
    net = Collector()
    pool = ThreadPoolExecutor(1)

    async def cycle():
        while True:
            try:
                claimable = await asyncio.get_running_loop().run_in_executor(
                    pool, claim
                )
                if claimable:
                    await collect(net, *claimable, pool)
                elif once:
                    return
                else:
                    await asyncio.sleep(10)
            except Exception:
                logging.exception("Collector failure")
                if once:
                    raise
                await asyncio.sleep(15)

    async def cleanup():
        while True:
            try:
                await asyncio.get_running_loop().run_in_executor(pool, maintenance)
            except Exception:
                logging.exception("Maintenance failure")
            if once:
                return
            await asyncio.sleep(3600)

    try:
        await asyncio.gather(
            cleanup(), *(cycle() for _ in range(int(os.getenv("CONCURRENCY", "6"))))
        )
    finally:
        await net.http.aclose()


if __name__ == "__main__":
    asyncio.run(main("--once" in __import__("sys").argv))
