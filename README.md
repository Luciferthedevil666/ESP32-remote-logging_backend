# ESP32 remote logging backend

FastAPI receives ESP32 log batches and stores them in Supabase PostgreSQL. Admin endpoints provide device management, log search, statistics, and CSV export.

## Local setup

Copy `.env.example` to `.env` and set `SUPABASE_DB_URL`, `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH`, and `SESSION_SECRET`. Use a PostgreSQL connection URL for the restricted `wms_app` role, not a Supabase API key. Run `pip install -r requirements.txt` and `uvicorn app.main:app --reload`.

The database schema and indexes are in `database/`. Apply them in Supabase before starting a new project. Run tests with `python -m pytest tests`.

## Render

The root `render.yaml` defines the web service. `.python-version` pins Python 3.12 for the pinned dependencies. Set `SUPABASE_DB_URL`, `ADMIN_USERNAME`, and `ADMIN_PASSWORD_HASH` as private Render environment variables. Render generates `SESSION_SECRET`. Check `/health` after deployment.

The Vercel frontend proxies `/api/*` and `/health` to this service. Device firmware calls the Render HTTPS `/api/v1/logs/batch` endpoint directly with its own bearer key.
