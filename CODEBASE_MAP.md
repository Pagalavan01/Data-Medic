# DataMedic — Codebase Map

> Quick-reference for agents navigating this project. Read this first before exploring individual files.

---

## Project Overview

**DataMedic** is a full-stack data quality tool. Users upload a CSV, the backend diagnoses issues (missing values, duplicates, type errors, etc.), and the frontend lets them preview and apply safe cleaning operations — all reversible.

| Layer | Technology | Location |
|-------|-----------|----------|
| Frontend | Next.js 14 (App Router) + TypeScript | `web/` |
| Backend API | FastAPI (Python 3.12) | `api/` |
| Database | Supabase (PostgreSQL) | `supabase/` |
| Deployment | Render.com | `render.yaml` |

---

## Repository Structure

```
Data Medic/
├── api/                          ← FastAPI backend
│   ├── app/
│   │   ├── main.py               ← API routes (entry point)
│   │   ├── engine.py             ← Core data processing logic
│   │   ├── store.py              ← Supabase DB read/write layer
│   │   ├── auth.py               ← Supabase JWT validation
│   │   ├── models.py             ← Pydantic request/response models
│   │   └── supabase_client.py    ← Supabase client singleton
│   ├── tests/
│   │   ├── test_api.py           ← API integration tests
│   │   ├── test_engine.py        ← Engine unit tests
│   │   └── test_performance.py   ← Performance benchmarks
│   ├── requirements.txt          ← Python dependencies
│   ├── .env                      ← Local secrets (not committed)
│   └── .env.example              ← Env var template
│
├── web/                          ← Next.js frontend
│   ├── app/
│   │   ├── page.tsx              ← Root page + all UI components (single-file SPA)
│   │   ├── JanitorQueue.tsx      ← Cleaning queue component (largest component)
│   │   ├── globals.css           ← All CSS styles (single stylesheet)
│   │   └── layout.tsx            ← Root HTML shell / metadata
│   ├── tests/                    ← Playwright e2e tests
│   ├── next.config.ts            ← Next.js config
│   ├── tailwind.config.ts        ← Tailwind config (minimal, CSS vars used instead)
│   ├── package.json              ← Node dependencies
│   └── .env.local                ← Frontend env vars (API URL, Supabase keys)
│
├── supabase/
│   └── migrations/
│       └── 001_initial.sql       ← Full DB schema (tables, RLS policies)
│
├── render.yaml                   ← Render.com deploy config (API service)
├── DataMedic_PRD.md              ← Product requirements document
├── implementation_plan.md        ← Technical implementation plan
└── README.md                     ← General project readme
```

---

## Key Files — What to Edit for Common Tasks

| Task | File(s) to touch |
|------|-----------------|
| Add / change an API endpoint | `api/app/main.py` |
| Change data cleaning logic | `api/app/engine.py` |
| Change how data is stored/fetched from DB | `api/app/store.py` |
| Add a new Pydantic model / schema | `api/app/models.py` |
| Change authentication logic | `api/app/auth.py` |
| Add/modify a UI page or component | `web/app/page.tsx` |
| Add/modify the Janitor cleaning UI | `web/app/JanitorQueue.tsx` |
| Change any styling | `web/app/globals.css` |
| Change page `<head>` / metadata / fonts | `web/app/layout.tsx` |
| Add/modify DB tables or RLS policies | `supabase/migrations/001_initial.sql` |
| Add Python packages | `api/requirements.txt` |
| Add Node packages | `web/package.json` |

---

## API — Route Overview

All routes are defined in `api/app/main.py`. Base URL is set by `NEXT_PUBLIC_API_URL` in the frontend `.env.local`.

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/datasets` | Upload a CSV, create dataset |
| `GET` | `/datasets/{id}` | Fetch dataset metadata + health/issues |
| `GET` | `/datasets/{id}/preview` | Get first N rows + column list |
| `GET` | `/datasets/{id}/export/{kind}` | Download cleaned CSV or report |
| `POST` | `/datasets/{id}/fix` | Apply a single cleaning operation |
| `POST` | `/datasets/{id}/batch-fix` | Apply multiple operations at once |
| `POST` | `/datasets/{id}/undo` | Undo last operation |
| `POST` | `/datasets/{id}/redo` | Redo last undone operation |
| `DELETE`| `/session` | Clear all guest session data |

---

## Frontend — Component Map

The frontend lives almost entirely in two files. Components are **not** in separate files — they are co-located in `page.tsx`.

| Component | File | Purpose |
|-----------|------|---------|
| `Home` | `web/app/page.tsx` | Root shell, global state, routing between pages |
| `Sidebar` | `web/app/page.tsx` | Left nav (Dashboard, Doctor, Janitor, etc.) |
| `Empty` | `web/app/page.tsx` | Upload prompt when no dataset loaded |
| `Dashboard` | `web/app/page.tsx` | Overview: health ring, issue summary, quick actions |
| `PreviewCard` | `web/app/page.tsx` | First-5-rows table with export button |
| `Doctor` | `web/app/page.tsx` | Full issue list with severity filter |
| `HistoryPage` | `web/app/page.tsx` | Cleaning history, undo/redo controls |
| `Datasets` | `web/app/page.tsx` | Dataset manager, upload replacement, clear session |
| `Reports` | `web/app/page.tsx` | Export cleaned CSV / cleaning report |
| `SettingsPage` | `web/app/page.tsx` | Privacy/session settings |
| `JanitorQueue` | `web/app/JanitorQueue.tsx` | Full cleaning operations queue (complex, separate file) |

---

## Environment Variables

### Backend — `api/.env` (copy from `api/.env.example`)

| Variable | Purpose |
|----------|---------|
| `SUPABASE_URL` | Supabase project URL |
| `SUPABASE_SERVICE_KEY` | Supabase service role key (bypasses RLS) |
| `SUPABASE_JWT_SECRET` | For validating user JWTs |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins |
| `MAX_UPLOAD_BYTES` | Max CSV upload size (default: 50 MB) |

### Frontend — `web/.env.local` (copy from `web/.env.example`)

| Variable | Purpose |
|----------|---------|
| `NEXT_PUBLIC_API_URL` | Backend API base URL |
| `NEXT_PUBLIC_SUPABASE_URL` | Supabase project URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase anon key (public, safe to expose) |

---

## Running Locally

```bash
# Backend — from the /api directory
pip install -r requirements.txt
uvicorn app.main:app --reload
# Runs at http://localhost:8000

# Frontend — from the /web directory
pnpm install
pnpm dev
# Runs at http://localhost:3000
```

---

## Notes for Agents

- **CSS is a single file** — all styles live in `web/app/globals.css`. There is no component-scoped CSS. The file is densely packed on a few lines.
- **Frontend is a single-page app** — page routing is done via a `page` state string in the `Home` component, not Next.js file-based routing. There are no sub-routes.
- **No separate component files** (except `JanitorQueue.tsx`) — resist the urge to split files unless explicitly asked.
- **Guest sessions** — the app uses anonymous Supabase auth. Data expires after 24 hours. The session ID and dataset ID are stored in `localStorage` under the keys `datamedic-session` and `datamedic-dataset`.
- **Supabase storage** — CSVs are stored in Supabase Storage; metadata, versions, and history live in PostgreSQL tables defined in `supabase/migrations/001_initial.sql`.
- **Deployment** — only the API is currently configured via `render.yaml`. The frontend is expected to be deployed separately (e.g., Vercel).
- **Undo/redo** — the backend supports full undo/redo by storing immutable versioned snapshots of each dataset. See `api/app/store.py` for the version chain logic.
