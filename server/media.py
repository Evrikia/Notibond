"""Bounded, expiring cache of publisher-provided feed thumbnails."""

import asyncio
import logging
from io import BytesIO

from PIL import Image
from sqlalchemy import func

from server.db import articles, engine, media, migrate, now, root, select, sources
from server.network import Collector

folder = root / "data" / "media"


def pending():
    t = now()
    with engine.begin() as c:
        expired = select(media.c.article).where(media.c.checked < t - 172800)
        for aid in c.scalars(expired):
            (folder / str(aid)).unlink(missing_ok=True)
        c.execute(media.delete().where(media.c.checked < t - 172800))
        repeated = (
            select(articles.c.image)
            .where(articles.c.image != None, articles.c.published > t - 172800)
            .group_by(articles.c.image)
            .having(func.count() > 1)
        )
        q = (
            select(
                articles.c.id,
                articles.c.image,
                articles.c.source,
                func.row_number()
                .over(
                    partition_by=articles.c.source, order_by=articles.c.published.desc()
                )
                .label("rn"),
            )
            .join(sources)
            .where(
                articles.c.image != None,
                articles.c.image.not_in(repeated),
                sources.c.images == 1,
                articles.c.hidden == 0,
                sources.c.enabled == 1,
                articles.c.published > t - 172800,
            )
            .subquery()
        )
        rows = c.execute(
            select(q)
            .outerjoin(media, q.c.id == media.c.article)
            .where(q.c.rn <= 15, (media.c.article == None) | (media.c.url != q.c.image))
            .order_by(q.c.rn)
        ).all()
    for path in folder.iterdir():
        if path.stat().st_mtime < t - 172900:
            path.unlink(missing_ok=True)
    return rows


async def main(once=False):
    migrate()
    folder.mkdir(exist_ok=True)
    net = Collector()
    blocked = set()
    last = 0

    async def get(row):
        aid, url = row.id, row.image
        host = url.split("/")[2]
        ready = 0
        try:
            if host not in blocked:
                _, headers, raw = await asyncio.wait_for(net.get(url), 25)
                im = Image.open(BytesIO(raw))
                if (
                    im.format in ["JPEG", "WEBP", "PNG", "AVIF"]
                    and im.width >= 200
                    and im.height >= 115
                    and im.width * im.height < 20000000
                    and "no-store" not in headers.get("cache-control", "")
                ):
                    im.verify()
                    (folder / str(aid)).write_bytes(raw)
                    ready = 1
        except Exception as exc:
            if "Robots HTTP" in str(exc) or "ProxyError" in type(exc).__name__:
                blocked.add(host)
        with engine.begin() as c:
            c.execute(media.delete().where(media.c.article == aid))
            c.execute(
                media.insert().values(article=aid, url=url, checked=now(), ready=ready)
            )

    try:
        while True:
            try:
                if now() - last > 21600:
                    blocked.clear()
                    last = now()
                rows = pending()
                for n in range(0, len(rows), 8):
                    await asyncio.gather(*(get(r) for r in rows[n : n + 8]))
                if rows:
                    print("Checked", len(rows), "images", flush=True)
                if once:
                    return
            except Exception:
                logging.exception("Media collection failure")
            await asyncio.sleep(90)
    finally:
        await net.http.aclose()


if __name__ == "__main__":
    asyncio.run(main("--once" in __import__("sys").argv))
