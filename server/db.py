"""Shared relational model. Times are UTC epoch seconds throughout."""

import os
import time
from contextlib import contextmanager
from pathlib import Path

import pycountry
from sqlalchemy import (
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    event,
    select,
    text,
)
from sqlalchemy.pool import QueuePool

root = Path(__file__).resolve().parent.parent
url = os.getenv("DATABASE_URL", f"sqlite:///{root}/data/news.db")
engine = create_engine(
    url, pool_pre_ping=True, poolclass=QueuePool, pool_size=8, max_overflow=8
)
sqlite = engine.dialect.name == "sqlite"
if sqlite:

    @event.listens_for(engine, "connect")
    def setup(conn, _):
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")


@contextmanager
def write_transaction():
    """Reserve the SQLite writer before reading rows that inform a write."""
    with engine.begin() as c:
        if sqlite:
            # A deferred reader cannot upgrade a stale WAL snapshot, even
            # with busy_timeout set. Wait for the writer before reading.
            c.exec_driver_sql("BEGIN IMMEDIATE")
        yield c


def now():
    return int(time.time())


meta = MetaData()


def col(name, t=Text, **kw):
    return Column(name, t, **kw)


def pk():
    return col("id", Integer, primary_key=True)


def fk(name, table, key=False):
    return Column(
        name,
        Integer,
        ForeignKey(table + ".id", ondelete="CASCADE"),
        primary_key=key,
        nullable=False,
    )


def num(n, d=0):
    return col(n, Integer, nullable=False, default=d)


def table(n, *args):
    return Table(n, meta, *args)


def code(n, table, primary=False):
    return Column(
        n, String(32), ForeignKey(table + ".code"), nullable=False, primary_key=primary
    )


def registry(name):
    return table(name, col("code", String(32), primary_key=True), col("name"))


countries = registry("countries")
languages = registry("languages")
categories = registry("categories")
sources = table(
    "sources",
    pk(),
    col("name"),
    code("country", "countries"),
    code("language", "languages"),
    col("kind"),
    col("url", unique=True),
    col("format", default="feed"),
    num("interval", 1800),
    num("enabled", 1),
    num("verified"),
    num("images", 1),
    num("trust", 90),
)
health = table(
    "health",
    fk("source", "sources", True),
    num("due"),
    num("last_ok"),
    num("failures"),
    num("attempts"),
    num("successes"),
    num("parsed"),
    num("received"),
    col("error"),
    col("etag"),
    col("modified"),
    num("delay"),
)
jobs = table(
    "jobs",
    pk(),
    fk("source", "sources"),
    num("started"),
    num("finished"),
    col("status"),
    num("added"),
    col("message"),
)
candidates = table(
    "candidates",
    pk(),
    code("country", "countries"),
    col("url", unique=True),
    col("name"),
    num("found"),
    num("dismissed"),
)
events = table("events", pk(), col("title"), num("published"))
articles = table(
    "articles",
    pk(),
    fk("source", "sources"),
    fk("event", "events"),
    col("title"),
    col("summary"),
    col("url", unique=True),
    col("image"),
    code("language", "languages"),
    code("category", "categories"),
    num("published"),
    num("updated"),
    col("digest", unique=True),
    col("search"),
    num("hidden"),
)
mentions = table(
    "mentions", fk("article", "articles", True), code("country", "countries", True)
)
translations = table(
    "translations",
    fk("article", "articles", True),
    code("language", "languages", True),
    col("title"),
    col("summary"),
)
users = table(
    "users",
    pk(),
    col("email", unique=True),
    col("name"),
    col("password"),
    col("avatar"),
    num("admin"),
    num("created"),
)
sessions = table(
    "sessions", col("token", primary_key=True), fk("user", "users"), num("expires")
)
preferences = table("preferences", fk("user", "users", True), col("settings"))
activity = table(
    "activity",
    fk("user", "users", True),
    fk("article", "articles", True),
    num("saved"),
    num("opened"),
    num("seen"),
)
notifications = table(
    "notifications",
    pk(),
    fk("user", "users"),
    col("message"),
    num("created"),
    num("read"),
)
reports = table(
    "reports",
    pk(),
    fk("article", "articles"),
    col("reason"),
    num("created"),
    num("resolved"),
)
versions = table("versions", num("version"))
for tbl, fields in [
    (articles, ["published"]),
    (articles, ["source", "published"]),
    (articles, ["category", "published"]),
    (articles, ["language", "published"]),
    (articles, ["event"]),
    (mentions, ["country", "article"]),
    (events, ["published"]),
    (health, ["due"]),
    (sessions, ["expires"]),
    (activity, ["article"]),
    (activity, ["user", "opened"]),
    (jobs, ["started"]),
    (notifications, ["user", "created"]),
]:
    Index("idx_" + tbl.name + "_" + "_".join(fields), *[tbl.c[x] for x in fields])
CATS = [
    "Politics",
    "Economics",
    "Technology",
    "Science",
    "Education",
    "Culture",
    "Sports",
    "Health",
    "Environment",
    "Business",
    "International relations",
    "General",
]
NAMES = {c.alpha_2: c.name for c in pycountry.countries}
NAMES.update(
    TR="Türkiye",
    TW="Taiwan",
    RU="Russia",
    VN="Vietnam",
    KR="South Korea",
    KP="North Korea",
    IR="Iran",
    TZ="Tanzania",
    MD="Moldova",
    SY="Syria",
    BO="Bolivia",
    PS="Palestine",
    LA="Laos",
    VE="Venezuela",
    CD="DR Congo",
    BN="Brunei",
    CZ="Czechia",
    XK="Kosovo",
    FM="Micronesia",
    VG="British Virgin Islands",
    VI="US Virgin Islands",
)
LANG = {c.alpha_2: c.name for c in pycountry.languages if hasattr(c, "alpha_2")}
LANG["und"] = "Unknown"


def create_source(c, values):
    sid = c.execute(sources.insert().values(**values)).inserted_primary_key[0]
    c.execute(health.insert().values(source=sid))
    return sid


def migrate():
    (root / "data").mkdir(exist_ok=True)
    with engine.begin() as c:
        if not sqlite:
            c.execute(text("SELECT pg_advisory_xact_lock(541432)"))
        versions.create(c, checkfirst=True)
        current = c.scalar(select(versions.c.version)) or 0
        for file in sorted((root / "migrations").glob("*.py")):
            version = int(file.stem.split("_")[0])
            if version > current:
                import runpy

                runpy.run_path(str(file))["upgrade"](c)
                c.execute(versions.delete())
                c.execute(versions.insert().values(version=version))


media = table(
    "media", fk("article", "articles", True), col("url"), num("ready"), num("checked")
)
if __name__ == "__main__":
    migrate()
