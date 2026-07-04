# Architecture

## System Overview

```
┌──────────────┐    HTTP     ┌──────────────┐    HTTP     ┌──────────────┐
│   Browser    │ ──────────► │   Django     │ ──────────► │   FastAPI    │
│  (Tailwind)  │ ◄────────── │  (App + UI)  │ ◄────────── │  (AI Pipe)   │
└──────────────┘             └──────┬───────┘             └──────┬───────┘
                                    │                            │
                                    ▼                            ▼
                            ┌──────────────┐             ┌──────────────┐
                            │ PostgreSQL   │             │   Serper     │
                            │  (shared)    │             │  Anthropic   │
                            └──────────────┘             │  OpenAI      │
                                    ▲                    └──────────────┘
                                    │
                            ┌──────────────┐
                            │    Redis     │ ◄── cache + queue
                            └──────────────┘
```

## Django Responsibilities
- Auth (custom User, sessions, signup/login)
- Admin (Django admin for `Device`, `Comparison`, `SpecField`)
- Templates + Tailwind (home, compare form, result, history)
- Forwards comparison requests to FastAPI
- Persists final result + writes comparison history

## FastAPI Responsibilities
- `POST /api/search` — discover URLs for a device name
- `POST /api/compare` — end-to-end pipeline:
  1. `discover_sources()` → Serper / Wikipedia
  2. `fetch_device_raw()` → httpx GET
  3. `extract_specs()` → LLM tool-use with Pydantic schema
  4. `compare_devices()` → pure-Python scoring
  5. `narrate()` → LLM 2-sentence explanation

## Data Models
See `backend-django/apps/devices/models.py` and `backend-fastapi/models/schemas.py`.
Django models are the source of truth; FastAPI uses pure Pydantic and only reads/writes
via the shared Postgres connection (or HTTP webhook in early dev).

## Caching Strategy
- Redis key `spec:<slug>` → full DeviceSpecs JSON, TTL 7 days
- Redis key `price:<slug>:<region>` → price entries, TTL 24 hours
- Redis lock `lock:scrape:<slug>` → dedupes concurrent scrapes, TTL 5 min

## Failure Modes
| Failure | Mitigation |
|---|---|
| Serper 429 | Fall back to Wikipedia REST |
| LLM timeout | Return stub DeviceSpecs with `confidence=0.1` |
| All scrapers fail | Return error in result; UI shows "no data" |
| Budget check fails | Return `over_budget` status with both devices |

## Future Work
- Celery worker for nightly price refresh
- Multi-region price coverage
- Vector search for fuzzy device lookup (ChromaDB)
- Playwright fallback for JS-heavy sites
