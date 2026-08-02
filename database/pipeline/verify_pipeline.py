#!/usr/bin/env python3
"""
verify_pipeline.py — CLI entry point for the zero-error verification pipeline.

The actual checksum/diff/promotion logic lives in
dashboard/verification_core.py, shared with the dashboard's in-UI "Run
verification" action so the two callers can never drift apart. See that
module's docstring for what the pipeline does.

That module lives in dashboard/, not here, on purpose: dashboard/ is what
actually gets deployed (e.g. to Vercel with Root Directory=dashboard),
while this script is local/CLI-only and never deployed. Keeping the shared
module on the deployed side and having this local-only script reach out to
it — rather than the other way around — means the deployed app never has a
dependency on a directory that isn't part of its own bundle. (An earlier
version did it backwards and it broke production: the dashboard imported a
module from database/pipeline/, which doesn't exist inside a Vercel
deployment scoped to dashboard/, so every route crashed with
ModuleNotFoundError at import time.)
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg2

# See the module docstring above for why this reaches into dashboard/
# rather than the shared module living here.
_DASHBOARD_DIR = Path(__file__).resolve().parent.parent.parent / "dashboard"
if str(_DASHBOARD_DIR) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD_DIR))

from verification_core import DEFAULT_SOURCE_NAME, LocalFixtureReferenceProvider, VerificationOutcome, run  # noqa: E402


def print_report(outcomes: list[VerificationOutcome]) -> None:
    if not outcomes:
        print("No pending Quran/Hadith originals found (nothing to verify).")
        return

    for o in outcomes:
        icon = {"match": "OK", "minor_diff": "MINOR", "major_diff": "MAJOR", "error": "ERROR"}[o.result]
        print(f"[{icon:5s}] text_id={o.text_id:<4} {o.position_ref:<8} similarity={o.similarity_score}")
        if o.diff_summary:
            for line in o.diff_summary.splitlines():
                print(f"          {line}")

    matched = sum(1 for o in outcomes if o.result == "match")
    print(f"\n{matched}/{len(outcomes)} verified and promoted to 'verified' status.")


def get_connection(args: argparse.Namespace):
    return psycopg2.connect(
        host=args.host, port=args.port, dbname=args.dbname, user=args.user, password=args.password,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default=os.environ.get("PGHOST", "localhost"))
    parser.add_argument("--port", default=os.environ.get("PGPORT", "5432"))
    parser.add_argument("--dbname", default=os.environ.get("PGDATABASE", "islamic_data_center"))
    parser.add_argument("--user", default=os.environ.get("PGUSER", "idc_admin"))
    parser.add_argument("--password", default=os.environ.get("PGPASSWORD", "idc_dev_local"))
    parser.add_argument("--source-name", default=DEFAULT_SOURCE_NAME,
                         help="Row in verification_sources to attribute this run to")
    parser.add_argument("--dry-run", action="store_true", help="Report only; do not write to the database")
    args = parser.parse_args()

    conn = get_connection(args)
    try:
        provider = LocalFixtureReferenceProvider()
        outcomes = run(conn, provider, source_name=args.source_name, dry_run=args.dry_run)
        print_report(outcomes)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
