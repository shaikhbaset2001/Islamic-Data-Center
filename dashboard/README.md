# Islamic Data Center — admin dashboard

A small Flask app, server-rendered with Jinja2, themed "Ledger & Seal" (see
`static/style.css`), covering most of `database/schema.sql` from the web:

1. **Overview** (`/`) — live stat counts, nothing hardcoded.
2. **Kitabs** (`/kitabs`, `/kitabs/<id>`) — create/edit/delete kitabs, and
   create/edit/delete their `texts` rows.
3. **Authors** (`/authors`) — create/list; this is the source of the
   `translator_author_id` dropdown for translation/tafsir texts.
4. **Scholars** (`/scholars`) — create/list with real approval counts, and
   an active/inactive toggle.
5. **Verification queue** (`/queue`) — review texts with status `pending`,
   `verified`, or `needs_review`, see their verification history, run
   verification directly from the UI (reuses `verification_core.py`, in
   this same directory — the same code `database/pipeline/verify_pipeline.py`'s
   CLI uses, not a duplicate; see "Why verification_core.py lives here"
   below), and submit a `scholar_approvals` decision.

## Why verification_core.py lives here, not in database/pipeline/

`verification_core.py` is the single implementation of the checksum/diff/
promotion logic, used by both this app and the CLI script
`database/pipeline/verify_pipeline.py`. It lives inside `dashboard/`
because **dashboard/ is what actually gets deployed** (e.g. to Vercel with
Root Directory=`dashboard`), while `verify_pipeline.py` is a local/CLI-only
script that is never deployed. `verify_pipeline.py` reaches into
`dashboard/` via an explicit `sys.path` insertion to import it; `app.py`
just imports it directly, same-directory.

This the opposite of an earlier version, which put the shared module in
`database/pipeline/` and had the dashboard reach out to it — that broke in
production: a Vercel deployment scoped to Root Directory=`dashboard` only
bundles files inside `dashboard/`, so the cross-directory import raised
`ModuleNotFoundError` the moment `app.py` loaded, which crashed every
route (`FUNCTION_INVOCATION_FAILED`), including the home page, since the
error happened at import time before any route could even run. If you're
adding a new shared module or file `app.py` needs at runtime (including
non-`.py` files like `reference_fixtures.json`), keep it inside
`dashboard/` and add it to `vercel.json`'s `includeFiles` if it's not a
`.py` file — never add a new reach outside this directory.

The app never computes `content_checksum` or sets `texts.status` directly —
both are handled by triggers already defined in `database/schema.sql`
(`trg_texts_checksum` and `trg_scholar_approvals_apply`). If either doesn't
fire as expected, that's a schema bug, not something to patch around here.
Kitab/text deletion follow the same principle: blocked with an explicit
reason (still has texts / still referenced as `parent_text_id`) rather than
a silent no-op or a cascading delete of real content.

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

## Database connection: DATABASE_URL vs. PG* vars

`db.py` reads a single `DATABASE_URL` connection string when set — this is
the expected configuration for a hosted deploy. If it's not set, it falls
back to the `PGHOST`/`PGPORT`/`PGDATABASE`/`PGUSER`/`PGPASSWORD` vars, the
same convention as `database/pipeline/verify_pipeline.py`, for local dev
against a plain local Postgres.

**`DATABASE_URL` must point at a pooled endpoint**, not a direct
connection string — e.g.:

- Neon: the connection string containing `-pooler` in the hostname (Neon
  gives you both a direct and a pooled string; use the pooled one).
- Supabase: the pooled connection string on **port 6543** (the "Transaction"
  or "Session" pooler mode), not the direct port-5432 string.

This matters because every Vercel function invocation is a fresh process.
On top of using a pooled upstream endpoint, `db.py` also keeps a small
in-process `psycopg2.pool.SimpleConnectionPool` (1-3 connections) alive for
the lifetime of each warm process, so requests handled by the same process
reuse connections instead of opening a new one every time. The two pools
solve different problems (upstream: many serverless processes sharing a
small Postgres connection limit; in-process: not re-connecting on every
request within one process) and both matter here.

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
# (or set DATABASE_URL instead of the PG* vars above — see "Database connection")

# Required — see "Authentication" above
export DASHBOARD_USER=admin
export DASHBOARD_PASSWORD_HASH=$(python3 -c "import hashlib; print(hashlib.sha256(b'change-me').hexdigest())")

python3 dashboard/app.py
# -> http://0.0.0.0:5050 (curl -u admin:change-me http://localhost:5050/)
```

- `/` — Overview stat cards.
- `/kitabs` — list kitabs, create a new kitab.
- `/kitabs/<id>` — list/edit/delete a kitab's texts, add a new text row
  (parent dropdown required for every `text_kind` except `original`), edit
  or delete the kitab itself, run verification for the whole kitab.
- `/authors` — list/create authors.
- `/scholars` — list/create scholars, toggle active/inactive.
- `/queue` — scholar verification queue (Bengali UI, per this project's
  convention for scholar/reviewer-facing screens), run verification
  per-text, and submit per-text approval decisions.

## Deploying to Vercel

`dashboard/vercel.json` builds `app.py` with `@vercel/python` and
`static/**` with `@vercel/static`, and routes `/static/*` straight to the
static build output. **Set the Vercel project's Root Directory to
`dashboard`** — every path in `vercel.json` is relative to that.

Required env vars on the Vercel project: `DATABASE_URL` (pooled, see
above), `DASHBOARD_USER`, `DASHBOARD_PASSWORD_HASH`, and `FLASK_SECRET_KEY`
(a random value — `python3 -c "import secrets; print(secrets.token_hex(32))"`;
without it the app falls back to a hardcoded dev secret, which is fine
locally but must not be used in a public deployment since it's used to sign
the flash-message session cookie).

**Known local/Vercel behavior difference, checked deliberately rather than
assumed:** locally, Flask's dev server routes every request — including
`/static/style.css` — through the app, so it passes through the
`before_request` auth hook like everything else. On Vercel, this
`vercel.json` routes `/static/*` directly to the static build output,
**bypassing `app.py` and its auth check entirely**. Today that's harmless —
`static/style.css` has no sensitive content — but if anything non-public
is ever added under `dashboard/static/`, either move it into an
authenticated route served by `app.py` instead, or reconsider this routing
rule.
