"""JWT validation for DataMedic.

The frontend calls supabase.auth.signInAnonymously() and sends:
  Authorization: Bearer <supabase-jwt>
  X-Session-Id: <user-uuid>   (kept for backwards compat / quick lookup)

validate_jwt() verifies the JWT against Supabase's public JWKS, extracts
the 'sub' claim (user UUID), and returns it as the authoritative owner_id.

The service-role key is never involved here — validation uses public key material.
"""
from __future__ import annotations
import os
from typing import Optional

import httpx
from fastapi import HTTPException
from jose import JWTError, jwt


# Cache the JWKS in memory for the process lifetime — they change rarely.
_jwks: Optional[dict] = None


def _get_jwks() -> dict:
    global _jwks
    if _jwks is not None:
        return _jwks
    base_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    if not base_url:
        raise RuntimeError("SUPABASE_URL must be set.")
    url = f"{base_url}/auth/v1/.well-known/jwks.json"
    print(f"DIAGNOSTIC: fetching JWKS from {repr(url)}")
    try:
        resp = httpx.get(url, timeout=10)
        resp.raise_for_status()
    except Exception as exc:
        print(f"DIAGNOSTIC FAILED: {repr(exc)}")
        raise
    _jwks = resp.json()
    return _jwks


def validate_jwt(authorization: Optional[str]) -> str:
    """Validate a Supabase JWT and return the user UUID (owner_id).

    Raises HTTP 401 on any validation failure.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing or malformed Authorization header.")
    token = authorization.removeprefix("Bearer ").strip()
    try:
        jwks = _get_jwks()
        # Decode the header to find the key id (kid)
        header = jwt.get_unverified_header(token)
        # Find the matching key in the JWKS
        matching_key = None
        for key in jwks.get("keys", []):
            if key.get("kid") == header.get("kid"):
                matching_key = key
                break
        if matching_key is None and jwks.get("keys"):
            # Fall back to the first key if kid is absent (some Supabase versions)
            matching_key = jwks["keys"][0]
        if matching_key is None:
            raise HTTPException(401, "No matching public key found for JWT.")
        # Use only the algorithm declared by the matched key.
        # This keeps the allowed-alg list tight (currently ES256 for Supabase)
        # while automatically tracking any future key rotation Supabase performs.
        key_alg = matching_key.get("alg")
        if not key_alg:
            # Derive alg from kty as a safe fallback (EC→ES256, RSA→RS256)
            kty = matching_key.get("kty", "")
            key_alg = "ES256" if kty == "EC" else "RS256"
        claims = jwt.decode(
            token,
            matching_key,
            algorithms=[key_alg],
            options={"verify_aud": False},
        )
        user_id: Optional[str] = claims.get("sub")
        if not user_id:
            raise HTTPException(401, "JWT is missing subject claim.")
        return user_id
    except HTTPException:
        raise
    except JWTError as exc:
        raise HTTPException(401, f"Invalid JWT: {exc}") from exc
    except Exception as exc:
        raise HTTPException(401, f"Token validation failed: {exc}") from exc
