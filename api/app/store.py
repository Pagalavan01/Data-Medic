"""Supabase-backed persistence layer for DataMedic.

Replaces the previous filesystem implementation (.data/).
All dataset files are stored in the private Supabase Storage bucket 'datasets'.
Export files are stored in the private 'exports' bucket.

Function signatures are identical to the old store.py so main.py needs
no structural changes.

Internal meta dict shape returned by read_meta() / create() / commit() / move():
{
    'id': str,                     # dataset_sessions.id
    'session_id': str,             # owner_id (= auth user UUID)
    'filename': str,
    'created_at': str (ISO),
    'original_version_id': str,    # dataset_versions with version_number=0
    'active_version_id': str,
    'versions': list[str],         # ordered list of version UUIDs
    'cursor': int,                 # index of active_version_id in versions
    'history': list[list[dict]],   # grouped by version
}
"""
from __future__ import annotations

import io
import os
import tempfile
import uuid
from datetime import datetime, timezone
from typing import Optional

import pandas as pd

from .supabase_client import get_client

DATASETS_BUCKET = "datasets"
EXPORTS_BUCKET = "exports"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _sb():
    """Shorthand: return the Supabase client."""
    return get_client()


def _storage_path(session_id: str, dataset_id: str, version_id: str) -> str:
    return f"{session_id}/{dataset_id}/{version_id}.csv"


def _upload_frame(df: pd.DataFrame, path: str) -> None:
    """Upload a DataFrame as CSV to the datasets bucket."""
    buf = io.BytesIO(df.to_csv(index=False).encode("utf-8"))
    _sb().storage.from_(DATASETS_BUCKET).upload(
        path=path,
        file=buf.getvalue(),
        file_options={"content-type": "text/csv", "upsert": "true"},
    )


def _download_frame(path: str) -> pd.DataFrame:
    """Download a CSV from the datasets bucket and return a DataFrame."""
    raw: bytes = _sb().storage.from_(DATASETS_BUCKET).download(path)
    return pd.read_csv(io.BytesIO(raw))


def _build_meta(session_id: str, dataset_id: str) -> dict:
    """Reconstruct the meta dict from Supabase tables.

    Reads:
      - dataset_sessions  (id, filename, created_at, active_version_id)
      - dataset_versions  ordered by version_number   → versions list + cursor
      - cleaning_operations joined to dataset_versions → history
    """
    sb = _sb()

    # Fetch session row (ownership already validated by the caller via JWT)
    sess_res = (
        sb.table("dataset_sessions")
        .select("id, filename, created_at, active_version_id, owner_id")
        .eq("id", dataset_id)
        .eq("owner_id", session_id)
        .single()
        .execute()
    )
    if not sess_res.data:
        raise FileNotFoundError("Dataset was not found for this guest session.")
    sess = sess_res.data

    # Fetch ordered version list
    ver_res = (
        sb.table("dataset_versions")
        .select("id, version_number, storage_path")
        .eq("dataset_id", dataset_id)
        .order("version_number")
        .execute()
    )
    versions_rows = ver_res.data or []
    versions: list[str] = [r["id"] for r in versions_rows]
    version_numbers: dict[str, int] = {r["id"]: r["version_number"] for r in versions_rows}

    active_vid = sess["active_version_id"] or (versions[0] if versions else None)
    cursor = version_numbers.get(active_vid, 0) if active_vid else 0
    original_vid = versions[0] if versions else active_vid

    # Fetch cleaning operations grouped by result_version_id
    ops_res = (
        sb.table("cleaning_operations")
        .select(
            "id, result_version_id, operation_type, parameters, "
            "rows_affected, columns_affected, created_at"
        )
        .eq("dataset_id", dataset_id)
        .order("created_at")
        .execute()
    )
    ops_rows = ops_res.data or []

    # Group operations by result_version_id (one "step" per version ≥ 1)
    ops_by_version: dict[str, list[dict]] = {}
    for op in ops_rows:
        vid = op["result_version_id"]
        if vid not in ops_by_version:
            ops_by_version[vid] = []
        ops_by_version[vid].append({
            "id": op["id"],
            "type": op["operation_type"],
            "parameters": op["parameters"] or {},
            "rows_affected": op["rows_affected"],
            "columns_affected": op["columns_affected"],
            "modified_hint": 0,
            "timestamp": op["created_at"],
            "version_id": vid,
        })

    # Build history list in version order (skip version 0 / original)
    history: list[list[dict]] = []
    for vid in versions[1:]:  # skip the original upload version
        step = ops_by_version.get(vid, [])
        if step:
            history.append(step)

    return {
        "id": sess["id"],
        "session_id": sess["owner_id"],
        "filename": sess["filename"],
        "created_at": sess["created_at"],
        "original_version_id": original_vid,
        "active_version_id": active_vid,
        "versions": versions,
        "cursor": cursor,
        "history": history,
    }


# ---------------------------------------------------------------------------
# Public API (same signatures as old store.py)
# ---------------------------------------------------------------------------

def create(session_id: str, filename: str, data: pd.DataFrame) -> dict:
    """Upload a new dataset and create the initial DB records.

    Returns the meta dict.
    """
    sb = _sb()
    dataset_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    # 1. Insert dataset_sessions row
    sb.table("dataset_sessions").insert({
        "id": dataset_id,
        "owner_id": session_id,
        "filename": filename,
        "byte_size": 0,   # We'll update after upload if needed
        "row_count": len(data),
        "column_count": len(data.columns),
        "active_version_id": version_id,
    }).execute()

    # 2. Upload initial CSV to Storage
    storage_path = _storage_path(session_id, dataset_id, version_id)
    _upload_frame(data, storage_path)

    # 3. Insert dataset_versions row (version_number=0 = original)
    sb.table("dataset_versions").insert({
        "id": version_id,
        "dataset_id": dataset_id,
        "storage_path": storage_path,
        "version_number": 0,
    }).execute()

    return {
        "id": dataset_id,
        "session_id": session_id,
        "filename": filename,
        "created_at": now_iso,
        "original_version_id": version_id,
        "active_version_id": version_id,
        "versions": [version_id],
        "cursor": 0,
        "history": [],
    }


def read_meta(session_id: str, dataset_id: str) -> dict:
    """Read and reconstruct the meta dict from Supabase.

    Raises FileNotFoundError if the dataset does not belong to this session.
    """
    return _build_meta(session_id, dataset_id)


def write_meta(session_id: str, dataset_id: str, meta: dict) -> None:
    """Persist the mutable parts of meta back to Supabase.

    Called after move() (undo/redo) to update active_version_id.
    The versions list and history are authoritative in the DB; we only
    need to sync active_version_id here.
    """
    _sb().table("dataset_sessions").update({
        "active_version_id": meta["active_version_id"],
    }).eq("id", dataset_id).eq("owner_id", session_id).execute()


def frame(session_id: str, dataset_id: str, version_id: Optional[str] = None) -> pd.DataFrame:
    """Download the CSV for a given version and return a DataFrame.

    Uses a temporary file for intermediate Pandas processing; the temp
    file is deleted automatically when we leave the context.
    """
    sb = _sb()
    meta = read_meta(session_id, dataset_id)

    target_version = version_id or meta["active_version_id"]
    if target_version not in meta["versions"]:
        raise FileNotFoundError("Dataset version not found.")

    # Fetch storage_path for this version
    ver_res = (
        sb.table("dataset_versions")
        .select("storage_path")
        .eq("id", target_version)
        .single()
        .execute()
    )
    if not ver_res.data:
        raise FileNotFoundError("Dataset version record not found in DB.")

    return _download_frame(ver_res.data["storage_path"])


def commit(session_id: str, dataset_id: str, data: pd.DataFrame, operation: dict | list[dict]) -> dict:
    """Commit a new version: upload CSV, insert DB records, update active version.

    Truncates the redo history (versions after the current cursor) before
    writing the new version — same behaviour as the old store.py.
    """
    sb = _sb()
    meta = read_meta(session_id, dataset_id)

    # Truncate versions/history after cursor (redo branch pruning)
    versions_to_keep = meta["versions"][: meta["cursor"] + 1]
    versions_to_drop = meta["versions"][meta["cursor"] + 1:]

    if versions_to_drop:
        # Collect storage paths BEFORE deleting DB rows (rows are gone after delete).
        paths_to_remove: list[str] = []
        for vid in versions_to_drop:
            try:
                ver_res = (
                    sb.table("dataset_versions")
                    .select("storage_path")
                    .eq("id", vid)
                    .maybe_single()
                    .execute()
                )
                if ver_res and ver_res.data and ver_res.data.get("storage_path"):
                    paths_to_remove.append(ver_res.data["storage_path"])
            except Exception:
                pass  # Non-fatal; worst case Storage object is orphaned

        # Delete cleaning_operations first (FK: result_version_id → dataset_versions.id,
        # no CASCADE in Supabase schema so we must do it manually before deleting versions).
        for vid in versions_to_drop:
            try:
                sb.table("cleaning_operations").delete().eq("result_version_id", vid).execute()
            except Exception:
                pass  # Non-fatal

        # Now delete pruned dataset_versions rows
        for vid in versions_to_drop:
            try:
                sb.table("dataset_versions").delete().eq("id", vid).execute()
            except Exception:
                pass  # Non-fatal

        # Remove Storage objects in a single batch call (best-effort)
        if paths_to_remove:
            try:
                sb.storage.from_(DATASETS_BUCKET).remove(paths_to_remove)
            except Exception:
                pass  # Storage cleanup failure is non-fatal

    # New version
    version_id = str(uuid.uuid4())
    new_version_number = meta["cursor"] + 1
    storage_path = _storage_path(session_id, dataset_id, version_id)

    # Upload new CSV
    _upload_frame(data, storage_path)

    # Insert dataset_versions
    source_version_id = meta["active_version_id"]
    sb.table("dataset_versions").insert({
        "id": version_id,
        "dataset_id": dataset_id,
        "storage_path": storage_path,
        "version_number": new_version_number,
    }).execute()

    # Insert cleaning_operations (one row per operation in the list)
    operations = operation if isinstance(operation, list) else [operation]
    now_iso = datetime.now(timezone.utc).isoformat()
    for op in operations:
        op_id = op.get("id") or str(uuid.uuid4())
        sb.table("cleaning_operations").insert({
            "id": op_id,
            "dataset_id": dataset_id,
            "source_version_id": source_version_id,
            "result_version_id": version_id,
            "operation_type": op["type"],
            "parameters": op.get("parameters", {}),
            "rows_affected": op.get("rows_affected", 0),
            "columns_affected": op.get("columns_affected", 0),
        }).execute()
        op.update({"id": op_id, "version_id": version_id, "timestamp": now_iso})

    # Update active_version_id and counts on the session row
    sb.table("dataset_sessions").update({
        "active_version_id": version_id,
        "row_count": len(data),
        "column_count": len(data.columns),
    }).eq("id", dataset_id).eq("owner_id", session_id).execute()

    # Return fresh meta
    return read_meta(session_id, dataset_id)


def move(session_id: str, dataset_id: str, direction: int) -> dict:
    """Move the active version cursor by +1 (redo) or -1 (undo).

    Updates active_version_id in dataset_sessions.
    Raises ValueError if no version exists in that direction.
    """
    meta = read_meta(session_id, dataset_id)
    target = meta["cursor"] + direction
    if target < 0 or target >= len(meta["versions"]):
        raise ValueError("No version available in that direction.")

    new_active = meta["versions"][target]
    _sb().table("dataset_sessions").update({
        "active_version_id": new_active,
    }).eq("id", dataset_id).eq("owner_id", session_id).execute()

    meta["cursor"] = target
    meta["active_version_id"] = new_active
    return meta


def goto(session_id: str, dataset_id: str, version_id: str) -> dict:
    """Jump directly to any version by its ID.

    Validates the version belongs to this dataset and owner, then
    updates active_version_id. Used for per-item undo/redo.
    Raises ValueError if the version is not found.
    """
    meta = read_meta(session_id, dataset_id)
    if version_id not in meta["versions"]:
        raise ValueError("Version not found for this dataset.")
    _sb().table("dataset_sessions").update({
        "active_version_id": version_id,
    }).eq("id", dataset_id).eq("owner_id", session_id).execute()
    meta["cursor"] = meta["versions"].index(version_id)
    meta["active_version_id"] = version_id
    return meta


def delete_session(session_id: str) -> None:
    """Delete all datasets owned by this session, including Storage files.

    Removes Storage objects first, then deletes the dataset_sessions rows
    (which cascade-delete all child records).
    """
    sb = _sb()

    # Find all datasets for this session
    ds_res = (
        sb.table("dataset_sessions")
        .select("id")
        .eq("owner_id", session_id)
        .execute()
    )
    dataset_ids = [r["id"] for r in (ds_res.data or [])]

    for dataset_id in dataset_ids:
        _delete_dataset_storage(sb, session_id, dataset_id)
        sb.table("dataset_sessions").delete().eq("id", dataset_id).eq("owner_id", session_id).execute()


def _delete_dataset_storage(sb, session_id: str, dataset_id: str) -> None:
    """Remove all Storage objects for a dataset (best-effort)."""
    ver_res = (
        sb.table("dataset_versions")
        .select("storage_path")
        .eq("dataset_id", dataset_id)
        .execute()
    )
    paths = [r["storage_path"] for r in (ver_res.data or []) if r.get("storage_path")]
    if paths:
        try:
            sb.storage.from_(DATASETS_BUCKET).remove(paths)
        except Exception:
            pass  # Non-fatal

    # Also remove export files
    exp_res = (
        sb.table("exports")
        .select("storage_path")
        .eq("dataset_id", dataset_id)
        .execute()
    )
    export_paths = [r["storage_path"] for r in (exp_res.data or []) if r.get("storage_path")]
    if export_paths:
        try:
            sb.storage.from_(EXPORTS_BUCKET).remove(export_paths)
        except Exception:
            pass


def expire() -> int:
    """Clean up expired sessions: remove Storage files and delete DB rows.

    The Supabase cron job deletes expired dataset_sessions rows directly.
    This function is called by POST /maintenance/expire for manual triggers
    or Render cron jobs. It removes orphaned Storage files for any sessions
    that are expired but still have Storage objects.

    Returns the number of dataset rows removed (for compatibility with
    the old filesystem implementation).
    """
    sb = _sb()

    # Find sessions that are past their expiry (service-role sees all)
    now_iso = datetime.now(timezone.utc).isoformat()
    exp_res = (
        sb.table("dataset_sessions")
        .select("id, owner_id")
        .lt("expires_at", now_iso)
        .execute()
    )
    expired = exp_res.data or []

    removed = 0
    for row in expired:
        dataset_id = row["id"]
        session_id = row["owner_id"]
        try:
            _delete_dataset_storage(sb, session_id, dataset_id)
            sb.table("dataset_sessions").delete().eq("id", dataset_id).execute()
            removed += 1
        except Exception:
            continue

    return removed
