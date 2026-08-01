# Islamic Data Center

An API-first, machine-readable central database for Islamic knowledge
(Quran, Hadith, Fiqh, Fatwa, Seerah, Arabic grammar, and Logic/Philosophy) —
designed to power an online madrasa, a fatwa department, an Islamic search
engine, and a retrieval-augmented Islamic AI from one well-verified data
layer.

See [`docs/BLUEPRINT.md`](docs/BLUEPRINT.md) for the full design principles,
data model, and roadmap.

## Repo layout

```
Islamic-Data-Center/
├── database/
│   ├── schema.sql              # PostgreSQL DDL — decoupled architecture
│   ├── seed_sample.sql         # sample data for local testing (Surah Al-Fatiha + ikhtilaf demo)
│   └── pipeline/
│       ├── verify_pipeline.py      # SHA-256 + diff-check verification pipeline
│       ├── reference_fixtures.json # local stand-in for a live trusted source
│       └── requirements.txt
├── api/                         # REST API layer (Step 2)
├── dashboard/                   # scholar no-code verification dashboard (Step 3)
├── docs/
│   └── BLUEPRINT.md
└── README.md
```

## Quickstart (local Postgres)

Requires PostgreSQL 16+ with the `pgvector` extension available.

```bash
# 1. Create the database
sudo -u postgres psql -c "CREATE ROLE idc_admin WITH LOGIN SUPERUSER PASSWORD 'idc_dev_local';"
sudo -u postgres psql -c "CREATE DATABASE islamic_data_center OWNER idc_admin;"

# 2. Apply the schema
PGPASSWORD=idc_dev_local psql -h localhost -U idc_admin -d islamic_data_center -f database/schema.sql

# 3. Load sample seed data (Surah Al-Fatiha + an ikhtilaf example)
PGPASSWORD=idc_dev_local psql -h localhost -U idc_admin -d islamic_data_center -f database/seed_sample.sql

# 4. Run the verification pipeline
pip install -r database/pipeline/requirements.txt
python3 database/pipeline/verify_pipeline.py
```

The pipeline will report each pending Quran/Hadith original's verification
result (`match` / `minor_diff` / `major_diff`) and promote exact matches
from `pending` to `verified`. Publishing beyond that requires a row in
`scholar_approvals`:

```sql
INSERT INTO scholar_approvals (text_id, scholar_id, decision, notes)
VALUES (1, 1, 'approved', 'Matches trusted reference; approved for publication.');
```

## Status

- ✅ **Step 1 — Foundation**: schema, seed data, and verification pipeline
  are built and tested against a real local Postgres instance.
- ⏳ **Step 2 — REST API** (FastAPI, API-key auth, OpenAPI docs) — in
  progress.
- ⏳ **Step 3 — Scholar verification dashboard** — planned.
- ⏳ **Step 4 — Islamic search engine (Meilisearch)** — planned.

## A note on content

Real Quran translations, tafsir, and hadith texts are frequently
copyrighted by their translator/publisher. Seed data in this repo uses
clearly-marked placeholder text for anything beyond the Arabic original —
see the licensing note in `docs/BLUEPRINT.md` before adding real content.
