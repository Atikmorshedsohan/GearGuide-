# Device Difference with AI recommendation

**AI-powered side-by-side spec & price comparison for phones, tablets, laptops, watches, and headphones.**

Ask for two devices, set a budget, and the platform scrapes specs, extracts prices,
scores the trade-offs, and tells you which one wins for *your* priorities.

---

## ✨ What's inside

| Layer        | Tech |
|--------------|------|
| **Frontend** | Django Templates + Tailwind CSS (CDN) + Alpine.js |
| **App API**  | Django 5 + Django REST Framework |
| **AI API**   | FastAPI 0.111 (uvicorn) |
| **Database** | PostgreSQL 16 |
| **Cache**    | Redis 7 (Django cache + namespaced keys) |
| **Scraping** | httpx + Wikipedia REST (Serper / Playwright optional) |
| **LLM**      | Configurable — Gemini / Anthropic / stub |

High-level design in [`docs/architecture.md`](docs/architecture.md); step-by-step local
install in [`docs/setup.md`](docs/setup.md).

---

## 🏛 Architecture

```
Browser (Django templates + Tailwind)
   │
   │  HTTP (HTML + JSON)
   ▼
┌──────────────────────────────────────────┐
│  Django (port 8000)                      │
│  — auth, admin, history, comparisons UI  │
│  — DRF API: /api/devices, /api/brands,   │
│            /api/comparisons/diff/        │
│  — proxies AI search → FastAPI           │
│  — cache layer → Redis (RedisCache)      │
└─────────────┬────────────────────────────┘
              │  HTTP
              ▼
┌──────────────────────────────────────────┐
│  FastAPI (port 8001)                     │
│  — /ai/search  — discover device URLs    │
│  — scrape → extract → LLM → compare      │
└─────────────┬────────────────────────────┘
              │
              ▼
       PostgreSQL (5432)  +  Redis (6379)
```

---

## 🐳 Docker — full stack in one command

The whole platform (Postgres + Redis + Django + FastAPI) runs as one Compose project:

```bash
# 1. Configure (only required for real LLM / search)
cp .env.example .env
# then edit .env:
#   DJANGO_SECRET_KEY=<random>
#   POSTGRES_PASSWORD=<strong>
#   GEMINI_API_KEY=<optional — enables AI search>
#   SERPER_API_KEY=<optional — better web search>

# 2. Build + boot
docker compose up --build
```

That command pulls and starts **four containers**, all on the shared `appnet` bridge network:

| Container             | Image                          | Port (host→container) | Purpose                                        |
|-----------------------|--------------------------------|-----------------------|------------------------------------------------|
| `mobile_diff_db`      | `postgres:16-alpine`           | `5432:5432`           | Source of truth (brands, devices, comparisons) |
| `mobile_diff_redis`   | `redis:7-alpine`               | `6379:6379`           | Django cache + future Celery broker            |
| `mobile_diff_django`  | built from `./backend-django`  | `8000:8000`           | Web UI + DRF API (`runserver` via manage.py)   |
| `mobile_diff_fastapi` | built from `./backend-fastapi` | `8001:8001`           | AI extraction pipeline                         |

Open the running stack at:

- **Web UI** — http://localhost:8000
- **AI API docs** — http://localhost:8001/docs
- **DRF browsable API** — http://localhost:8000/api/

Compose does the right thing on first boot: Django waits on `pg_isready` + `redis-cli ping`
healthchecks, runs `migrate --noinput`, then launches `runserver 0.0.0.0:8000`.

### Useful Docker commands

```bash
docker compose ps                  # confirm all four containers are "Up (healthy)"
docker compose logs -f django      # tail Django logs
docker compose logs -f fastapi     # tail FastAPI logs
docker compose exec django python manage.py createsuperuser
docker compose exec django python manage.py seed_devices --path /app/fixtures/devices_extra.json
docker compose down                # stop and remove containers (keeps the pgdata volume)
docker compose down -v             # ⚠ also delete the pgdata volume
```

---

## 🚀 Quickstart — the fun part

1. Open http://localhost:8000
2. Click **Start Comparing**
3. Enter two devices, e.g. `Samsung Galaxy S24 Ultra` and `iPhone 15 Pro Max`
4. Set a budget and tweak the priority weights
5. Hit **Compare →**

The home grid also supports filtering: `?category=phone|laptop|watch|headphone|tablet`,
`?brand=apple|google|...`, and a free-text `?q=` (falls through to the FastAPI AI search
when the DB has no match).

### Admin & staff login

A custom login form lives at **/admin-login/** and gates `/admin/`. In `DEV_EASY_ADMIN=1`
mode (default in `.env.example`) a superuser is auto-seeded at first start:

```
URL:      http://localhost:8000/admin-login/
user:     admin
password: K1ngdom@2026
```

Set `DEV_AUTO_ADMIN_PASSWORD=` (empty) in production and create your admin manually.

---

## 🧪 Running tests

```bash
# Django
docker compose exec django python manage.py test

# FastAPI (pytest suite, if you have tests under backend-fastapi/tests/)
docker compose exec fastapi pytest
```

---

## 💻 Local dev (without Docker)

You'll need a local Postgres + Redis on default ports.

```bash
# Terminal 1 — Django
cd backend-django
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver

# Terminal 2 — FastAPI
cd backend-fastapi
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload --port 8001
```

Update `.env` to point `DB_HOST=localhost` and `REDIS_HOST=localhost` if you're not
running Compose side-by-side.

---

## 📁 Project layout

```
.
├── backend-django/          # Django app (Dockerfile + manage.py + compare app)
│   ├── config/              #   settings, urls, wsgi
│   ├── compare/             #   models, views, serializers, templates, admin
│   ├── fixtures/            #   seed JSON (devices_extra.json, etc.)
│   ├── media/               #   uploaded device images (gitignored)
│   ├── manage.py
│   └── requirements.txt
├── backend-fastapi/         # AI service (Dockerfile + app/)
├── docs/                    # architecture.md, setup.md
├── scripts/                 # one-off helpers (db_check.py)
├── docker-compose.yml       # db + redis + django + fastapi
├── .env.example             # safe template for .env
└── README.md                # you are here
```

---

## 🔁 CI — suggested GitHub Actions pipeline

This repo ships a Dockerfile + Compose file that's ready for CI. A typical
`.github/workflows/ci.yml` looks like this — add it and the pipeline runs on every PR:

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  lint-and-test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - name: Install + test Django
        working-directory: backend-django
        run: |
          python -m venv venv
          source venv/bin/activate
          pip install -r requirements.txt
          pip install flake8 pytest pytest-django
          flake8 . --max-line-length=120 --exclude=venv,migrations
          pytest -q

      - name: Install + test FastAPI
        working-directory: backend-fastapi
        run: |
          python -m venv venv
          source venv/bin/activate
          pip install -r requirements.txt
          pip install pytest httpx
          pytest -q

  build-images:
    runs-on: ubuntu-latest
    needs: lint-and-test
    steps:
      - uses: actions/checkout@v4

      - name: Log in to GHCR
        uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: Build + push Django image
        uses: docker/build-push-action@v6
        with:
          context: backend-django
          push: true
          tags: ghcr.io/${{ github.repository }}/django:latest

      - name: Build + push FastAPI image
        uses: docker/build-push-action@v6
        with:
          context: backend-fastapi
          push: true
          tags: ghcr.io/${{ github.repository }}/fastapi:latest

  smoke-test:
    runs-on: ubuntu-latest
    needs: build-images
    steps:
      - uses: actions/checkout@v4

      - name: Spin up Compose stack
        run: docker compose up -d --build

      - name: Wait for healthy
        run: |
          for i in $(seq 1 30); do
            docker compose ps | grep -q "healthy" && break
            sleep 2
          done
          docker compose ps

      - name: Probe endpoints
        run: |
          curl -fsS http://localhost:8000/health/        | tee /tmp/health.txt
          curl -fsS http://localhost:8001/openapi.json | jq ".info.title" >/dev/null

      - if: always()
        name: Dump logs on failure
        run: docker compose logs --no-color

      - name: Tear down
        run: docker compose down -v
```

The pipeline gives you, in order: **lint + unit tests**, **GHCR image build & push**,
then a **Compose smoke test** that boots the full stack and curls `/health/` + the
FastAPI OpenAPI schema.

---

## 🚢 Deployment notes

For a minimal VPS / single-host deploy:

```bash
git clone <this-repo>
cd mobile-difference
cp .env.example .env  # then fill in strong SECRET_KEY / POSTGRES_PASSWORD
docker compose up -d --build
docker compose exec django python manage.py migrate
docker compose exec django python manage.py createsuperuser
```

Recommended:

- Front the stack with **nginx + Let's Encrypt** for TLS.
- Use `gunicorn` (already in `requirements.txt`) instead of `runserver`:
  `gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3`.
- Point a managed Postgres + managed Redis at `DB_HOST` / `REDIS_HOST` in `.env`.
- Leave `DEV_EASY_ADMIN` and `DEV_AUTO_ADMIN_PASSWORD` **unset** in production.

---

## 🧯 Troubleshooting

| Symptom                                          | Cause / Fix                                                                          |
|--------------------------------------------------|--------------------------------------------------------------------------------------|
| `django.db.utils.OperationalError` on first boot | DB not ready yet. Compose already retries on `pg_isready`; if it persists, `docker compose restart django`. |
| Empty AI search result                           | No `GEMINI_API_KEY` set → stub specs are returned.                                  |
| 403 from upstream scraper                        | Wikipedia REST may rate-limit; add `SERPER_API_KEY` and retry.                       |
| `cache.get("foo")` returns `None`                | Redis is down or `REDIS_URL` is wrong. Verify with `docker compose ps redis` and `docker compose exec redis redis-cli ping`. |
| `Port 8000 already in use`                       | Stop the conflicting process or change `"8000:8000"` in `docker-compose.yml`.        |

---

## 📜 License

MIT
