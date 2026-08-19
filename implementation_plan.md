# Supabase Integration for DataMedic FastAPI Backend

## Background

The FastAPI backend currently stores everything on the local filesystem via `store.py` (under `.data/`). Supabase DB tables and private Storage buckets already exist. This plan wires the backend to use them — replacing `store.py` with a Supabase-backed equivalent — without rewriting `main.py`'s endpoints or the frontend.

The frontend uses an anonymous `X-Session-Id` UUID header (not a JWT). The backend must validate that this UUID identifies a legitimate, unexpired Supabase anonymous auth session before allowing access to data.

---

## How the current session model works

The frontend generates a random UUID and stores it in `localStorage` as `datamedic-session`. It sends it as `X-Session-Id` on every request. The current backend treats it as an opaque session key for filesystem scoping.

The Supabase schema has `dataset_sessions.owner_id` which is a FK to `auth.users(id)`. This means the session ID **must** be a valid Supabase `auth.users` UUID.

### Two viable approaches:

**Option A – Supabase Anonymous Auth (Recommended)**  
The frontend calls `supabase.auth.signInAnonymously()` on first load, receives a JWT + user UUID, stores both, and sends:
- `X-Session-Id: <user_uuid>` (already done)
- `Authorization: Bearer <jwt>` (new)

The backend validates the JWT using the Supabase JWKS endpoint, extracts the `sub` (user UUID), and uses that as `owner_id`. This is proper ownership enforcement.

**Option B – Treat session ID as owner_id directly (Service-role bypass)**  
Backend uses the service-role key to bypass RLS and just uses the `X-Session-Id` as `owner_id` directly in all queries — trusting that only the real session holder knows their UUID.

> [!IMPORTANT]
> **Decision required**: Which session approach should we use?
>
> - **Option A** (Anonymous Auth JWT) is architecturally correct. RLS is enforced as designed. The frontend needs ~10 lines added to call `supabase.auth.signInAnonymously()` and send the `Authorization` header. This is the intended pattern for the existing schema.
> - **Option B** (trust X-Session-Id) is simpler. The backend uses the service-role key for all DB operations, treats the `X-Session-Id` UUID as the `owner_id`, and enforces ownership in-query (e.g., `WHERE dataset_sessions.owner_id = :session_id`). This skips JWT validation but still enforces scoping.

I will proceed with **Option A** (the architecturally correct path) but the plan is structured so Option B can be swapped in by removing the JWT validation step.

---

## Open Questions

> [!IMPORTANT]
> **Q1: Session identity** — Should the frontend create a real Supabase anonymous auth session (Option A), or should we treat the `X-Session-Id` UUID as an opaque owner key and skip JWT validation (Option B)?  
> Option A requires small frontend changes (~10 lines). Option B touches only the backend.

> [!NOTE]
> **Q2: Temporary file cleanup** — Pandas needs to read and write files. I'll use Python's `tempfile` module so temp files are auto-deleted. No `.data/` directory will be used.

---

## Proposed Changes

### Backend — `api/`

---

#### [MODIFY] [requirements.txt](file:///d:/Data%20Medic/api/requirements.txt)
Add `python-jose[cryptography]` for JWT validation and `python-dotenv` for loading `.env` locally.

```
python-jose[cryptography]==3.3.0
python-dotenv==1.0.1
```

---

#### [NEW] `api/app/supabase_client.py`
Thin module that initialises a single `supabase-py` client with the service-role key (server-side only). Reads `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` from environment. Raises a clear startup error if either is missing.

---

#### [NEW] `api/app/auth.py`
JWT validation helper. Uses the Supabase JWKS endpoint (`{SUPABASE_URL}/auth/v1/jwks`) to verify the `Authorization: Bearer <token>` header and return the validated user UUID.

For **Option B** (no JWT): this file just validates that `X-Session-Id` is a valid UUID and returns it directly.

---

#### [MODIFY] [store.py](file:///d:/Data%20Medic/api/app/store.py)
Full replacement of the filesystem implementation with a Supabase-backed one that preserves the **exact same function signatures** called by `main.py`:

| Function | Current (filesystem) | New (Supabase) |
|---|---|---|
| `create(sid, filename, df)` | writes pickle + meta.json | inserts `dataset_sessions` row, uploads CSV to `datasets` bucket, inserts `dataset_versions` row, inserts `column_profiles` + `issues` rows |
| `read_meta(sid, did)` | reads meta.json | queries `dataset_sessions` + `dataset_versions` to build equivalent meta dict |
| `write_meta(sid, did, meta)` | writes meta.json | updates `dataset_sessions.active_version_id` + cursor (stored in a new `cursor` JSONB column or separate tracking) |
| `frame(sid, did, version_id)` | reads pickle | downloads CSV from `datasets` bucket to temp file, returns DataFrame |
| `commit(sid, did, df, operation)` | writes pickle + updates meta | uploads new version CSV to Storage, inserts `dataset_versions` row, inserts `cleaning_operations` rows, updates `dataset_sessions` |
| `move(sid, did, direction)` | updates cursor in meta.json | updates `dataset_sessions.active_version_id` based on version history |
| `delete_session(sid)` | rmtree | deletes `dataset_sessions` row (cascade deletes children); removes Storage objects |
| `expire()` | scans filesystem | queries expired sessions, removes Storage objects, deletes rows |

**Critical design note on the meta dict shape:** `main.py` uses:
```python
meta['history']      # list of operation step lists  
meta['cursor']       # integer index
meta['versions']     # list of version UUIDs in order
meta['active_version_id']
meta['id'], meta['filename'], meta['created_at']
```
The new `store.py` will reconstruct this dict from the DB on every `read_meta()` call — fetching `dataset_versions` ordered by `version_number` and `cleaning_operations` ordered by creation.

**Cursor tracking:** The current `dataset_sessions` schema has `active_version_id` but no explicit cursor or versions-list. We need to derive the cursor from `version_number` of the active version. We store the truncated version list in `dataset_sessions` as a new `jsonb` field, OR we derive it from DB ordering.

> [!WARNING]
> The `dataset_sessions` table does not have a `cursor` column or a `versions` JSON array. The simplest way to support undo/redo without schema changes is to store a lightweight JSON blob in a `metadata jsonb` column on `dataset_sessions`. **However** — the user said do not change the schema unless absolutely necessary.
>
> **Alternative (no schema change):** Derive the cursor from `active_version_id`'s `version_number` in `dataset_versions`. Store the full ordered list by `version_number`. Undo/redo just changes `active_version_id` to the version at `current_version_number - 1` or `+ 1`. This works perfectly because versions are already ordered by `version_number`.
>
> For the history, derive it from `cleaning_operations` rows joined to `dataset_versions` ordered by `version_number`.

This approach works with **zero schema changes**.

---

#### [MODIFY] [main.py](file:///d:/Data Medic/api/app/main.py)
Minimal changes only:
1. Import and call the new JWT validation helper in the `session()` dependency to validate `Authorization` header (Option A) or validate UUID (Option B).
2. Remove the `expire()` call body — Storage cleanup is now handled in `store.expire()`.
3. Keep all endpoints identical.

---

#### [MODIFY] [.env.example](file:///d:/Data%20Medic/api/.env.example)
```
CORS_ORIGINS=http://localhost:3000
MAX_UPLOAD_BYTES=52428800
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key-here
# DATA_ROOT is no longer used
```

---

### Frontend — `web/` (Option A only)

---

#### [MODIFY] [page.tsx](file:///d:/Data%20Medic/web/app/page.tsx) + [JanitorQueue.tsx](file:///d:/Data%20Medic/web/app/JanitorQueue.tsx)

Add Supabase anonymous auth:
1. On first load, call `supabase.auth.signInAnonymously()`.
2. Store the JWT in `localStorage` alongside the session UUID.
3. Include `Authorization: Bearer <jwt>` in every API request header.

The `X-Session-Id` header continues to be sent (used for quick UUID lookup and human-readable session routing).

If we choose Option B, **no frontend changes are needed**.

---

### Git hygiene — root `.gitignore`

#### [MODIFY] [.gitignore](file:///d:/Data%20Medic/.gitignore)
Add missing entries:
```
*.pyc
api/.data/       # already present, keep
api/__pycache__/ # add
*.pyc            # add
```

---

## Verification Plan

### Automated Tests
```bash
cd api
.venv/Scripts/python.exe -m pytest tests/ -v
```

### Manual Verification
1. Start backend: `uvicorn app.main:app --reload`
2. Start frontend: `pnpm dev`
3. Upload a CSV → verify row appears in `dataset_sessions` Supabase table
4. Verify CSV file exists in Supabase `datasets` Storage bucket
5. Apply a cleaning operation → verify new row in `dataset_versions` and `cleaning_operations`
6. Undo → verify `active_version_id` changes in `dataset_sessions`
7. Export CSV → verify streaming download works
8. Delete session → verify rows are removed from all tables and Storage files deleted
9. Confirm no files written to `.data/`
