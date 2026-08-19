# DataMedic

DataMedic is a guest-first CSV diagnosis and cleaning workspace. The repository contains a Next.js dashboard (`web/`) and a FastAPI/Pandas service (`api/`).

## Run locally

1. Start the API: `cd api; python -m venv .venv; .venv\\Scripts\\activate; pip install -r requirements.txt; uvicorn app.main:app --reload --port 8000`
2. Start the web app: `cd web; npm install; npm run dev`
3. Open `http://localhost:3000`. The browser creates an anonymous local session automatically.

Copy `web/.env.example` to `.env.local` to point the UI at a deployed API. Copy `api/.env.example` to `.env` to configure Supabase in production. Without Supabase, the API runs with temporary local session storage for development.

## Deployment

- Deploy `web` to Vercel with `NEXT_PUBLIC_API_URL` set to the Render API URL.
- Deploy `api` to Render using `render.yaml` and set `CORS_ORIGINS`, `SUPABASE_URL`, and `SUPABASE_SERVICE_ROLE_KEY`.
- Apply `supabase/migrations/001_initial.sql`; create private `datasets` and `exports` buckets. The included migration documents the required row-level security policies.

Uploaded data is session-scoped and configured for a 24-hour retention window. Scheduled cleanup is provided by `POST /maintenance/expire` and should be invoked daily by a protected platform cron job.
