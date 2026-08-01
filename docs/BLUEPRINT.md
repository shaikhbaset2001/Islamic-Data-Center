# Islamic Data Center — Blueprint

An API-first, machine-readable central database for Islamic knowledge
(Quran, Hadith, Fiqh, Fatwa, Seerah, Arabic grammar, and Logic/Philosophy),
built to power an online madrasa, a fatwa department, an Islamic search
engine, and a retrieval-augmented Islamic AI — all from one well-verified
data layer.

## Design principles

These are non-negotiable and every schema/API decision must trace back to
one of them.

### 1. Decoupled architecture

Original source texts and their translations/tafsir are never stored in the
same row or merged together. Every unit of text lives in one `texts` table
with a `parent_text_id` self-reference — translations and tafsir point back
to the original via that ID, never the other way around. Adding a new
language or a new tafsir never requires touching the original text's row.
This mirrors how Quran.com decouples ayah text from translation/tafsir
resources.

### 2. Zero-error verification (Quran and Hadith)

Every `texts` row gets an auto-computed SHA-256 checksum via a **database
trigger** (`trg_texts_checksum`), not application code — integrity does not
depend on someone remembering to call a function. New content is compared
against at least one trusted source via character-level diff
(`verify_pipeline.py` → `verification_log`) before it can move from
`pending` to `verified`. Nothing reaches `published` without a named
scholar's approval logged in `scholar_approvals` — a DB trigger
(`trg_scholar_approvals_apply`) flips `texts.status` when that row is
inserted, so the promotion path is: **pending → verified → published**,
enforced by triggers at every step, never by convention.

### 3. Ikhtilaf (fiqh disagreement) is never collapsed

When multiple madhhabs disagree on a ruling, every opinion is stored as its
own row in `fiqh_opinions`, linked to the same `masala_text_id`, tagged by
`madhhab_id`, each with its own `evidence_text_id` pointing to the
Quran/Hadith daleel. The schema has no notion of a single "correct" ruling
— neutrality belongs to the application layer, which decides how to
display multiple valid opinions side by side.

### 4. Storage layer

PostgreSQL is the single source of truth, including the `pgvector`
extension for embeddings. We deliberately do **not** reach for a separate
vector database (Pinecone, Milvus) at this stage — the corpus size doesn't
justify the operational overhead, and keeping everything in one Postgres
instance means metadata and embeddings can be joined in plain SQL.
Meilisearch is the dedicated full-text search engine (chosen over
Elasticsearch for a small team — far less operational overhead, good
default relevance).

## Knowledge taxonomy (7 categories)

| Slug                | Bengali                     | English                       |
|----------------------|------------------------------|--------------------------------|
| `quran-tafsir`       | আল-কুরআন ও তাফসির            | Quran & Tafsir                 |
| `hadith-usul`        | হাদিস ও উসূলে হাদিস          | Hadith & Usul al-Hadith        |
| `fiqh-usul`          | ফিকহ ও উসূলে ফিকহ            | Fiqh & Usul al-Fiqh            |
| `fatwa-masail`       | ফতোয়া ও মাসাইল               | Fatwa & Masail                 |
| `seerah-history`     | ইতিহাস ও জীবনী               | Seerah & History                |
| `arabic-grammar`     | আরবি ব্যাকরণ ও সাহিত্য       | Arabic Grammar & Literature    |
| `logic-philosophy`   | যুক্তিবিদ্যা ও দর্শন          | Logic & Philosophy             |

Seeded in `database/seed_sample.sql` → `categories`.

## Data model

```
categories ──< kitabs ──< texts ──(parent_text_id, self-ref)──< texts
                             │
                             ├──< verification_log >── verification_sources
                             ├──< scholar_approvals >── scholars ── users
                             └──< fiqh_opinions >── madhhabs
                                       │ (masala_text_id / ruling_text_id / evidence_text_id all -> texts)
```

- **categories** — the 7 taxonomy entries above.
- **authors** — writers of kitabs, madhhab founders, translators.
- **scholars** — people authorized to approve content; `users.scholar_id`
  links a login to a scholar identity.
- **kitabs** — a book/collection: the Quran, a hadith collection, a fiqh
  manual, etc. Belongs to one category.
- **texts** — the decoupled core. One row per unit of text (an ayah, a
  hadith, a fiqh masala, a translation of an ayah, a tafsir passage...).
  `content_checksum` is trigger-computed. `status` moves
  `pending → verified → published` (or `rejected` / `needs_review`).
  `embedding vector(1536)` is ready for a future RAG pipeline.
- **verification_sources** / **verification_log** — trusted references and
  the diff results of comparing our content against them.
- **scholar_approvals** — the human gate; the only way `texts.status`
  becomes `published`.
- **madhhabs** / **fiqh_opinions** — the ikhtilaf model described above.

Full DDL: [`database/schema.sql`](../database/schema.sql).

## Verification pipeline

[`database/pipeline/verify_pipeline.py`](../database/pipeline/verify_pipeline.py)
recomputes SHA-256 independently of the DB trigger (catching drift/tampering),
diffs pending Quran/Hadith originals against a registered
`verification_sources` entry via `difflib`, logs every check to
`verification_log`, and promotes exact matches to `verified`. Reference
text currently comes from a local fixture
(`database/pipeline/reference_fixtures.json`) as a stand-in for a live
external API — this environment's network policy does not allow reaching
Quran/Hadith APIs directly. The `ReferenceProvider` interface is the seam
for swapping in a real HTTP-backed provider later.

## Roadmap

- [x] **Step 1 — Foundation.** Schema, seed data, verification pipeline.
      Applied and tested against a real local Postgres 16 + pgvector
      instance; SHA-256 trigger, parent_text_id linking, ikhtilaf model,
      and the full pending → verified → published lifecycle all verified
      with live queries.
- [ ] **Step 2 — API layer.** REST (chosen over GraphQL: simpler to build,
      cache, rate-limit, and document for a small team; matches
      sunnah.com's pattern). Endpoints: get kitab by ID, get text by
      `position_ref`, list translations/tafsir for an original, submit a
      scholar approval. OpenAPI docs, API-key auth, rate limiting.
- [ ] **Step 3 — Scholar verification dashboard.** No-code UI: list
      `pending` texts, show diffs from `verification_log`,
      approve/reject/needs_review buttons writing to `scholar_approvals`.
- [ ] **Step 4 — First application.** Islamic search engine (Meilisearch),
      chosen first because it's the simplest end-to-end validation of the
      API. Fatwa department and pgvector-based RAG prototype follow.

## Content licensing notes

- The Quran's Arabic original (Uthmani script) is treated as freely
  redistributable scripture text (the same posture as projects like
  Tanzil.net). It still goes through `verify_pipeline.py` against a live
  authoritative source before any real deployment marks it `verified`.
- Translations and tafsir are commonly copyrighted by their
  translator/publisher. `seed_sample.sql` intentionally uses
  `[PLACEHOLDER TRANSLATION ...]` marker text instead of real translated
  wording — a licensed source must be obtained before publishing real
  translation content.
- Any hadith text must go through the same verification pipeline with a
  full isnad before being marked `verified`; the seeded demo hadith row is
  explicitly labeled non-authoritative placeholder content.
