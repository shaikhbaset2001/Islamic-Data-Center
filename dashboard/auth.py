"""HTTP Basic Auth stopgap for the dashboard.

Every route needs this — an unauthenticated write-access dashboard for
Quran/Hadith data is not acceptable on a public URL, even briefly. This is
deliberately minimal (one shared username/password, SHA-256 without a
per-user salt) and is NOT a real user system. Before more than a couple of
trusted people use this dashboard, replace it with proper per-scholar
accounts backed by the `users` / `api_key_hash` columns already in
database/schema.sql — see dashboard/README.md.
"""

from __future__ import annotations

import hashlib
import hmac
import os

from flask import Response, request


def _expected_username() -> str | None:
    return os.environ.get("DASHBOARD_USER")


def _expected_password_hash() -> str | None:
    return os.environ.get("DASHBOARD_PASSWORD_HASH")


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _unauthorized() -> Response:
    resp = Response(
        "Authentication required.",
        401,
        {"WWW-Authenticate": 'Basic realm="Islamic Data Center Dashboard"'},
    )
    return resp


def check_request_auth() -> Response | None:
    """Call from a before_request hook. Returns a 401 Response to abort the
    request, or None to let it through."""
    expected_user = _expected_username()
    expected_hash = _expected_password_hash()
    if not expected_user or not expected_hash:
        # Fail closed: an unconfigured dashboard must not silently become
        # open access. Set DASHBOARD_USER / DASHBOARD_PASSWORD_HASH.
        return Response(
            "Dashboard authentication is not configured "
            "(DASHBOARD_USER / DASHBOARD_PASSWORD_HASH env vars are missing).",
            500,
        )

    auth = request.authorization
    if auth is None:
        return _unauthorized()

    username_ok = hmac.compare_digest(auth.username or "", expected_user)
    password_ok = hmac.compare_digest(_sha256_hex(auth.password or ""), expected_hash)
    if not (username_ok and password_ok):
        return _unauthorized()

    return None
