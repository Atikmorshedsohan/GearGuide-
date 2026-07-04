# Setup

## 1. Prerequisites
- Docker + Docker Compose
- (Optional) API keys: `SERPER_API_KEY`, `ANTHROPIC_API_KEY`

## 2. Configure
```bash
cp .env.example .env
# Edit .env and set:
#   - DJANGO_SECRET_KEY (random string)
#   - POSTGRES_PASSWORD
#   - SERPER_API_KEY (optional but recommended)
#   - ANTHROPIC_API_KEY (optional, enables real extraction)
```

## 3. Boot
```bash
docker compose up --build
```

Services:
- Django → http://localhost:8000
- FastAPI → http://localhost:8001/docs
- Postgres → localhost:5432
- Redis → localhost:6379

## 4. Create admin user
```bash
docker compose exec django python manage.py createsuperuser
```

## 5. Try a comparison
1. Open http://localhost:8000
2. Click **Start Comparing**
3. Enter `Samsung Galaxy S24 Ultra` and `iPhone 15 Pro Max`
4. Set a budget and adjust priority weights
5. Click **Compare →**

## 6. Local dev (no Docker)

```bash
# Terminal 1 — Django
cd backend-django
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver

# Terminal 2 — FastAPI
cd backend-fastapi
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8001
```

You'll need a local Postgres + Redis on default ports.
Update `.env` to point to `localhost` instead of `db` / `redis`.

## 7. Running tests
```bash
docker compose exec django python manage.py test
docker compose exec fastapi pytest
```

## Troubleshooting
- **`django.db.utils.OperationalError`** → DB not ready. Wait 5s and retry.
- **Empty extraction result** → No LLM key set. Stub specs are returned.
- **403 from GSMArena** → Set a real User-Agent in `scraper.py` or use proxies.
