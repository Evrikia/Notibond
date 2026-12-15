"""Export only technical source health, without story or user data."""

import sys
from csv import writer
from datetime import datetime, timezone

from server.db import engine, health, select, sources
from server.recommend import coverage


def timestamp(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat() if t else ""


def export(out):
    with engine.connect() as c:
        rows = coverage(c)["sources"]
        info = {
            r.id: r
            for r in c.execute(
                select(sources.c.id, sources.c.url, health.c.error).join(health)
            )
        }
        csv = writer(out)
        csv.writerow(
            [
                "country",
                "publisher",
                "type",
                "endpoint",
                "active",
                "last_success_utc",
                "last_publication_utc",
                "articles",
                "status",
            ]
        )
        for row in sorted(rows, key=lambda r: r["country"]):
            s = info[row["id"]]
            csv.writerow(
                [
                    row["country"],
                    row["name"],
                    row["kind"],
                    s.url,
                    row["active"],
                    timestamp(row["last_ok"]),
                    timestamp(row["latest"]),
                    row["total"] or 0,
                    s.error or ("active" if row["active"] else "pending or stale"),
                ]
            )


if __name__ == "__main__":
    export(sys.stdout)
