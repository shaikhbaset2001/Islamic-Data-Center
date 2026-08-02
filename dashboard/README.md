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

## Known gap: no authentication

This dashboard has **no login and no access control**. Anyone who can reach
it can insert data or record scholar approvals. It is intended for a
local/dev environment only — do not deploy it anywhere reachable outside a
trusted network until an auth layer (e.g. reusing `users.role` /
`api_key_hash` from the schema, or a proper session-based login) is added.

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

python3 dashboard/app.py
# -> http://0.0.0.0:5050
```

- `/` — list kitabs, create a new kitab.
- `/kitabs/<id>` — list a kitab's texts, add a new text row (parent
  dropdown required for every `text_kind` except `original`).
- `/queue` — scholar verification queue (Bengali UI, per this project's
  convention for scholar/reviewer-facing screens), quick-add scholar form,
  and per-text approval submission.
