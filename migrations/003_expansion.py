import csv

from server.db import create_source, root


def upgrade(c):
    for r in csv.DictReader((root / "more.csv").open()):
        r["interval"] = int(r["interval"])
        create_source(c, r)
