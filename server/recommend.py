"""Candidate selection and diversification."""

import json
import math
import random
from collections import Counter

from sqlalchemy import and_, exists, func

from server.db import (
    CATS,
    LANG,
    NAMES,
    activity,
    articles,
    health,
    media,
    mentions,
    now,
    preferences,
    select,
    sources,
)
from server.process import normalize

a, s, h = articles.c, sources.c, health.c


def base():
    return (
        select(
            a.id,
            a.title,
            a.summary,
            a.url,
            a.language,
            a.category,
            a.published,
            a.event,
            a.source,
            s.name.label("publisher"),
            s.kind,
            s.country,
            s.trust,
            media.c.ready.label("photo"),
        )
        .select_from(
            articles.join(sources).outerjoin(
                media,
                and_(media.c.article == a.id, media.c.url == a.image, s.images == 1),
            )
        )
        .where(a.hidden == 0, s.enabled == 1, s.verified == 1)
    )


def decorate(c, rows):
    out = {r["id"]: dict(r, mentions=[], related=0) for r in rows}
    if not out:
        return []
    for aid, code in c.execute(
        select(mentions).where(mentions.c.article.in_(out.keys()))
    ):
        out[aid]["mentions"].append(code)
    counts = dict(
        c.execute(
            select(a.event, func.count())
            .join(sources)
            .where(
                a.event.in_([x["event"] for x in out.values()]),
                a.hidden == 0,
                s.enabled == 1,
                s.verified == 1,
            )
            .group_by(a.event)
        ).all()
    )
    for r in out.values():
        r["related"] = counts.get(r["event"], 1) - 1
    return list(out.values())


def rank(rows, k, seen, prefs, mode, topics=False):
    counts = Counter(x["event"] for x in rows)
    country_supply = Counter(x["country"] for x in rows)
    publisher_supply = Counter(x["source"] for x in rows)

    def quality(x):
        age = max(0, now() - x["published"]) / 3600
        weight = x["trust"] / 100 / (1 + age / 6) ** 1.3
        if mode == "trending":
            return (
                weight
                * (1 + math.log2(counts[x["event"]]))
                * (1 + 0.25 * len(x.get("mentions", [])))
                * (1 + 0.3 * bool(x["photo"]))
            )
        if x["category"] in prefs.get("categories", []):
            weight *= 1.9
        if x["language"] == prefs.get("ui", "en"):
            weight *= 3.5
        if x["id"] in seen:
            weight *= 0.018
        if x["summary"]:
            weight *= 1.9
        if x["photo"]:
            weight *= 1.6
        # Heavy publishers otherwise have more tickets in the random draw.
        supply = (country_supply[x["country"]] * publisher_supply[x["source"]]) ** 0.36
        return weight / supply / random.expovariate(1)

    scored = [(quality(x), x) for x in rows]
    used = Counter()
    output = []
    for i in range(min(k, len(rows))):

        def score(pair, position=i):
            val, x = pair
            if mode == "random":
                val /= (
                    (1 + used[x["country"]]) ** 2
                    * (1 + used[x["source"]])
                    * (1 + used[x["category"]]) ** 0.8
                )
                if position < 3 and x["photo"]:
                    val *= 150
                if position < 3 and x["language"] == prefs.get("ui", "en"):
                    val *= 10
                if position < 3 and x["summary"]:
                    val *= 40
            return val / (1 + used[("event", x["event"])] * 500)

        options = scored
        if mode == "random" and not topics:
            available = {x["country"] for _, x in scored}
            low = min(used[c] for c in available)
            options = [p for p in scored if used[p[1]["country"]] == low]
        best = max(options, key=score)
        scored.remove(best)
        x = best[1]
        used.update([x["country"], x["source"], x["category"], ("event", x["event"])])
        output.append(x)
    return output


def discover(c, f, uid):
    q = base()
    if f.countries:
        q = q.where(
            exists(
                select(mentions.c.article).where(
                    mentions.c.article == a.id, mentions.c.country.in_(f.countries)
                )
            )
            if f.about
            else s.country.in_(f.countries)
        )
    if f.categories:
        q = q.where(a.category.in_(f.categories))
    if f.language:
        q = q.where(a.language == f.language)
    if f.source:
        q = q.where(a.source == f.source)
    if f.start:
        q = q.where(a.published >= f.start)
    if f.end:
        q = q.where(a.published < f.end)
    if f.exclude:
        q = q.where(a.id.not_in(f.exclude))
    for key in normalize(f.query).split()[:8]:
        q = q.where(
            a.search.contains(key, autoescape=True)
            | func.lower(s.name).contains(key, autoescape=True)
        )
    if f.mode == "latest":
        if f.before:
            q = q.where(
                (a.published < f.before)
                | ((a.published == f.before) & (a.id < f.last_id))
            )
        return decorate(
            c,
            c.execute(
                q.order_by(a.published.desc(), a.id.desc()).limit(f.limit)
            ).mappings(),
        )
    if not f.start and not f.end and not f.query:
        q = q.where(a.published >= now() - 2592000)
    q = q.add_columns(
        func.row_number()
        .over(partition_by=s.id, order_by=a.published.desc())
        .label("rn")
    ).subquery()
    rows = [
        dict(r)
        for r in c.execute(
            select(q)
            .where(q.c.rn <= max(30, 200 if f.source or len(f.countries) == 1 else 40))
            .order_by(q.c.rn)
            .limit(4500)
        ).mappings()
    ]
    seen = set(f.seen)
    pref = {"ui": f.ui, "categories": f.preferred}
    if uid:
        seen.update(
            c.scalars(
                select(activity.c.article)
                .where(activity.c.user == uid, activity.c.seen > now() - 604800)
                .limit(5000)
            )
        )
        pref.update(
            json.loads(
                c.scalar(
                    select(preferences.c.settings).where(preferences.c.user == uid)
                )
                or "{}"
            )
        )
    if f.mode == "trending":
        rows = decorate(c, rows)
    return decorate(c, rank(rows, f.limit, seen, pref, f.mode, f.about))


def coverage(c):
    stats = (
        select(
            a.source, func.count().label("total"), func.max(a.published).label("latest")
        )
        .where(a.hidden == 0)
        .group_by(a.source)
        .subquery()
    )
    q = (
        select(
            s.id,
            s.country,
            s.language,
            s.name,
            s.kind,
            s.verified,
            h.last_ok,
            h.failures,
            h.parsed,
            h.received,
            h.attempts,
            h.successes,
            stats.c.total,
            stats.c.latest,
        )
        .join(health)
        .outerjoin(stats, stats.c.source == s.id)
        .where(s.enabled == 1)
    )
    languages = {}
    for sid, lang in c.execute(
        select(a.source, a.language)
        .where(a.hidden == 0)
        .distinct()
        .order_by(a.language)
    ):
        languages.setdefault(sid, []).append(lang)
    rows = [
        dict(
            r,
            languages=languages.get(r.id, []) if r.verified else [],
            total=r.total if r.verified else None,
            latest=r.latest if r.verified else None,
            active=bool(
                r.verified
                and r.latest
                and r.latest > now() - 604800
                and r.last_ok > now() - 172800
                and r.failures < 3
            ),
        )
        for r in c.execute(q).mappings()
    ]
    data = {
        k: dict(
            name=v,
            active=0,
            registered=0,
            articles=0,
            latest=0,
            last_ok=0,
            languages=[],
        )
        for k, v in NAMES.items()
    }
    for r in rows:
        d = data[r["country"]]
        d["registered"] += 1
        d["active"] += r["active"]
        d["articles"] += r["total"] or 0
        for k in ("last_ok", "latest"):
            d[k] = max(d[k], r[k] or 0)
        for lang in r["languages"]:
            if lang not in d["languages"]:
                d["languages"].append(lang)
    for d in data.values():
        d["needs_sources"] = d["active"] < 2 or d["latest"] < now() - 86400
    return dict(countries=data, sources=rows, categories=CATS, languages=LANG)
