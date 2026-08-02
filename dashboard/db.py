"""Database connection helper.

Reads DATABASE_URL (a single connection string) when set — this is the
expected configuration for a hosted deploy (Vercel + a hosted Postgres).
Falls back to the PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD vars, the same
convention as database/pipeline/verify_pipeline.py, for local dev.

DATABASE_URL should point at a *pooled* endpoint (e.g. Neon's `-pooler`
hostname, or Supabase's port-6543 connection string) — see the top-level
README for details. That upstream pooler and the small in-process pool
below solve different problems and both matter under serverless: every
Vercel function invocation is a fresh process, so a bare psycopg2.connect()
per request would open a brand-new connection every time and can exhaust a
small Postgres instance's connection limit under any real load. This
module keeps a tiny SimpleConnectionPool (1-3 connections) alive for the
lifetime of the process and reuses it across requests handled by that
(warm) process.
"""

from __future__ import annotations

import os
from contextlib import contextmanager

import psycopg2.extras
from psycopg2.pool import SimpleConnectionPool

_pool: SimpleConnectionPool | None = None


def _connect_kwargs() -> dict:
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        return {"dsn": database_url}
    return {
        "host": os.environ.get("PGHOST", "localhost"),
        "port": os.environ.get("PGPORT", "5432"),
        "dbname": os.environ.get("PGDATABASE", "islamic_data_center"),
        "user": os.environ.get("PGUSER", "idc_admin"),
        "password": os.environ.get("PGPASSWORD", "idc_dev_local"),
    }


def _get_pool() -> SimpleConnectionPool:
    global _pool
    if _pool is None:
        _pool = SimpleConnectionPool(
            1, 3, cursor_factory=psycopg2.extras.RealDictCursor, **_connect_kwargs()
        )
    return _pool


@contextmanager
def get_db_connection():
    """Borrow a pooled connection for the duration of a `with` block.

    Always returned to the pool via putconn(), never closed outright, so
    the pool stays warm across requests handled by the same process.
    """
    conn = _get_pool().getconn()
    try:
        yield conn
    finally:
        _get_pool().putconn(conn)
