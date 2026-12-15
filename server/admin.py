from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from server.auth import admin
from server.db import (
    LANG,
    NAMES,
    articles,
    candidates,
    create_source,
    engine,
    health,
    jobs,
    now,
    reports,
    sources,
    sqlite,
    users,
)
from server.network import public
from server.recommend import a

router = APIRouter(prefix="/api/admin", dependencies=[Depends(admin)])


@router.get("")
def status():
    with engine.connect() as c:
        return dict(
            sources=[
                dict(r)
                for r in c.execute(
                    select(sources, health).join(health).order_by(sources.c.country)
                ).mappings()
            ],
            jobs=[
                dict(r)
                for r in c.execute(
                    select(jobs, sources.c.name)
                    .join(sources)
                    .order_by(jobs.c.id.desc())
                    .limit(150)
                ).mappings()
            ],
            reports=[
                dict(r)
                for r in c.execute(
                    select(reports, articles.c.title, articles.c.url)
                    .join(articles)
                    .where(reports.c.resolved == 0)
                ).mappings()
            ],
            candidates=[
                dict(r)
                for r in c.execute(
                    select(candidates).where(candidates.c.dismissed == 0)
                ).mappings()
            ],
            size=c.scalar(
                text(
                    "select page_count*page_size from pragma_page_count(),pragma_page_size()"
                    if sqlite
                    else "select pg_database_size(current_database())"
                )
            ),
            new=c.scalar(
                select(func.count())
                .select_from(articles)
                .where(articles.c.updated > now() - 86400)
            ),
            runtime=c.scalar(
                select(func.avg(jobs.c.finished - jobs.c.started)).where(
                    jobs.c.finished > now() - 86400
                )
            ),
        )


class Source(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    country: str
    language: str
    kind: Literal["Government", "Public", "Independent", "Commercial"]
    url: str = Field(max_length=1500)
    format: Literal["feed", "json", "metadata", "sitemap"] = "feed"
    interval: int = Field(default=1800, ge=600, le=604800)
    images: bool = False
    enabled: bool = True
    verified: bool = False
    trust: int = Field(default=90, ge=1, le=100)


@router.put("/sources/{sid}")
def edit(sid: int, x: Source):
    try:
        public(x.url)
    except ValueError:
        raise HTTPException(400, "Use a public HTTPS endpoint.")
    if x.country not in NAMES or x.language not in LANG:
        raise HTTPException(400, "Invalid source locale")
    vals = x.model_dump()
    for key in ("images", "enabled", "verified"):
        vals[key] = int(vals[key])
    try:
        with engine.begin() as c:
            if sid:
                orig = c.execute(select(sources).where(sources.c.id == sid)).first()
                if not orig:
                    raise HTTPException(404, "Source not found")
                if orig.url != x.url:
                    c.execute(
                        health.update()
                        .where(health.c.source == sid)
                        .values(etag=None, modified=None, due=0, failures=0, error=None)
                    )
                c.execute(sources.update().where(sources.c.id == sid).values(**vals))
            else:
                sid = create_source(c, vals)
            c.execute(
                candidates.update().where(candidates.c.url == x.url).values(dismissed=1)
            )
    except IntegrityError:
        raise HTTPException(409, "Source already registered.")
    return {"id": sid}


@router.post("/{action}/{item}")
def resolve(action: Literal["dismiss", "hide", "keep"], item: int):
    with engine.begin() as c:
        if action == "dismiss":
            c.execute(
                candidates.update().where(candidates.c.id == item).values(dismissed=1)
            )
        else:
            aid = c.scalar(select(reports.c.article).where(reports.c.id == item))
            if action == "hide":
                c.execute(articles.update().where(a.id == aid).values(hidden=1))
            c.execute(reports.update().where(reports.c.id == item).values(resolved=1))
    return {}


if __name__ == "__main__":
    import sys

    with engine.begin() as c:
        if not c.execute(
            users.update().where(users.c.email == sys.argv[1].lower()).values(admin=1)
        ).rowcount:
            raise SystemExit("Register that account first.")
