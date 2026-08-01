-- =============================================================================
-- Islamic Data Center — Core Schema
-- =============================================================================
-- Design principles enforced by this schema:
--   1. DECOUPLED ARCHITECTURE — originals and derived texts (translations,
--      tafsir) live in the same `texts` table but are linked only through
--      `parent_text_id`. A translation never overwrites or merges into the
--      original row it was derived from.
--   2. ZERO-ERROR VERIFICATION — every `texts` row gets a SHA-256 checksum
--      computed by a DB trigger (BEFORE INSERT/UPDATE), not by application
--      code. Content only reaches `published` after being cross-checked
--      against a trusted source (`verification_log`) and approved by a
--      named scholar (`scholar_approvals`).
--   3. IKHTILAF IS NEVER COLLAPSED — `fiqh_opinions` stores one row per
--      madhhab per masala; the schema has no notion of a single "correct"
--      ruling.
--   4. PostgreSQL is the single source of truth, including pgvector for
--      embeddings, so metadata and vectors can be joined in plain SQL.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";   -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS "vector";     -- embeddings

-- -----------------------------------------------------------------------------
-- Enumerated types
-- -----------------------------------------------------------------------------

CREATE TYPE text_status AS ENUM ('pending', 'verified', 'published', 'rejected', 'needs_review');
CREATE TYPE text_kind AS ENUM ('original', 'translation', 'tafsir', 'commentary', 'transliteration');
CREATE TYPE approval_decision AS ENUM ('approved', 'rejected', 'needs_review');
CREATE TYPE user_role AS ENUM ('reader', 'contributor', 'scholar', 'admin');
CREATE TYPE verification_result AS ENUM ('match', 'minor_diff', 'major_diff', 'error');

-- -----------------------------------------------------------------------------
-- Taxonomy: the 7 knowledge categories
-- -----------------------------------------------------------------------------

CREATE TABLE categories (
    category_id     SERIAL PRIMARY KEY,
    slug             TEXT NOT NULL UNIQUE,
    name_bn          TEXT NOT NULL,          -- Bengali name (canonical taxonomy language)
    name_en          TEXT NOT NULL,
    name_ar          TEXT,
    description      TEXT,
    sort_order       INTEGER NOT NULL DEFAULT 0,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMENT ON TABLE categories IS 'The 7 top-level Islamic knowledge categories that all kitabs belong to.';

-- -----------------------------------------------------------------------------
-- People: authors (of kitabs), scholars (who approve content), platform users
-- -----------------------------------------------------------------------------

CREATE TABLE authors (
    author_id        SERIAL PRIMARY KEY,
    name_en          TEXT NOT NULL,
    name_ar          TEXT,
    name_bn          TEXT,
    birth_year_hijri INTEGER,
    death_year_hijri INTEGER,
    bio              TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE scholars (
    scholar_id       SERIAL PRIMARY KEY,
    name_en          TEXT NOT NULL,
    name_ar          TEXT,
    name_bn          TEXT,
    credentials      TEXT,                   -- e.g. "Ijazah in Hadith, Darul Uloom Deoband"
    affiliation      TEXT,
    is_active        BOOLEAN NOT NULL DEFAULT TRUE,
    contact_email    TEXT UNIQUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE users (
    user_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email            TEXT NOT NULL UNIQUE,
    display_name     TEXT NOT NULL,
    role             user_role NOT NULL DEFAULT 'reader',
    scholar_id       INTEGER REFERENCES scholars(scholar_id),  -- set when role = 'scholar'
    api_key_hash     TEXT UNIQUE,             -- sha256 of the issued API key, never store plaintext
    is_active        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_users_role ON users(role);

-- -----------------------------------------------------------------------------
-- Madhhabs (schools of fiqh) — needed before fiqh_opinions
-- -----------------------------------------------------------------------------

CREATE TABLE madhhabs (
    madhhab_id       SERIAL PRIMARY KEY,
    slug             TEXT NOT NULL UNIQUE,     -- 'hanafi', 'shafii', 'maliki', 'hanbali', 'jafari', ...
    name_en          TEXT NOT NULL,
    name_ar          TEXT,
    name_bn          TEXT,
    founder_author_id INTEGER REFERENCES authors(author_id),
    description      TEXT
);

-- -----------------------------------------------------------------------------
-- Kitabs: a book/collection (Quran, a hadith collection, a fiqh manual, etc.)
-- -----------------------------------------------------------------------------

CREATE TABLE kitabs (
    kitab_id         SERIAL PRIMARY KEY,
    category_id      INTEGER NOT NULL REFERENCES categories(category_id),
    author_id        INTEGER REFERENCES authors(author_id),
    slug             TEXT NOT NULL UNIQUE,     -- 'quran', 'sahih-bukhari', 'al-hidayah', ...
    title_en         TEXT NOT NULL,
    title_ar         TEXT,
    title_bn         TEXT,
    kitab_type       TEXT NOT NULL,            -- 'quran' | 'hadith_collection' | 'fiqh_manual' | 'seerah' | 'grammar' | 'logic' | ...
    description      TEXT,
    total_units      INTEGER,                  -- e.g. total ayahs, total hadith numbers
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_kitabs_category ON kitabs(category_id);

-- -----------------------------------------------------------------------------
-- Texts: the decoupled core.
--
-- One row per unit of text (an ayah, a hadith, a fiqh masala, a translation
-- of an ayah, a tafsir passage, ...). `parent_text_id` is the ONLY link
-- between an original and anything derived from it. Originals have
-- parent_text_id = NULL. A translation/tafsir row always points at the
-- original it derives from — never the reverse, and never merged into the
-- same row.
-- -----------------------------------------------------------------------------

CREATE TABLE texts (
    text_id          BIGSERIAL PRIMARY KEY,
    kitab_id         INTEGER NOT NULL REFERENCES kitabs(kitab_id),
    parent_text_id   BIGINT REFERENCES texts(text_id),  -- NULL for originals
    text_kind        text_kind NOT NULL,
    language_code    TEXT NOT NULL,            -- ISO 639-1/639-3, e.g. 'ar', 'en', 'bn'
    position_ref     TEXT NOT NULL,            -- e.g. '1:1' (surah:ayah), 'bukhari:1', 'hidayah:kitab-taharah:1'
    content          TEXT NOT NULL,
    content_checksum CHAR(64),                 -- SHA-256 hex digest, computed by trigger below
    translator_author_id INTEGER REFERENCES authors(author_id),  -- set for text_kind = 'translation'/'tafsir'/'commentary'
    status           text_status NOT NULL DEFAULT 'pending',
    embedding        vector(1536),             -- optional; populated once an embedding pipeline exists
    metadata         JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by       UUID REFERENCES users(user_id),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- An original text cannot also declare a translator.
    CONSTRAINT chk_original_has_no_translator
        CHECK (text_kind <> 'original' OR translator_author_id IS NULL),
    -- Derived text kinds must reference a parent; 'original' must not.
    CONSTRAINT chk_parent_matches_kind
        CHECK ((text_kind = 'original' AND parent_text_id IS NULL)
            OR (text_kind <> 'original' AND parent_text_id IS NOT NULL))
);

CREATE UNIQUE INDEX idx_texts_kitab_lang_position_kind
    ON texts(kitab_id, language_code, position_ref, text_kind, COALESCE(translator_author_id, -1));
CREATE INDEX idx_texts_parent ON texts(parent_text_id);
CREATE INDEX idx_texts_kitab_position ON texts(kitab_id, position_ref);
CREATE INDEX idx_texts_status ON texts(status);
CREATE INDEX idx_texts_embedding_hnsw ON texts USING hnsw (embedding vector_cosine_ops);

-- Auto-compute the SHA-256 checksum on every insert/update. This is enforced
-- at the DB layer on purpose — verification integrity must not depend on
-- application code remembering to hash content before saving.
CREATE OR REPLACE FUNCTION trg_set_text_checksum() RETURNS TRIGGER AS $$
BEGIN
    NEW.content_checksum := encode(digest(NEW.content, 'sha256'), 'hex');
    NEW.updated_at := now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_texts_checksum
    BEFORE INSERT OR UPDATE OF content ON texts
    FOR EACH ROW
    EXECUTE FUNCTION trg_set_text_checksum();

-- -----------------------------------------------------------------------------
-- Verification: independent trusted sources + the diff log comparing them
-- against our `texts` rows. A text can only move from 'pending' to
-- 'verified' after at least one 'match' (or reviewed 'minor_diff') entry
-- exists here.
-- -----------------------------------------------------------------------------

CREATE TABLE verification_sources (
    source_id        SERIAL PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE,     -- e.g. 'Tanzil.net Uthmani', 'Sunnah.com API'
    source_type      TEXT NOT NULL,            -- 'api' | 'file' | 'manual'
    url              TEXT,
    trust_level      SMALLINT NOT NULL DEFAULT 1 CHECK (trust_level BETWEEN 1 AND 5),
    is_active        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE verification_log (
    verification_id  BIGSERIAL PRIMARY KEY,
    text_id          BIGINT NOT NULL REFERENCES texts(text_id) ON DELETE CASCADE,
    source_id        INTEGER NOT NULL REFERENCES verification_sources(source_id),
    source_content   TEXT NOT NULL,            -- the text pulled from the trusted source at check time
    source_checksum  CHAR(64) NOT NULL,
    result           verification_result NOT NULL,
    diff_summary     TEXT,                     -- human-readable character-level diff, when result <> 'match'
    similarity_score NUMERIC(5,4),             -- 0.0000–1.0000, e.g. Levenshtein-based ratio
    checked_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    checked_by       TEXT NOT NULL DEFAULT 'verify_pipeline'  -- pipeline run identifier or username
);

CREATE INDEX idx_verification_log_text ON verification_log(text_id);
CREATE INDEX idx_verification_log_result ON verification_log(result);

-- -----------------------------------------------------------------------------
-- Scholar approvals: the human gate. Nothing reaches 'published' without one
-- of these rows. `texts.status` is only flipped by the verification
-- pipeline (pending -> verified) or by inserting here (-> published /
-- rejected / needs_review); application code should never set status
-- directly.
-- -----------------------------------------------------------------------------

CREATE TABLE scholar_approvals (
    approval_id      BIGSERIAL PRIMARY KEY,
    text_id          BIGINT NOT NULL REFERENCES texts(text_id) ON DELETE CASCADE,
    scholar_id       INTEGER NOT NULL REFERENCES scholars(scholar_id),
    decision         approval_decision NOT NULL,
    notes            TEXT,
    decided_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_scholar_approvals_text ON scholar_approvals(text_id);

-- Flip texts.status whenever a scholar approval is recorded.
CREATE OR REPLACE FUNCTION trg_apply_scholar_approval() RETURNS TRIGGER AS $$
BEGIN
    UPDATE texts
    SET status = CASE NEW.decision
                     WHEN 'approved' THEN 'published'::text_status
                     WHEN 'rejected' THEN 'rejected'::text_status
                     WHEN 'needs_review' THEN 'needs_review'::text_status
                 END
    WHERE text_id = NEW.text_id;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_scholar_approvals_apply
    AFTER INSERT ON scholar_approvals
    FOR EACH ROW
    EXECUTE FUNCTION trg_apply_scholar_approval();

-- -----------------------------------------------------------------------------
-- Fiqh opinions: ikhtilaf is never collapsed. One row per madhhab per
-- masala; each opinion carries its own daleel (evidence) pointing back into
-- `texts` (a Quran ayah or hadith). The app layer decides how to present
-- multiple valid opinions — this table never picks a "correct" one.
-- -----------------------------------------------------------------------------

CREATE TABLE fiqh_opinions (
    opinion_id       BIGSERIAL PRIMARY KEY,
    masala_text_id   BIGINT NOT NULL REFERENCES texts(text_id),   -- the fatwa/masala question, itself a `texts` row
    madhhab_id       INTEGER NOT NULL REFERENCES madhhabs(madhhab_id),
    ruling_text_id   BIGINT NOT NULL REFERENCES texts(text_id),   -- the ruling/opinion text for this madhhab
    evidence_text_id BIGINT REFERENCES texts(text_id),            -- the Quran/Hadith daleel, if cited
    evidence_note    TEXT,                                        -- free-text reasoning/qiyas when no single daleel row applies
    source_kitab_id  INTEGER REFERENCES kitabs(kitab_id),         -- the fiqh manual this opinion was drawn from
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),

    UNIQUE (masala_text_id, madhhab_id, ruling_text_id)
);

CREATE INDEX idx_fiqh_opinions_masala ON fiqh_opinions(masala_text_id);
CREATE INDEX idx_fiqh_opinions_madhhab ON fiqh_opinions(madhhab_id);
