"""Supabase service-role client — server-side only.

Never expose SUPABASE_SERVICE_ROLE_KEY to the frontend.
This module is imported only by store.py and auth.py.
"""
from __future__ import annotations
import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from supabase import Client

_client: 'Client' | None = None


def get_client() -> 'Client':
    """Return a cached Supabase client initialised with the service-role key."""
    global _client
    if _client is None:
        from supabase import create_client
        url = os.environ.get("SUPABASE_URL", "").strip()
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        if not url or not key:
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set in the environment."
            )
        _client = create_client(url, key)
    return _client
