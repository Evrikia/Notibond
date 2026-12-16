"""Export only technical source health, without story or user data."""

import argparse
import sys
from collections import defaultdict
from csv import writer
from datetime import UTC, datetime

from server.db import LANG, NAMES, engine, health, select, sources
from server.recommend import coverage


def timestamp(t):
    return datetime.fromtimestamp(t, UTC).isoformat() if t else ""


def directory(rows, path):
    """Write an alphabetical index from the same check as the CSV."""
    feeds = defaultdict(list)
    active = [r for r in rows if r["active"]]
    for source in active:
        feeds[source["country"]].append(source)
    languages = {lang for r in active for lang in r["languages"]}
    count = sum(r["total"] or 0 for r in rows)
    stamp = datetime.now(UTC).strftime("%d %B %Y at %H:%M UTC")
    with open(path, "w", encoding="utf-8") as file:
        print("# Active news coverage", file=file)
        print(
            f"\nChecked on {stamp}. The database held {count:,} visible articles. "
            f"Of {len(rows)} registered feeds, **{len(active)} were active** across "
            f"**{len(feeds)} countries and territories** in **{len(languages)} article languages**.",
            file=file,
        )
        print(
            "\nCountries refer to the publisher’s location. Each active feed had a successful check within 48 hours, "
            "fewer than three consecutive failures and a visible article published within seven days. "
            "Some publishers offer several language editions. See [the full status report](coverage.csv) for individual endpoints and errors.",
            file=file,
        )
        print(
            "\n| Country or territory | Feeds | Languages | Active publishers |",
            file=file,
        )
        print("| --- | ---: | --- | --- |", file=file)
        for code, group in sorted(feeds.items(), key=lambda p: NAMES[p[0]]):
            langs = sorted({LANG[k] for r in group for k in r["languages"]})
            names = sorted(
                {r["name"].replace("|", "&#124;") for r in group}, key=str.casefold
            )
            print(
                f"| {NAMES[code]} | {len(group)} | {', '.join(langs)} | {', '.join(names)} |",
                file=file,
            )
        print("\n## Countries and territories without an active feed", file=file)
        print(
            "\n" + ", ".join(sorted(NAMES[k] for k in NAMES if k not in feeds)) + ".",
            file=file,
        )
        print(
            "\nAvailability changes as feeds update. The app’s Source coverage panel shows the current list.",
            file=file,
        )


def export(out, directory_path=None):
    with engine.connect() as c:
        rows = coverage(c)["sources"]
        if directory_path:
            directory(rows, directory_path)
        info = {
            r.id: r
            for r in c.execute(
                select(sources.c.id, sources.c.url, health.c.error).join(health)
            )
        }
        csv = writer(out, lineterminator="\n")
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
                "languages",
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
                    " ".join(row["languages"]),
                ]
            )


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument(
        "--directory", help="Also write a Markdown country index to this path"
    )
    export(sys.stdout, args.parse_args().directory)
