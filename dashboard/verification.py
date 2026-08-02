"""Shim to reuse database/pipeline/verification_core.py from the dashboard.

Keeps the checksum/diff/promotion logic in exactly one place
(verification_core.py) instead of duplicating it here — the dashboard's
"Run verification" action and the verify_pipeline.py CLI script must never
drift apart.

Deployment note: this works by adding database/pipeline/ to sys.path at
import time, which assumes that directory is present on disk alongside
dashboard/ (true for local dev and for any deploy that ships the whole
repo). If dashboard/ is ever deployed with a Root Directory that excludes
the rest of the repo (e.g. Vercel with Root Directory=dashboard),
database/pipeline/verification_core.py and reference_fixtures.json must be
explicitly included in the build — see the includeFiles note in
dashboard/vercel.json and dashboard/README.md. This has not been verified
against a real Vercel deploy.
"""

from __future__ import annotations

import sys
from pathlib import Path

_PIPELINE_DIR = Path(__file__).resolve().parent.parent / "database" / "pipeline"
if str(_PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(_PIPELINE_DIR))

from verification_core import (  # noqa: E402
    DEFAULT_SOURCE_NAME,
    LocalFixtureReferenceProvider,
    VerificationOutcome,
    run,
)

__all__ = ["DEFAULT_SOURCE_NAME", "LocalFixtureReferenceProvider", "VerificationOutcome", "run"]
