"""Correct known language-tag errors on English-specific publisher endpoints."""

from server.db import articles, select, sources


def upgrade(c):
    c.execute(
        articles.update()
        .where(
            articles.c.source.in_(
                select(sources.c.id).where(
                    sources.c.name.in_(
                        ["Radio Sweden", "RÚV", "Trend", "Cyprus Mail", "ERR"]
                    )
                )
            )
        )
        .values(language="en")
    )
