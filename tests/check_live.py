"""Read-only verification of every active source and publisher country in the configured database."""

from server.api import Filter, news, registry


def check():
    coverage = registry()
    feeds = [s for s in coverage["sources"] if s["active"]]
    countries = {s["country"] for s in feeds}
    languages = {code for s in feeds for code in s["languages"]}
    assert countries, "Allow the first collection to finish before running this check."
    for code in sorted(countries):
        items = news(Filter(mode="latest", limit=1, countries=[code]), None)
        assert items and items[0]["country"] == code, code
        assert coverage["countries"][code]["active"] == sum(
            s["country"] == code for s in feeds
        )
    for s in feeds:
        assert s["languages"] and s["verified"], s["name"]
        for code in s["languages"]:
            items = news(
                Filter(mode="latest", limit=1, source=s["id"], language=code), None
            )
            assert items and items[0]["source"] == s["id"], (s["name"], code)
            article = items[0]
            assert article["country"] == s["country"] and article["language"] == code
            assert article["title"] and article["url"].startswith(
                ("https://", "http://")
            )
    print(
        f"Passed for {len(countries)} countries and territories, {len(feeds)} active feeds and {len(languages)} article languages."
    )


if __name__ == "__main__":
    check()
