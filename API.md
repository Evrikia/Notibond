# Notibond HTTP API

Open /docs or /openapi.json on a running instance for request schemas. Use JSON bodies and send the header `X-Notibond: 1` on all mutations and POST queries. A successful registration or login returns an HttpOnly session cookie. Send it back to access the account. Timestamps are UTC epoch seconds. The API returns 401 for missing sessions, 403 for forbidden actions, 409 for conflicts, 422 for invalid schemas and 429 for throttling.

```sh
curl http://127.0.0.1:3000/health
curl http://127.0.0.1:3000/api/coverage
curl -X POST http://127.0.0.1:3000/api/discover \
  -H 'Content-Type: application/json' -H 'X-Notibond: 1' \
  -d '{"countries":["AM","BR","FR","JP"],"mode":"random","limit":12}'
```

| Route | Use |
| --- | --- |
| GET /api/coverage | Countries, language and category dictionaries, source health and coverage gaps |
| POST /api/discover | Public feed. Optional countries, about, categories, language, source ID, query, start inclusive and end exclusive. Modes random, latest and trending. Limit 1–48 |
| GET /api/event/{eid} | Visible articles clustered with this event |
| GET /photo/{aid} | Cached feed media for a visible article |
| POST /api/report/{aid} | Send a reason for review |
| POST /api/translate/{aid}/{lang} | Machine translation when a service is configured |
| POST /api/auth/register or /api/auth/login | Email, password of at least ten characters and optional name |
| GET /api/me or /api/export | Current account snapshot or downloadable full JSON export |
| PUT /api/profile or /api/settings | Replace profile or preference values. Send the complete settings object |
| POST /api/activity | Action save, unsave, seen, opened, clear or read and an array of article IDs |
| POST /api/security/{action} | Current password required. Use password with new_password, revoke or delete |
| POST /api/logout | End current session |
| GET /api/admin | Operator-only diagnostics, jobs, candidates and reports |
| PUT /api/admin/sources/{id} | Add using ID 0 or update an existing ID |
| POST /api/admin/{action}/{id} | Dismiss candidates or hide or keep reported stories |

For latest pagination, pass the final result's published time as before and its ID as last_id. In random and trending modes, send previously returned page IDs in exclude, up to 5,000. Send recently displayed guest IDs in seen to reduce their weight. An empty countries array represents worldwide. With about true the filter uses mentions. With about false it uses publisher headquarters. Country codes use ISO two-letter identifiers plus XK. The coverage response gives available keys and labels. Visible article rows include event, related report count, publisher, source ID, country, mentions, category, original language, time, title, excerpt if supplied, original URL and thumbnail availability.

## Coverage fields

Each entry in `sources` has a configured `language` and a `languages` array of language codes found in its visible articles. The configured value `und` enables item-level language detection. Use `languages` for reader filters. Set both `source` and `language` on a discovery request to read one language from a multilingual publisher.

The `active` flag requires verification, a successful check within 48 hours, fewer than three consecutive failures and a visible article published within seven days. A country’s `registered` count includes enabled feeds still awaiting verification. Its `active` count only includes those passing these checks. `articles` includes older visible articles. The public registry is cached for up to 45 seconds.
