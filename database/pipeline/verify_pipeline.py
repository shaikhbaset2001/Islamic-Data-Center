#!/usr/bin/env python3
"""
verify_pipeline.py — zero-error verification pipeline for Islamic Data Center.

For every `texts` row with status='pending' belonging to a Quran/Hadith
kitab (the categories that get zero-error verification per the project's
design principles), this script:

  1. Independently recomputes the SHA-256 of `content` and cross-checks it
     against the value the DB trigger already stored in `content_checksum`
     — this catches any tampering or trigger drift, it does not just trust
     the stored value.
  2. Fetches the same unit of text from a registered `verification_sources`
     entry and runs a character-level diff against our stored content.
  3. Logs the outcome (match / minor_diff / major_diff / error) to
     `verification_log`.
  4. Promotes status 'pending' -> 'verified' only on an exact match. Any
     difference leaves the row exactly where a human needs to look at it —
     this script never sets 'published'; that requires a scholar to write a
     row into `scholar_approvals` (see the dashboard, Step 3).

Reference fetching: this environment cannot reach external Quran/Hadith
APIs, so LocalFixtureReferenceProvider reads bundled reference text from
reference_fixtures.json as a stand-in for a live source. The
ReferenceProvider interface is the seam for swapping in a real HTTP-backed
provider (e.g. a fetched Tanzil export or the sunnah.com API) before running
this against production data.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import psycopg2
import psycopg2.extras

FIXTURE_PATH = Path(__file__).parent / "reference_fixtures.json"

MATCH_RATIO = 1.0
MINOR_DIFF_RATIO_FLOOR = 0.98  # >= this and < 1.0 is a "minor" difference (e.g. one diacritic)


class ReferenceProvider(ABC):
    """Source of trusted reference text to verify our `texts` rows against."""

    @abstractmethod
    def fetch(self, kitab_slug: str, position_ref: str, language_code: str) -> Optional[str]:
        ...


class LocalFixtureReferenceProvider(ReferenceProvider):
    """Reads reference text from a bundled JSON fixture (offline stand-in)."""

    def __init__(self, fixture_path: Path = FIXTURE_PATH):
        with open(fixture_path, encoding="utf-8") as f:
            self._data = json.load(f)

    def fetch(self, kitab_slug: str, position_ref: str, language_code: str) -> Optional[str]:
        kitab_fixtures = self._data.get(kitab_slug, {})
        return kitab_fixtures.get(position_ref)


@dataclass
class VerificationOutcome:
    text_id: int
    position_ref: str
    result: str            # 'match' | 'minor_diff' | 'major_diff' | 'error'
    similarity_score: float
    diff_summary: Optional[str]
    source_content: str
    source_checksum: str


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def classify(stored: str, reference: str) -> tuple[str, float, Optional[str]]:
    ratio = difflib.SequenceMatcher(None, stored, reference).ratio()
    if ratio >= MATCH_RATIO:
        return "match", ratio, None

    diff_lines = list(
        difflib.unified_diff(
            [stored], [reference], fromfile="stored", tofile="reference", lineterm=""
        )
    )
    diff_summary = "\n".join(diff_lines)
    result = "minor_diff" if ratio >= MINOR_DIFF_RATIO_FLOOR else "major_diff"
    return result, ratio, diff_summary


def fetch_pending_originals(conn) -> list[dict]:
    """Quran/Hadith originals awaiting verification."""
    query = """
        SELECT t.text_id, t.kitab_id, k.slug AS kitab_slug, t.position_ref,
               t.language_code, t.content, t.content_checksum
        FROM texts t
        JOIN kitabs k ON k.kitab_id = t.kitab_id
        WHERE t.status = 'pending'
          AND t.text_kind = 'original'
          AND k.kitab_type IN ('quran', 'hadith_collection')
        ORDER BY k.slug, t.position_ref;
    """
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(query)
        return cur.fetchall()


def get_verification_source_id(conn, name: str) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT source_id FROM verification_sources WHERE name = %s", (name,))
        row = cur.fetchone()
        if row is None:
            raise RuntimeError(f"verification_sources row '{name}' not found — seed it first")
        return row[0]


def run(conn, provider: ReferenceProvider, source_name: str, dry_run: bool) -> list[VerificationOutcome]:
    source_id = get_verification_source_id(conn, source_name)
    pending = fetch_pending_originals(conn)
    outcomes: list[VerificationOutcome] = []

    for row in pending:
        recomputed = sha256_hex(row["content"])
        if recomputed != row["content_checksum"]:
            outcome = VerificationOutcome(
                text_id=row["text_id"], position_ref=row["position_ref"], result="error",
                similarity_score=0.0,
                diff_summary=f"Stored checksum {row['content_checksum']} != recomputed {recomputed}",
                source_content="", source_checksum="",
            )
            outcomes.append(outcome)
            continue

        reference = provider.fetch(row["kitab_slug"], row["position_ref"], row["language_code"])
        if reference is None:
            print(f"  [skip] no reference for {row['kitab_slug']}:{row['position_ref']} in {source_name}")
            continue

        result, ratio, diff_summary = classify(row["content"], reference)
        outcomes.append(
            VerificationOutcome(
                text_id=row["text_id"], position_ref=row["position_ref"], result=result,
                similarity_score=round(ratio, 4), diff_summary=diff_summary,
                source_content=reference, source_checksum=sha256_hex(reference),
            )
        )

    if dry_run:
        return outcomes

    with conn.cursor() as cur:
        for o in outcomes:
            cur.execute(
                """
                INSERT INTO verification_log
                    (text_id, source_id, source_content, source_checksum, result, diff_summary, similarity_score, checked_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (o.text_id, source_id, o.source_content, o.source_checksum or sha256_hex(""),
                 o.result, o.diff_summary, o.similarity_score, "verify_pipeline"),
            )
            if o.result == "match":
                cur.execute(
                    "UPDATE texts SET status = 'verified' WHERE text_id = %s AND status = 'pending'",
                    (o.text_id,),
                )
    conn.commit()
    return outcomes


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
    parser.add_argument("--source-name", default="Tanzil.net (Uthmani)",
                         help="Row in verification_sources to attribute this run to")
    parser.add_argument("--dry-run", action="store_true", help="Report only; do not write to the database")
    args = parser.parse_args()

    conn = get_connection(args)
    try:
        provider = LocalFixtureReferenceProvider()
        outcomes = run(conn, provider, args.source_name, args.dry_run)
        print_report(outcomes)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
