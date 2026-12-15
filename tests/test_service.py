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
