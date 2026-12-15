"""Daily discovery from a curated directory of publisher home pages. Never auto-enroll."""

import asyncio
import csv
import logging
import sys
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from sqlalchemy.exc import IntegrityError

from server.db import candidates, engine, migrate, now, root, select, sources
from server.network import Collector, public
from server.recommend import coverage


async def scan(net, row):
    try:
        _, _, body = await asyncio.wait_for(net.get(row["url"]), 40)
        doc = BeautifulSoup(body, "html.parser")
        for node in doc.select("link[rel~=alternate][href]"):
            if node.get("type") not in (
                "application/rss+xml",
                "application/atom+xml",
                "application/feed+json",
            ):
                continue
            url = urljoin(row["url"], node["href"])
            public(url)
            if "comment" in url.lower():
                continue
            with engine.begin() as c:
                if not c.scalar(select(sources.c.id).where(sources.c.url == url)):
                    c.execute(
                        candidates.insert().values(
                            country=row["country"],
                            url=url,
                            name=row["name"],
                            found=now(),
                        )
                    )
            return
    except IntegrityError:
        return
    except Exception as exc:
        logging.warning(
            "Discovery unavailable for %s: %s", row["name"], type(exc).__name__
        )


async def run():
    migrate()
    stamp = root / "data" / "discovery.checked"
    if stamp.exists() and "--once" not in sys.argv:
        await asyncio.sleep(max(0, float(stamp.read_text()) + 86400 - now()))
    net = Collector()
    try:
        while True:
            with engine.connect() as c:
                stats = coverage(c)["countries"]
            with (root / "discovery.csv").open() as file:
                queue = [
                    row
                    for row in csv.DictReader(file)
                    if stats[row["country"]]["needs_sources"]
                ]
            for i in range(0, len(queue), 3):
                await asyncio.gather(*(scan(net, r) for r in queue[i : i + 3]))
            stamp.write_text(str(now()))
            if "--once" in sys.argv:
                return
            await asyncio.sleep(86400)
    finally:
        await net.http.aclose()


if __name__ == "__main__":
    asyncio.run(run())
