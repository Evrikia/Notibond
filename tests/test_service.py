"""Isolated test database. No records are inserted into the running site."""

import os
import tempfile
from pathlib import Path

tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + str(Path(tmp.name) / "test.db")
os.environ["SECURE_COOKIE"] = "0"
import asyncio
from email.utils import formatdate

import pytest
from fastapi.testclient import TestClient

from server.api import app, cache, rates
from server.db import (
    articles,
    candidates,
    engine,
    health,
    meta,
    now,
    select,
    sources,
    users,
)
from server.discovery import scan
from server.network import addresses, public
from server.process import canonical, process, timezone
from server.recommend import rank
from server.worker import claim, finish, maintenance, parse_batch, store_items

headers = {"X-Notibond": "1"}


@pytest.fixture
def client():
    rates.clear()
    cache.clear()
    meta.drop_all(engine)
    with TestClient(app, headers=headers) as c:
        yield c


def seed(c):
    s = dict(c.execute(select(sources).where(sources.c.id == 1)).mappings().first())
    c.execute(sources.update().values(verified=1))
    d = dict(
        title="Japan approves education plan in Tokyo",
        summary="Schools are set to open in the autumn.",
        url="https://example.org/story?utm_source=feed#x",
        published=formatdate(now() - 100),
        language="en",
    )
    a, m = process(d, s)
    assert m == ["JP"] and a["category"] == "Education"
    assert store_items(c, [(a, m)]) == 1
    return d, s


def test_dedupe_update_cluster_and_geo(client):
    with engine.begin() as c:
        d, s = seed(c)
        assert not store_items(c, [process(d, s)])
        d["summary"] = "New plans for a school year"
        store_items(c, [process(d, s)])
        assert c.scalar(select(articles.c.summary)) == d["summary"]
        s = dict(c.execute(select(sources).where(sources.c.id == 2)).mappings().one())
        d.update(url="https://example.net/two", summary="Different reporting")
        assert store_items(c, [process(d, s)]) == 1
        assert len(set(c.scalars(select(articles.c.event)))) == 1
    for about, expected in [(True, 2), (False, 1)]:
        res = client.post(
            "/api/discover", json=dict(countries=["JP"], about=about)
        ).json()
        assert len(res) == expected and res[0]["related"] == 1
    assert (
        client.post(
            "/api/discover", json={"mode": "latest", "categories": ["Sports"]}
        ).json()
        == []
    )
    assert (
        len(
            client.post(
                "/api/discover", json={"mode": "trending", "query": "TOKYO"}
            ).json()
        )
        == 2
    )


def test_claim_and_recover(client):
    s, jid = claim()
    finish(s, jid, error=ValueError("offline"))
    with engine.begin() as c:
        h = c.execute(select(health).where(health.c.source == s["id"])).first()
        assert h.failures == 1 and h.due >= now() + 1100
        c.execute(health.update().values(due=now() + 999))
        c.execute(health.update().where(health.c.source == s["id"]).values(due=0))
    s, jid = claim()
    raw = f'<rss version="2.0"><channel><item><title>Science and space</title><description>&lt;b&gt;Research&lt;/b&gt;</description><link>https://example.org/news</link><pubDate>{formatdate(now() - 30)}</pubDate></item></channel></rss>'.encode()
    items, n = parse_batch(raw, s)
    assert items[0][0]["summary"] == "Research"
    finish(s, jid, items, n, {"etag": "v1"})
    with engine.connect() as c:
        h = c.execute(select(health).where(health.c.source == s["id"])).first()
        assert h.failures == 0 and h.etag == "v1" and h.parsed == 1
    maintenance()
    assert client.get("/health").json()["collector"] == "recent"
    assert client.get("/metrics").status_code == 200


def test_parsers(client):
    with engine.connect() as c:
        s = dict(c.execute(select(sources)).mappings().first())
    for fmt, raw in [
        (
            "json",
            '{"articles":[{"title":"A headline","url":"https://example.org/","publishedAt":"TIME"}]}',
        ),
        (
            "sitemap",
            "<urlset><url><loc>https://example.org/</loc><news><title>A headline</title><publication_date>TIME</publication_date></news></url></urlset>",
        ),
        (
            "metadata",
            '<script type="application/ld+json">{"headline":"A headline","datePublished":"TIME"}</script>',
        ),
        (
            "feed",
            '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>A headline</title><updated>TIME</updated><link href="https://example.org/"/></entry></feed>',
        ),
    ]:
        s["format"] = fmt
        from datetime import datetime

        items, n = parse_batch(
            raw.replace("TIME", datetime.now(timezone.utc).isoformat()).encode(), s
        )
        assert items[0][0]["title"] == "A headline"


def test_access_and_account(client):
    with engine.begin() as c:
        seed(c)
    assert client.get("/api/admin").status_code == 401
    assert (
        client.post(
            "/api/report/1", json={"reason": "abc"}, headers={"x-notibond": "0"}
        ).status_code
        == 403
    )
    cred = {"email": "news@example.org", "password": "a long phrase"}
    assert client.post("/api/auth/register", json=cred).is_success
    assert client.post("/api/auth/register", json=cred).status_code == 409
    assert client.get("/api/admin").status_code == 403
    assert client.put("/api/settings", json={"countries": ["JP"]}).is_success
    for action in ["save", "opened"]:
        assert client.post(
            "/api/activity", json=dict(action=action, ids=[1])
        ).is_success
    client.post("/api/logout")
    assert client.get("/api/me").json() is None
    assert client.post("/api/auth/login", json=cred).is_success
    data = client.get("/api/export").json()
    assert data["saved"] == data["history"] and len(data["saved"]) == 1
    assert data["settings"]["countries"] == ["JP"] and "password" not in data
    client.post("/api/activity", json=dict(action="clear", ids=[]))
    assert not client.get("/api/me").json()["history"]
    with engine.begin() as c:
        c.execute(users.update().values(admin=1))
    assert client.get("/api/admin").status_code == 200
    assert client.post("/api/report/1", json={"reason": "test"}).is_success
    assert client.post("/api/admin/hide/1").is_success
    assert client.post("/api/discover", json={}).json() == []
    assert client.post(
        "/api/security/password", json={**cred, "new_password": "different phrase"}
    ).is_success
    assert client.post("/api/security/delete", json=cred).status_code == 400
    assert client.post(
        "/api/security/delete", json={"password": "different phrase"}
    ).is_success
    assert client.get("/api/me").json() is None


def test_balance():
    rows = [
        dict(
            id=k,
            event=k,
            category="Culture",
            country=country,
            published=now() - k,
            source=k,
            photo=1,
            trust=90,
            language="en",
            summary="summary",
        )
        for k, country in enumerate(["AM"] * 3 + ["JP"] * 3 + ["FR"] * 3 + ["BR"] * 200)
    ]
    chosen = rank(rows, 12, set(), {}, "random")
    for k in range(0, 12, 4):
        assert len(set(x["country"] for x in chosen[k : k + 4])) == 4


def test_input(client):
    for endpoint in [
        "http://example.org",
        "https://u:p@example.org/",
        "https://example.org:8000",
    ]:
        with pytest.raises(ValueError):
            public(endpoint)
    for addr in ["127.0.0.1", "::1", "192.168.1.1"]:
        with pytest.raises(ValueError):
            addresses(addr)
    assert (
        canonical("https://example.org/story?a=1&utm_medium=test#x")
        == "https://example.org/story?a=1"
    )
    assert client.post("/api/discover", json=dict(limit=10000)).status_code == 422
    assert client.get("/api/coverage").json()["countries"]["AM"]["needs_sources"]


def test_discovery(client):
    class Net:
        async def get(self, url):
            return (
                200,
                {},
                b'<link rel="alternate" type="application/rss+xml" href="/feed">',
            )

    for _ in range(2):
        asyncio.run(
            scan(Net(), dict(country="AM", name="Local", url="https://example.org"))
        )
    with engine.connect() as c:
        assert c.scalars(select(candidates.c.url)).all() == ["https://example.org/feed"]


def test_expansion_is_idempotent_and_respects_admin_settings(client, tmp_path):
    from server.db import root
    from server.registry import register

    with engine.begin() as c:
        assert register(c, root / "international.csv") == {}
        assert len(c.scalars(select(sources.c.country).distinct()).all()) >= 147
        url = "https://example.org/feed"
        c.execute(
            candidates.insert().values(
                country="AM", name="Example", url=url, found=now()
            )
        )
        path = tmp_path / "reviewed.csv"
        path.write_text(
            "country,language,kind,name,interval,url\nAM,hy,Independent,Example,3600,"
            + url
            + "/\n"
        )
        sid = register(c, path)[url + "/"]
        assert (
            c.scalar(select(candidates.c.dismissed).where(candidates.c.url == url)) == 1
        )
        assert c.scalar(select(health.c.source).where(health.c.source == sid)) == sid
        c.execute(sources.update().where(sources.c.id == sid).values(enabled=0))
        assert register(c, path) == {}
        assert c.scalar(select(sources.c.enabled).where(sources.c.id == sid)) == 0
        path.write_text(path.read_text().replace("example.org", "another.example.org"))
        c.execute(
            candidates.insert().values(
                country="AM",
                name="Rejected",
                url="https://another.example.org/feed",
                found=now(),
                dismissed=1,
            )
        )
        assert register(c, path) == {}
        assert not c.scalar(
            select(sources.c.id).where(sources.c.url.like("%another.example.org%"))
        )


def test_news_event_index():
    from server.worker import EventIndex

    idx = EventIndex([])
    t = now()
    idx.add(1, "Scientists discover new species near lake", t)
    idx.add(2, "First library in town opens on Sunday", t)
    assert (
        idx.match(dict(title="New species near lake scientists discover", published=t))
        == 1
    )
    assert (
        idx.match(
            dict(
                title="First library in town opens on Sunday after four years of extensive renovations",
                published=t,
            )
        )
        == 2
    )
    assert (
        idx.match(
            dict(title="First library in town opens on Sunday", published=t + 48 * 3600)
        )
        is None
    )
    assert (
        idx.match(dict(title="Geologists in Iceland study glaciers", published=t))
        is None
    )


def test_armenian_and_georgian_channels_keep_their_languages():
    for lang, title in [
        ("hy", "Հայաստանի Հանրապետության Ազգային ժողովի նիստը"),
        ("ka", "საქართველოს საზოგადოებრივი მაუწყებელი"),
    ]:
        source = dict(id=1, language=lang, images=0, url="https://example.org/rss")
        article = dict(
            title=title,
            url="/news",
            summary=title * 4,
            published=formatdate(now() - 1),
            language="en",
        )
        assert process(article, source)[0]["language"] == lang


def test_regional_verification_rejects_stale_or_unrelated_metadata():
    from server.registry import validate_regional

    src = {"url": "https://www.example.org/feed", "verified": False}

    def item(link, age=60):
        return (dict(url=link, published=now() - age, digest=link), [])

    first = item("https://example.org/headlines/one")
    other = item("https://different-example.org/headlines/second")
    stale = item("https://example.org/stale", 8 * 86400)
    with pytest.raises(ValueError):
        validate_regional([first, other, first, stale], src)
    second = item("https://news.example.org/two")
    assert validate_regional([first, other, second], src) == [first, second]
    assert validate_regional([first, other], {**src, "verified": True}) == [first]


def test_regional_checks_are_spread_by_country(client, tmp_path):
    from server.registry import schedule_regional

    path = tmp_path / "regional.csv"
    path.write_text(
        "country,language,kind,name,interval,url\n"
        "JP,ja,Independent,First,3600,https://japan.example.org/rss\n"
        "JP,ja,Public,Second,3600,https://news.example.org/feed\n"
        "AM,hy,Commercial,Third,3600,https://armenia.example.org/feed\n"
    )
    with engine.begin() as c:
        registered = schedule_regional(c, path)
        assert len(registered) == 3
        assert schedule_regional(c, path) == {}
        rows = c.execute(
            select(sources.c.country, health.c.due, sources.c.verified)
            .join(health)
            .where(sources.c.id.in_(registered.values()))
            .order_by(health.c.due)
        ).all()
        assert [r.country for r in rows] == ["JP", "AM", "JP"]
        assert [r.due - rows[0].due for r in rows] == [0, 30, 60]
        assert not any(r.verified for r in rows)


def test_mixed_languages_are_searchable_and_hidden_stories_excluded(client):
    from server.process import article_language
    from server.recommend import coverage

    with engine.begin() as c:
        s = dict(c.execute(select(sources).where(sources.c.id == 1)).mappings().one())
        s["language"] = "und"
        c.execute(
            sources.update().where(sources.c.id == 1).values(language="und", verified=1)
        )
        assert article_language({"item_language": "hy-AM"}, s, "Test") == "hy"
        items = [
            process(
                dict(
                    title=title,
                    language="en",
                    url=f"/article/{num}",
                    published=formatdate(now() - 60),
                ),
                s,
            )
            for num, title in enumerate(
                [
                    "The school will open its new library to all students in the autumn",
                    "Les élèves de cette école ont visité la bibliothèque de leur ville ce matin",
                ]
            )
        ]
        assert store_items(c, items) == 2
        feed = next(x for x in coverage(c)["sources"] if x["id"] == 1)
        assert feed["languages"] == ["en", "fr"]
    french = client.post("/api/discover", json={"source": 1, "language": "fr"}).json()
    assert len(french) == 1 and french[0]["language"] == "fr"
    with engine.begin() as c:
        c.execute(articles.update().where(articles.c.language == "fr").values(hidden=1))
        assert coverage(c)["countries"][s["country"]]["languages"] == ["en"]
        c.execute(sources.update().where(sources.c.id == 1).values(verified=0))
        assert not coverage(c)["countries"][s["country"]]["languages"]


def test_discovery_checks_additional_feeds_without_reopening_dismissals(client):
    class Net:
        async def get(self, url):
            return (
                200,
                {},
                b"""
              <link rel="alternate" type="application/rss+xml" href="http://example.org/unencrypted">
              <link rel="alternate" type="application/rss+xml" href="/feed/">
              <link rel="alternate" type="application/rss+xml" href="/comments/feed">
              <link rel="alternate" type="application/atom+xml" href="/local">
              <link rel="alternate" type="application/rss+xml" href="/science">
              <link rel="alternate" type="application/rss+xml" href="/science/">
            """,
            )

    with engine.begin() as c:
        c.execute(
            candidates.insert().values(
                country="AM",
                name="Local",
                url="https://www.example.org/feed",
                found=now(),
                dismissed=1,
            )
        )
    asyncio.run(
        scan(Net(), dict(country="AM", name="Local", url="https://example.org"))
    )
    with engine.connect() as c:
        assert set(
            c.scalars(select(candidates.c.url).where(candidates.c.dismissed == 0))
        ) == {"https://example.org/local", "https://example.org/science"}


def test_activity_batches_during_parallel_ingestion(client):
    from concurrent.futures import ThreadPoolExecutor
    from server.auth import Action, record
    from server.db import activity, write_transaction

    with engine.begin() as c:
        d, s = seed(c)
        store_items(
            c,
            [
                process(
                    dict(d, title=f"Local announcement number {i}", url=f"/news/{i}"), s
                )
                for i in range(12)
            ],
        )
        ids = c.scalars(select(articles.c.id)).all()
    uid = client.post(
        "/api/auth/register",
        json={"email": "local@example.org", "password": "test-only-password"},
    ).json()["id"]
    with ThreadPoolExecutor(3) as pool:
        with write_transaction() as c:
            c.execute(health.update().where(health.c.source == 1).values(last_ok=now()))
            tasks = [
                pool.submit(
                    record, Action(action=action, ids=ids + [ids[0], 999999]), uid
                )
                for action in ("seen", "save", "opened")
            ]
        for task in tasks:
            assert task.result(timeout=10) == {}
    with engine.connect() as c:
        rows = c.execute(select(activity).where(activity.c.user == uid)).all()
        assert len(rows) == len(ids)
        assert all(r.saved and r.seen and r.opened for r in rows)
