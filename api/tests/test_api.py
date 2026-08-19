"""Integration tests for DataMedic API with the Supabase-backed store.

The Supabase client and JWT validation are mocked so these tests run without
a real Supabase project or network access.  The in-memory store state is
maintained through a simple dict that mirrors the DB tables.
"""
from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

# Eagerly import these so their module objects exist in sys.modules before the
# autouse patch() fixtures resolve their dotted-name targets.
import app.main  # noqa: F401  (side-effect: registers the FastAPI app)
import app.store  # noqa: F401


# ---------------------------------------------------------------------------
# In-memory Supabase mock
# ---------------------------------------------------------------------------

class _Bucket:
    def __init__(self, store: dict[str, bytes]):
        self._store = store

    def upload(self, path: str, file: bytes, file_options=None):
        self._store[path] = file
        return MagicMock()

    def download(self, path: str) -> bytes:
        if path not in self._store:
            raise FileNotFoundError(f"Storage path not found: {path}")
        return self._store[path]

    def remove(self, paths: list[str]):
        for p in paths:
            self._store.pop(p, None)
        return MagicMock()


class _StorageNS:
    def __init__(self, store: dict[str, bytes]):
        self._store = store

    def from_(self, bucket: str) -> _Bucket:
        return _Bucket(self._store)


class _Table:
    def __init__(self, rows: dict[str, dict]):
        self._rows = rows
        self._filters: list[tuple[str, Any]] = []
        self._select_cols: list[str] | None = None
        self._order_col: str | None = None
        self._insert_data: dict | None = None
        self._update_data: dict | None = None
        self._delete: bool = False
        self._lt_filter: tuple[str, Any] | None = None
        self._is_single: bool = False  # True when .single() or .maybe_single() called

    def select(self, cols: str) -> "_Table":
        self._select_cols = [c.strip() for c in cols.split(",")]
        return self

    def insert(self, data: dict) -> "_Table":
        self._insert_data = data
        return self

    def update(self, data: dict) -> "_Table":
        self._update_data = data
        return self

    def delete(self) -> "_Table":
        self._delete = True
        return self

    def eq(self, col: str, val: Any) -> "_Table":
        self._filters.append((col, val))
        return self

    def lt(self, col: str, val: Any) -> "_Table":
        self._lt_filter = (col, val)
        return self

    def order(self, col: str, **_) -> "_Table":
        self._order_col = col
        return self

    def single(self) -> "_Table":
        self._is_single = True
        return self

    def maybe_single(self) -> "_Table":
        self._is_single = True
        return self

    def execute(self) -> MagicMock:
        result = MagicMock()

        if self._insert_data:
            key = self._insert_data.get("id") or str(uuid.uuid4())
            self._rows[key] = dict(self._insert_data)
            result.data = self._insert_data
            return result

        if self._update_data:
            for row in self._rows.values():
                if self._matches(row):
                    row.update(self._update_data)
            result.data = None
            return result

        if self._delete:
            to_del = [k for k, r in self._rows.items() if self._matches(r)]
            for k in to_del:
                del self._rows[k]
            result.data = None
            return result

        # SELECT
        matched = [r for r in self._rows.values() if self._matches(r)]
        if self._lt_filter:
            col, val = self._lt_filter
            matched = [r for r in matched if r.get(col, "") < val]
        if self._order_col:
            matched.sort(key=lambda r: r.get(self._order_col, 0))
        if self._select_cols:
            matched = [{k: r.get(k) for k in self._select_cols} for r in matched]

        if self._is_single:
            # .single() / .maybe_single() semantics: return scalar or None
            result.data = matched[0] if matched else None
        else:
            # Regular select: always return a list
            result.data = matched

        return result

    def _matches(self, row: dict) -> bool:
        for col, val in self._filters:
            if row.get(col) != val:
                return False
        return True


class InMemoryDB:
    def __init__(self):
        self.dataset_sessions: dict[str, dict] = {}
        self.dataset_versions: dict[str, dict] = {}
        self.cleaning_operations: dict[str, dict] = {}
        self._storage_store: dict[str, bytes] = {}
        self.storage = _StorageNS(self._storage_store)

    def table(self, name: str) -> "_Table":
        return _Table(getattr(self, name))


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def mock_supabase():
    """Replace the real Supabase client with an in-memory one for every test."""
    db = InMemoryDB()
    mock_client = MagicMock()
    mock_client.table = db.table
    mock_client.storage = db.storage

    # Patch where the name is *used*, not where it is defined.
    with patch("app.store.get_client", return_value=mock_client):
        yield mock_client


_FIXED_UUID = str(uuid.uuid4())


@pytest.fixture(autouse=True)
def mock_jwt():
    """Bypass real JWT validation — return a deterministic user UUID."""
    # Patch where main.py imported validate_jwt into its namespace.
    with patch("app.main.validate_jwt", return_value=_FIXED_UUID):
        yield _FIXED_UUID


@pytest.fixture()
def client():
    return TestClient(app.main.app)


def _hdrs(session_id: str | None = None) -> dict:
    sid = session_id or _FIXED_UUID
    return {"X-Session-Id": sid, "Authorization": "Bearer mock-jwt-token"}


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_upload_preview_apply_undo_export(client, mock_jwt):
    hdrs = _hdrs(mock_jwt)

    resp = client.post(
        "/datasets",
        headers=hdrs,
        files={"file": ("example.csv", b"name,age\nAna,20\nAna,20\nBob,\n", "text/csv")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    dataset_id = data["id"]
    v1 = data["active_version_id"]

    # Preview
    preview = client.post(
        f"/datasets/{dataset_id}/operations",
        headers=hdrs,
        json={"version_id": v1, "operation": "remove_duplicates", "parameters": {}, "mode": "preview"},
    )
    assert preview.status_code == 200
    assert preview.json()["impact"]["rows_after"] == 2

    # Apply
    applied = client.post(
        f"/datasets/{dataset_id}/operations",
        headers=hdrs,
        json={"version_id": v1, "operation": "remove_duplicates", "parameters": {}, "mode": "apply"},
    )
    assert applied.status_code == 200

    # Undo
    undo_resp = client.post(f"/datasets/{dataset_id}/undo", headers=hdrs)
    assert undo_resp.status_code == 200
    assert undo_resp.json()["can_undo"] is False

    # Export CSV
    export_resp = client.get(f"/datasets/{dataset_id}/export/csv", headers=hdrs)
    assert export_resp.status_code == 200


def test_batch_safe_fixes_preview_then_apply(client, mock_jwt):
    hdrs = _hdrs(mock_jwt)
    resp = client.post(
        "/datasets",
        headers=hdrs,
        files={"file": ("example.csv", b"name,empty\nAna,\nAna,\n", "text/csv")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    dataset_id = data["id"]
    v1 = data["active_version_id"]

    fixes = [
        {"action": "remove_duplicates", "selected": True, "parameters": {}},
        {"action": "drop_empty_columns", "selected": True, "parameters": {}},
    ]
    preview = client.post(
        f"/datasets/{dataset_id}/fixes/batch",
        headers=hdrs,
        json={"version_id": v1, "fixes": fixes, "mode": "preview"},
    )
    assert preview.status_code == 200
    assert preview.json()["impact"]["rows_after"] == 1

    applied = client.post(
        f"/datasets/{dataset_id}/fixes/batch",
        headers=hdrs,
        json={"version_id": v1, "fixes": fixes, "mode": "apply"},
    )
    assert applied.status_code == 200
    assert applied.json()["dataset"]["column_count"] == 1


def test_stale_version_rejection(client, mock_jwt):
    hdrs = _hdrs(mock_jwt)
    resp = client.post(
        "/datasets",
        headers=hdrs,
        files={"file": ("example.csv", b"name\nAna\nAna\n", "text/csv")},
    )
    data = resp.json()
    dataset_id = data["id"]
    v1 = data["active_version_id"]
    fixes = [{"action": "remove_duplicates", "selected": True, "parameters": {}}]

    r1 = client.post(
        f"/datasets/{dataset_id}/fixes/batch",
        headers=hdrs,
        json={"version_id": v1, "fixes": fixes, "mode": "apply"},
    )
    assert r1.status_code == 200

    # Second apply with stale v1 should be rejected
    r2 = client.post(
        f"/datasets/{dataset_id}/fixes/batch",
        headers=hdrs,
        json={"version_id": v1, "fixes": fixes, "mode": "apply"},
    )
    assert r2.status_code == 409
    assert "stale" in r2.json()["detail"].lower()


def test_ownership_isolation(client, mock_jwt):
    """A dataset created by one user must not be readable by another."""
    hdrs = _hdrs(mock_jwt)
    resp = client.post(
        "/datasets",
        headers=hdrs,
        files={"file": ("example.csv", b"name\nAna\n", "text/csv")},
    )
    dataset_id = resp.json()["id"]

    other_uuid = str(uuid.uuid4())
    with patch("app.main.validate_jwt", return_value=other_uuid):
        other_hdrs = _hdrs(other_uuid)
        res = client.get(f"/datasets/{dataset_id}", headers=other_hdrs)
    assert res.status_code == 404


def test_export_report_includes_history(client, mock_jwt):
    hdrs = _hdrs(mock_jwt)
    resp = client.post(
        "/datasets",
        headers=hdrs,
        files={"file": ("example.csv", b"id,category\n1,Apples\n2,apples\n3,BANANAS\n", "text/csv")},
    )
    data = resp.json()
    dataset_id = data["id"]
    v1 = data["active_version_id"]

    fixes = [{
        "action": "normalize_categories",
        "selected": True,
        "parameters": {
            "column": "category",
            "mappings": [{"variant": "apples", "canonical": "Apples", "enabled": True}],
        },
    }]
    applied = client.post(
        f"/datasets/{dataset_id}/fixes/batch",
        headers=hdrs,
        json={"version_id": v1, "fixes": fixes, "mode": "apply"},
    )
    assert applied.status_code == 200

    report = client.get(f"/datasets/{dataset_id}/export/report", headers=hdrs)
    assert report.status_code == 200
    assert "normalize_categories" in report.text
