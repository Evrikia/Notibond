import collections
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from server import admin as operations
from server import auth
from server.auth import identity
from server.db import (
    LANG,
    engine,
    health,
    media,
    migrate,
    now,
    reports,
    root,
    sources,
    translations,
)
from server.media import folder
from server.recommend import a, base, coverage, decorate, discover


@asynccontextmanager
async def lifespan(app):
    migrate()
    yield


app = FastAPI(title="Notibond", version="1.0", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(operations.router)
rates = collections.defaultdict(int)


@app.middleware("http")
async def guard(req: Request, call_next):
    path = req.url.path
    if path.startswith("/api"):
        if req.method != "GET" and (
            req.headers.get("x-notibond") != "1"
            or req.headers.get("sec-fetch-site") == "cross-site"
        ):
            return JSONResponse({"detail": "Invalid request origin"}, 403)
        if (
            not req.headers.get("content-length", "0").isdigit()
            or int(req.headers.get("content-length", "0")) > 600000
        ):
            return JSONResponse({}, 413)
        bucket = "login" if "/auth/" in path or "/security/" in path else "api"
        key = (req.client.host if req.client else "", bucket, now() // 60)
        if len(rates) > 5000:
            for k in list(rates):
                if k[-1] < now() // 60:
                    rates.pop(k, None)
        rates[key] += 1
        if rates[key] > (12 if bucket == "login" else 300):
            return JSONResponse(
                {"detail": "Too many requests. Please wait a minute."}, 429
            )
    res = await call_next(req)
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Referrer-Policy"] = "no-referrer"
    if path.startswith("/api"):
        res.headers["Cache-Control"] = "private, no-store"
    if path not in ["/docs", "/redoc", "/docs/oauth2-redirect"]:
        res.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'self'; form-action 'self'"
        )
    return res


archive = os.getenv("SOURCE_BUNDLE")
if archive and Path(archive).is_file():

    @app.get("/project.zip", include_in_schema=False)
    def bundle():
        return FileResponse(
            archive, filename="Notibond.zip", media_type="application/zip"
        )


cache = {}


@app.get("/api/coverage")
def registry():
    if cache.get("expires", 0) < now():
        with engine.connect() as c:
            data = coverage(c)
        cache.update(
            data=dict(
                data, bundle=bool(archive), translation=bool(os.getenv("TRANSLATE_URL"))
            ),
            expires=now() + 45,
        )
    return cache["data"]


class Filter(BaseModel):
    countries: list[str] = Field(default=[], max_length=250)
    categories: list[str] = Field(default=[], max_length=12)
    about: bool = False
    mode: Literal["random", "trending", "latest"] = "random"
    source: int = 0
    language: str = Field(default="", max_length=4)
    query: str = Field(default="", max_length=120)
    start: int = 0
    end: int = 0
    last_id: int = 0
    before: int = 0
    limit: int = Field(default=12, ge=1, le=48)
    seen: list[int] = Field(default=[], max_length=600)
    exclude: list[int] = Field(default=[], max_length=5000)
    preferred: list[str] = Field(default=[], max_length=12)
    ui: str = "en"


@app.post("/api/discover")
def news(f: Filter, uid=Depends(identity)):
    with engine.connect() as c:
        return discover(c, f, uid)


@app.get("/api/event/{eid}")
def related(eid: int):
    with engine.connect() as c:
        return decorate(c, c.execute(base().where(a.event == eid).limit(50)).mappings())


@app.get("/photo/{aid}")
def photo(aid: int):
    path = folder / str(aid)
    with engine.connect() as c:
        if not path.is_file() or not c.scalar(
            base().where(a.id == aid, sources.c.images == 1, media.c.ready == 1)
        ):
            raise HTTPException(404)
    with Image.open(path) as im:
        mime = im.get_format_mimetype()
    return FileResponse(
        path, media_type=mime, headers={"Cache-Control": "private, max-age=3600"}
    )


class Report(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@app.post("/api/report/{aid}")
def report(aid: int, x: Report):
    with engine.begin() as c:
        if not c.scalar(base().where(a.id == aid)):
            raise HTTPException(404)
        c.execute(reports.insert().values(article=aid, reason=x.reason, created=now()))
    return {}


@app.post("/api/translate/{aid}/{lang}")
def translate(aid: int, lang: str):
    if lang not in LANG:
        raise HTTPException(400, "Invalid language")
    with engine.connect() as c:
        hit = (
            c.execute(
                select(translations).where(
                    translations.c.article == aid, translations.c.language == lang
                )
            )
            .mappings()
            .first()
        )
        row = c.execute(base().where(a.id == aid)).first()
    if not row:
        raise HTTPException(404)
    if hit:
        return dict(hit)
    url = os.getenv("TRANSLATE_URL")
    if not url:
        raise HTTPException(503, "Translation service not configured.")
    try:
        r = httpx.post(
            url,
            json=dict(
                q=[row.title, row.summary or " "],
                source=row.language,
                target=lang,
                api_key=os.getenv("TRANSLATE_KEY", ""),
            ),
            timeout=25,
        ).raise_for_status()
        title, summary = r.json()["translatedText"]
    except Exception:
        raise HTTPException(502, "Translation unavailable for this language pair.")
    result = dict(article=aid, language=lang, title=title, summary=summary)
    try:
        with engine.begin() as c:
            c.execute(translations.insert().values(**result))
    except IntegrityError:
        pass
    return result


@app.get("/health")
def healthcheck():
    with engine.connect() as c:
        last = c.scalar(select(func.max(health.c.last_ok)))
        return dict(
            database="ok",
            last_collection=last,
            collector="recent" if last and now() - last < 7200 else "stale",
        )


@app.get("/metrics")
def metrics():
    data = registry()
    return Response(
        f"""notibond_articles {sum(r["articles"] for r in data["countries"].values())}
notibond_active_sources {sum(r["active"] for r in data["sources"])}
notibond_failed_sources {sum(bool(r["failures"]) for r in data["sources"])}
""",
        media_type="text/plain",
    )


dist = root / "web/dist"


@app.get("/profile", include_in_schema=False)
@app.get("/admin", include_in_schema=False)
def page():
    return FileResponse(dist / "index.html")


app.mount("/", StaticFiles(directory=dist, html=True, check_dir=False))
