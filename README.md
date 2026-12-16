# Notibond

Connecting the world through information.

Notibond is a reader and autonomous aggregator for publisher-supplied news. The database starts empty. Only articles collected from actual endpoints appear in the app. The API never fetches stories in response to browsing. A background collector, a thumbnail worker and a publisher discovery service run independently.

[Browse the country and publisher list](COVERAGE.md) or [inspect the latest recorded check of every feed](coverage.csv). Inside the app, open **Source coverage** to search by publisher or country and narrow the list by article language. Select a result to open its stories. The country picker also shows the number of active feeds and visible articles for each location.

## Local launch

Use Python 3.12, Node 24 and npm. From the directory containing this README, run the following in a POSIX shell.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
(cd web && npm ci && npm run build)
python run.py
```

Open http://127.0.0.1:3000/ and allow time for the first collection. Check /health and /metrics for progress, then press Refresh in the app. The first pictures may arrive after the headlines. Use Ctrl+C to stop the local services. The default database is data/news.db in SQLite WAL mode. Re-running the command keeps data and automatically applies pending migrations. For Windows activate .venv/Scripts/activate and run the web commands inside the web folder. The native launcher reads environment variables from the shell. Compose also reads .env.

The two principal screens are / and /profile. The globe pins toggle publisher countries. The country selector can also match places mentioned in stories. Pick one or several countries, or clear the selection for the worldwide feed. Narrow by date, publisher, original language or topic. Select a headline to see the supplied excerpt, exact time, related coverage and link to the original. The publisher name opens the article directly.

Guest bookmarks, history and settings live in browser storage. A signed-in account uses separate server records. New accounts inherit current preferences. Guest reading data stays on the device. Signing out returns to the guest collection. Account settings and saved articles load again on sign-in and page reload. History can be disabled and cleared under Privacy & security. Password changes invalidate other sessions.

## Operator access

Register an account in the app, confirm it is yours, and promote it from the project directory using the same database as the API.

```sh
python -m server.admin your-address@example.org
```

With Compose use `docker compose exec api python -m server.admin your-address@example.org`. Reload the page and open /admin. There is no default operator account. The example address is for documentation only. Do not grant privileges based solely on an unverified email. The service does not send confirmation or reset emails.

Use the Sources tab for verification, health, format, trust weighting, media permission, checks and interval settings. A successful parse marks a configured source technically verified. Approval of a discovered publisher is an operator decision. Verify editorial identity, ownership, terms, country, language and permitted media before saving. Disabled sources disappear from the public feed. Changing the URL keeps existing stories under the same publisher. Add a separate source when ownership or publisher changes. Jobs shows recent errors and item counts. Reports supports hiding an article or dismissing a report. Coverage marks low-supply countries. Review newly found feeds in Candidates.

## Coverage and rights

- The initial registry combines 142 endpoints in `sources.csv` and `more.csv`, 184 in `international.csv` and 192 in `regional.csv`. Migration 005 adds the last two lists to existing installations. It skips duplicate endpoints and previously dismissed candidates, and preserves operator changes. New feeds start with images disabled.
- Each regional feed must supply at least two distinct stories from its own domain published in the past week before initial verification. The collector schedules first checks 30 seconds apart, rotating through countries. A fresh install therefore takes at least 95 minutes to check the whole regional list. You can read stories during this time.
- Active feeds have a visible article from the past seven days, a successful check in the past 48 hours and fewer than three consecutive failures. Editions in different languages can have separate feeds. To refresh both coverage reports on a database containing only public source URLs, run `python -m server.snapshot --directory COVERAGE.md > coverage.csv`. The CSV includes failed and pending checks. Inspect custom URLs and diagnostics for sensitive data before sharing.
- The country selector covers the ISO list plus Kosovo. Countries without active sources may still have stories under Stories about. Availability depends on publisher access and recent publication. The UI reports active coverage and shows an empty state for missing stories.
- Publisher types are initial classifications for review. Public includes publicly funded broadcasters. A successful parse verifies availability and format only. It does not establish rights, accuracy, independence or impartiality. Endpoint checks, machine classifications and ownership labels require editorial oversight.
- Only metadata, short supplied excerpts and links are used. No generative summaries or invented replacement stories. A source without a description has an original-story link. Images come from feed media, pass technical checks and expire from the cache. Rights remain with publishers. The sample registry is for local evaluation. Review each source's terms, image and excerpt permissions, attribution requirements and licensing before redistribution or public use. Disable unapproved sources and image retrieval. Run without the thumbnail process for a text-only deployment.
- The daily discovery service checks alternate feed links on 154 curated public pages in discovery.csv for countries needing more coverage. Add vetted pages to extend the directory. It never enrolls newly found publishers automatically. Additional JSON API, Atom, news sitemap or authorized structured pages can be configured via /admin. No paywall handling or general-purpose site spider is included.
- The adapted globe and newspaper icon is based on the supplied Notibond artwork. Map geometry comes from Natural Earth via world-atlas. The app uses flag-icons, Lucide, Inter and Manrope. Their respective licenses ship with the npm packages.

## Integrations and limits

Core ingestion, login and discovery require no API key. Open internet access, working DNS and certificate trust are required. Failures are visible in Jobs. No proxy bypass is used. The default translation link opens the original URL in Google Translate only after a click. For inline machine translation set TRANSLATE_URL to a LibreTranslate-compatible /translate endpoint and optionally TRANSLATE_KEY. Hosted providers may charge fees and support different language pairs. A translation request sends title and excerpt to that provider. The app labels and caches the result. No translation provider is bundled. Main reader controls support English, French and Spanish. Some settings, country names, diagnostics and admin text remain English.

Notifications are daily in-app counts for signed-in readers who opt in. There is no email or push gateway. Search uses normalized words and source names. Geography, language, topics and near-duplicate detection use local heuristics. They can miss multilingual matches or confuse ambiguous places. Trending estimates momentum using freshness and related reporting. It does not measure external clicks. There is no external embedding service, paid content license or managed hosting subscription included.

## Verification

```sh
python -m pytest -q
PYTHONPATH=. python tests/check_live.py
python -m pip install playwright
python -m playwright install chromium
python tests/browser.py
```

The API tests create an isolated temporary database and synthetic parser fixtures. After collection, the read-only `check_live.py` checks the configured database for a real result from each active country, feed and article language. The separate browser check uses an already running local instance with a completed collection, including at least three stories each from Armenia, Brazil, Japan and France. It registers and then deletes a temporary test account. Use APP_URL to choose a dedicated test server. System Chromium can be used instead of the Playwright download. Test coverage includes the country balance rule, URL handling, parsing formats, updates, events, failed checks, permissions, session lifecycle, admin moderation, privacy controls and mobile widths. A public production launch still requires security review, load testing, rights clearance and an operational plan.

See ARCHITECTURE.md for the data model, scheduling and deployment. API.md covers the HTTP contract. Interactive OpenAPI docs are available at /docs.
