# Architecture and deployment

## Runtime

The React client is built with Vite. FastAPI serves the static build, OpenAPI schema, JSON endpoints and validated feed images. SQLAlchemy Core provides a relational model, parameterized queries and connection pooling. Local SQLite suits one machine. Compose runs PostgreSQL 17, the API and three independent services. PostgreSQL doubles as a job queue so no separate broker is needed.

| Module | Responsibility |
| --- | --- |
| server/db.py and migrations | Schema, indexes, initial registries and forward upgrades |
| server/registry.py | Duplicate checks, regional scheduling and validation of publisher domains |
| server/network.py | HTTPS, public IP validation, robots rules, byte and redirect limits |
| server/worker.py | Durable leases, polling, conditional requests, ingestion, pruning and daily notifications |
| server/process.py | RSS, Atom, JSON, XML news sitemap and structured page parsing, normalization, language, geography and topics |
| server/media.py | Expiring feed image cache with size, type and duplicate checks |
| server/discovery.py | Daily candidate review queue from HTML alternate feed links |
| server/recommend.py | Coverage statistics, filtering, pagination, relevance and sampling |
| server/auth.py and server/admin.py | Account, activity, authorization, source settings and report review |
| web/src | Reader, country picker, settings and operator console |

## Model and processing

Separate registries hold countries, languages and categories. Sources have one health row and many jobs. Articles reference one publisher and one event. Mentions connect an article to zero or more countries. These use a name and alias dictionary on headline and excerpt, separately from publisher location. Media and translations are keyed to an article. Users have hashed sessions, preferences, notifications and activity rows with bookmark, seen and opened times. Reports carry a reason without an account identifier. The version table tracks migration files. Run `python -m server.db` for an explicit upgrade after backing up. All services use the same schema. Database times are UTC epoch seconds.

The international and regional registry files use the same country, language, type, name, polling interval and URL fields as the original feeds. Registration compares the hostname, path and query while ignoring a leading www and trailing slash. Regional checks start 30 seconds apart, with each country getting a turn before its next feed. The collector keeps regional links on the publisher domain or a subdomain. It requires two distinct recent stories to verify a new feed. Daily discovery sends up to five new alternate feeds per publisher page to operator review and skips known or dismissed endpoints.

Workers claim due rows for five minutes. PostgreSQL uses row locks with SKIP LOCKED. The local SQLite setup uses one collector process. Imports and reader activity reserve the writer with BEGIN IMMEDIATE before reading rows for an update. Activity changes are applied in batches. A host lock and robots crawl delay limit concurrent requests per worker. The base polling interval is expressed in seconds. Conditional GET uses ETag and Last-Modified. A quiet feed backs off to six times its base interval. Failures back off exponentially with jitter, accounting for Retry-After, and isolated errors appear in the jobs log. Workers with expired leases leave jobs marked expired on maintenance. Health statistics include attempts, successes, items observed, items parsed and last successful request. Availability requires a recent check within two days, fewer than three consecutive failures and a publication within seven days.

The collector processes up to 200 entries per response. An explicit item language takes precedence over the configured channel language. Set the source language to `und` for mixed channels to detect the language of individual stories. The coverage directory lists actual article languages. It rejects missing dates, future dates beyond five minutes, invalid links and stories older than 30 days. Sitemaps should contain publication dates and titles. A sitemap lastmod is used as a fallback date. Metadata mode reads configured authorized article URLs with JSON-LD or Open Graph. JSON mode accepts lists or items, articles and results arrays with title, URL and publication metadata. Use a vetted adapter for authenticated APIs or different schemas. Never put secrets in registry URLs.

Canonical links remove tracking arguments and fragments. SHA-256 fingerprints suppress identical title and excerpt pairs. Existing links are updated. Similar titles within 36 hours can share an event. For each import with new stories, the worker indexes up to 4,500 recent event titles by token. It reuses sorted titles for fuzzy comparison and requires five common words for partial matches. Separate reports remain accessible. Random discovery samples per-publisher pools with weighted random scores for freshness, language, trust, available metadata, category preference and exposure, with penalties for repeated events, topics and publishers. The random draw discounts countries and publishers with unusually large candidate pools. Each represented publisher country gets a turn before the next round. Very large registries should partition the candidate query by region. Latest uses a timestamp and ID cursor. Random and trending exclude IDs already on the page. For very large datasets replace substring queries with indexed full-text search and measure candidate window performance.

## Deployment with Docker Compose

Use Docker Engine with the Compose v2 plugin. From the project directory run the following.

```sh
cp .env.example .env
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env
chmod 600 .env
docker compose config --quiet
docker compose build api
docker compose up -d --no-build
docker compose ps
docker compose logs -f collector
```

On platforms without GNU sed, put a randomly generated URL-safe database password in .env manually. Preserve this value for the database lifetime. All app services share the same image. The API binds to the host loopback on 3000. PostgreSQL has no published port. Use `docker compose down` to stop services while retaining volumes. Back up the database using `docker compose exec -T postgres pg_dump -U reader -Fc notibond > backup.dump`. Test restores into a separate database before upgrades. The cache volume is disposable. A production reverse proxy should provide TLS, limit request sizes, disallow untrusted forwarded headers, restrict framing and enforce global rate limits. Set SECURE_COOKIE=1 under HTTPS. Restrict /admin, /docs, /metrics and management access to trusted operators at the network edge as appropriate.

## Operations

- Use /health to check database availability and the last collection time. Alert on stale status, job failures, rising storage and source gaps. /metrics exposes aggregate Prometheus gauges. Use the admin page to inspect failures. Logs from the collector include JSON records per check.
- Scale API replicas with a shared PostgreSQL database and shared thumbnail volume. Use one discovery process and one thumbnail process. Collection leases permit additional workers, but cross-process publisher budgets must be coordinated at the egress proxy before scaling. Per-process coverage cache lifetime is 45 seconds. Apply external rate limits across replicas. The built-in limits apply per address per API process. Connection pools allow 8 connections plus 8 overflow per process. Size the database accordingly.
- Configure a public-only egress policy, including on any trusted HTTPS proxy. Local direct requests pin resolved IP addresses. Use separate network permissions for workers and production secrets. Review redirects and links from new publishers. Robots compliance and endpoint reachability alone do not grant reuse rights.
- Passwords use Argon2id. A random HttpOnly SameSite session cookie expires in 30 days. Only SHA-256 digests of session IDs are stored. Every non-GET API request requires a custom header. Credentialed cross-origin requests are not enabled. Account deletion cascades to account data. Backups, third-party sites, browser-local guest state and unaffiliated moderation reports have separate retention.
- Hourly maintenance prunes jobs and notifications after 30 days, expired sessions and unsaved activity after 90 days. Unsaved articles are pruned after RETENTION_DAYS, default 90. Saved articles are retained while referenced. Thumbnail cache lifetime is approximately 48 hours. Restrict access to backups, rotate logs and implement a deletion schedule appropriate to your jurisdiction.
- Before a public rollout, audit publisher permissions and attribution, build a privacy notice and contact process, add account verification and recovery if required, configure alerts, validate network controls, and run load and failure drills. No claim of full worldwide coverage or production capacity is implied by the sample deployment.
