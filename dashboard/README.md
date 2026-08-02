# Scholar verification & raw data entry dashboard

A small Flask app, server-rendered with Jinja2, doing two jobs against the
schema in `database/schema.sql`:

1. **Raw data entry** — create kitabs, and add `texts` rows under them.
2. **Scholar verification queue** — review texts with status `pending`,
   `verified`, or `needs_review`, see their `verify_pipeline.py`
   verification history, and submit a `scholar_approvals` decision.

The app never computes `content_checksum` or sets `texts.status` directly —
both are handled by triggers already defined in `database/schema.sql`
(`trg_texts_checksum` and `trg_scholar_approvals_apply`). If either doesn't
fire as expected, that's a schema bug, not something to patch around here.

## Authentication: HTTP Basic Auth (stopgap, not a real user system)

Every route is gated by HTTP Basic Auth (`auth.py`, enforced via a
`before_request` hook — no route can accidentally skip it). Credentials are
one shared username/password, checked against env vars:

- `DASHBOARD_USER` — the username.
- `DASHBOARD_PASSWORD_HASH` — the **SHA-256 hex digest** of the password,
  never the plaintext password itself. Generate it with:

  ```bash
  python3 -c "import hashlib; print(hashlib.sha256(b'your-password-here').hexdigest())"
  ```

If either env var is missing, the app **fails closed** — every route
returns `500` rather than silently becoming open access.

This is deliberately minimal: one shared credential pair, SHA-256 without a
per-user salt, no session/logout flow. It exists to stop the dashboard from
being an open write-access endpoint on a public URL, nothing more. Before
more than a couple of trusted people use this dashboard, replace it with
proper per-scholar accounts backed by the `users` table and its
`api_key_hash` column, already present in `database/schema.sql` (e.g. a
real login form checking `users.api_key_hash`, with `users.role` gating
which actions each account can take).

## Running locally

Assumes `database/schema.sql` has already been applied and
`database/seed_sample.sql` loaded (see the top-level `README.md`).

```bash
pip install -r dashboard/requirements.txt

# Same env var convention as database/pipeline/verify_pipeline.py
export PGHOST=localhost
export PGPORT=5432
export PGDATABASE=islamic_data_center
export PGUSER=idc_admin
export PGPASSWORD=idc_dev_local

# Required — see "Authentication" above
export DASHBOARD_USER=admin
export DASHBOARD_PASSWORD_HASH=$(python3 -c "import hashlib; print(hashlib.sha256(b'change-me').hexdigest())")

python3 dashboard/app.py
# -> http://0.0.0.0:5050 (curl -u admin:change-me http://localhost:5050/)
```

- `/` — list kitabs, create a new kitab.
- `/kitabs/<id>` — list a kitab's texts, add a new text row (parent
  dropdown required for every `text_kind` except `original`).
- `/queue` — scholar verification queue (Bengali UI, per this project's
  convention for scholar/reviewer-facing screens), quick-add scholar form,
  and per-text approval submission.
