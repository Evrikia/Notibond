import csv

from server.db import (
    CATS,
    LANG,
    NAMES,
    categories,
    countries,
    create_source,
    languages,
    meta,
    root,
)


def upgrade(conn):
    meta.create_all(conn)
    for table, values in [
        (countries, NAMES),
        (languages, LANG),
        (categories, {x: x for x in CATS}),
    ]:
        conn.execute(table.insert(), [dict(code=k, name=v) for k, v in values.items()])
    with (root / "sources.csv").open() as f:
        for r in csv.DictReader(f):
            r["interval"] = int(r["interval"])
            create_source(conn, r)
