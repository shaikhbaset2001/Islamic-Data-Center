-- =============================================================================
-- Islamic Data Center — Sample Seed Data
-- =============================================================================
-- Purpose: small, verifiable dataset for local testing of the schema, the
-- SHA-256 checksum trigger, parent_text_id linking, the verification
-- pipeline, and the ikhtilaf (fiqh_opinions) model.
--
-- COPYRIGHT NOTE (flagged to the project owner before writing this file):
--   - The Arabic original of Surah Al-Fatiha below is scripture text. It is
--     reproduced from well-established, universally agreed wording (the
--     kind of text distributed freely by projects like Tanzil.net, whose
--     license explicitly permits copying). It still MUST be run through
--     verify_pipeline.py against a live authoritative source (e.g. a fetched
--     Tanzil Uthmani export) before its status leaves 'pending' in any real
--     deployment — this file does not assert it as pre-verified.
--   - The English "translation" rows are placeholders on purpose. Real
--     translations are copyrighted by their translator/publisher and must
--     not be hardcoded without a licensed source. Every translation row
--     below is prefixed '[PLACEHOLDER TRANSLATION ...]' — replace with
--     licensed content before any public use.
--   - The sample hadith/evidence row is explicitly marked DEMO/PLACEHOLDER
--     and must not be treated as a verified hadith text — it exists only to
--     exercise the fiqh_opinions -> evidence_text_id link.
-- =============================================================================

BEGIN;

-- -----------------------------------------------------------------------------
-- 1. Taxonomy: the 7 knowledge categories
-- -----------------------------------------------------------------------------

INSERT INTO categories (slug, name_bn, name_en, name_ar, sort_order) VALUES
    ('quran-tafsir',   'আল-কুরআন ও তাফসির',        'Quran & Tafsir',                 'القرآن والتفسير',       1),
    ('hadith-usul',    'হাদিস ও উসূলে হাদিস',       'Hadith & Usul al-Hadith',        'الحديث وأصول الحديث',   2),
    ('fiqh-usul',      'ফিকহ ও উসূলে ফিকহ',        'Fiqh & Usul al-Fiqh',            'الفقه وأصول الفقه',     3),
    ('fatwa-masail',   'ফতোয়া ও মাসাইল',           'Fatwa & Masail',                 'الفتوى والمسائل',       4),
    ('seerah-history',  'ইতিহাস ও জীবনী',           'Seerah & History',               'السيرة والتاريخ',        5),
    ('arabic-grammar', 'আরবি ব্যাকরণ ও সাহিত্য',    'Arabic Grammar & Literature',    'النحو والأدب العربي',    6),
    ('logic-philosophy','যুক্তিবিদ্যা ও দর্শন',      'Logic & Philosophy',             'المنطق والفلسفة',       7);

-- -----------------------------------------------------------------------------
-- 2. Authors (madhhab founders) and madhhabs
-- -----------------------------------------------------------------------------

INSERT INTO authors (name_en, name_ar, birth_year_hijri, death_year_hijri, bio) VALUES
    ('Abu Hanifa an-Nu''man ibn Thabit', 'أبو حنيفة النعمان بن ثابت', 80, 150,  'Founder of the Hanafi madhhab.'),
    ('Malik ibn Anas',                  'مالك بن أنس',                93, 179,  'Founder of the Maliki madhhab.'),
    ('Muhammad ibn Idris ash-Shafi''i', 'محمد بن إدريس الشافعي',      150, 204, 'Founder of the Shafi''i madhhab.'),
    ('Ahmad ibn Hanbal',                'أحمد بن حنبل',                164, 241, 'Founder of the Hanbali madhhab.');

INSERT INTO madhhabs (slug, name_en, name_ar, name_bn, founder_author_id) VALUES
    ('hanafi', 'Hanafi', 'حنفي', 'হানাফি', (SELECT author_id FROM authors WHERE name_en = 'Abu Hanifa an-Nu''man ibn Thabit')),
    ('maliki', 'Maliki', 'مالكي', 'মালিকি', (SELECT author_id FROM authors WHERE name_en = 'Malik ibn Anas')),
    ('shafii', 'Shafi''i', 'شافعي', 'শাফিঈ', (SELECT author_id FROM authors WHERE name_en = 'Muhammad ibn Idris ash-Shafi''i')),
    ('hanbali', 'Hanbali', 'حنبلي', 'হাম্বলি', (SELECT author_id FROM authors WHERE name_en = 'Ahmad ibn Hanbal'));

-- -----------------------------------------------------------------------------
-- 3. A scholar + reviewer account (for the verification/approval demo)
-- -----------------------------------------------------------------------------

INSERT INTO scholars (name_en, credentials, affiliation, contact_email) VALUES
    ('Demo Reviewing Scholar', 'Seed data for local testing only', 'Islamic Data Center (dev)', 'demo-scholar@example.invalid');

INSERT INTO users (email, display_name, role, scholar_id) VALUES
    ('demo-scholar@example.invalid', 'Demo Reviewing Scholar', 'scholar',
     (SELECT scholar_id FROM scholars WHERE name_en = 'Demo Reviewing Scholar'));

-- -----------------------------------------------------------------------------
-- 4. Kitabs
-- -----------------------------------------------------------------------------

INSERT INTO kitabs (category_id, slug, title_en, title_ar, kitab_type, description, total_units) VALUES
    ((SELECT category_id FROM categories WHERE slug = 'quran-tafsir'),
     'quran', 'The Quran', 'القرآن الكريم', 'quran', 'The Holy Quran, organized by surah:ayah.', 6236),
    ((SELECT category_id FROM categories WHERE slug = 'hadith-usul'),
     'demo-hadith-sample', 'Demo Hadith Sample (non-authoritative)', NULL, 'hadith_collection',
     'Placeholder kitab holding a single DEMO evidence text used only to exercise fiqh_opinions.evidence_text_id. Not a real hadith collection.', 1),
    ((SELECT category_id FROM categories WHERE slug = 'fatwa-masail'),
     'masail-demo', 'Demo Masail (sample fiqh questions)', NULL, 'fatwa_masail',
     'Sample masala + per-madhhab rulings demonstrating the ikhtilaf (never-collapsed) model.', 1);

-- -----------------------------------------------------------------------------
-- 5. Surah Al-Fatiha — original Arabic (7 ayahs) + placeholder translations
--
--    content_checksum is left unset here: the BEFORE INSERT trigger
--    (trg_texts_checksum) computes it automatically from `content`.
-- -----------------------------------------------------------------------------

INSERT INTO texts (kitab_id, parent_text_id, text_kind, language_code, position_ref, content, status) VALUES
    ((SELECT kitab_id FROM kitabs WHERE slug = 'quran'), NULL, 'original', 'ar', '1:1', 'بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ', 'pending'),
    ((SELECT kitab_id FROM kitabs WHERE slug = 'quran'), NULL, 'original', 'ar', '1:2', 'الْحَمْدُ لِلَّهِ رَبِّ الْعَالَمِينَ', 'pending'),
    ((SELECT kitab_id FROM kitabs WHERE slug = 'quran'), NULL, 'original', 'ar', '1:3', 'الرَّحْمَٰنِ الرَّحِيمِ', 'pending'),
    ((SELECT kitab_id FROM kitabs WHERE slug = 'quran'), NULL, 'original', 'ar', '1:4', 'مَالِكِ يَوْمِ الدِّينِ', 'pending'),
    ((SELECT kitab_id FROM kitabs WHERE slug = 'quran'), NULL, 'original', 'ar', '1:5', 'إِيَّاكَ نَعْبُدُ وَإِيَّاكَ نَسْتَعِينُ', 'pending'),
    ((SELECT kitab_id FROM kitabs WHERE slug = 'quran'), NULL, 'original', 'ar', '1:6', 'اهْدِنَا الصِّرَاطَ الْمُسْتَقِيمَ', 'pending'),
    ((SELECT kitab_id FROM kitabs WHERE slug = 'quran'), NULL, 'original', 'ar', '1:7', 'صِرَاطَ الَّذِينَ أَنْعَمْتَ عَلَيْهِمْ غَيْرِ الْمَغْضُوبِ عَلَيْهِمْ وَلَا الضَّالِّينَ', 'pending');

-- Placeholder English translations, each linked back to its original via
-- parent_text_id — this is the decoupled link, never a merged row.
INSERT INTO texts (kitab_id, parent_text_id, text_kind, language_code, position_ref, content, status)
SELECT kitab_id, text_id, 'translation', 'en', position_ref,
       '[PLACEHOLDER TRANSLATION — replace with a licensed source before publishing] Ayah ' || position_ref || ' translation pending.',
       'pending'
FROM texts
WHERE kitab_id = (SELECT kitab_id FROM kitabs WHERE slug = 'quran') AND text_kind = 'original';

-- -----------------------------------------------------------------------------
-- 6. Verification source registry (used by verify_pipeline.py)
-- -----------------------------------------------------------------------------

INSERT INTO verification_sources (name, source_type, url, trust_level) VALUES
    ('Tanzil.net (Uthmani)', 'file', 'https://tanzil.net', 5);

-- -----------------------------------------------------------------------------
-- 7. Ikhtilaf demo: one masala, two differing madhhab rulings, each with its
--    own daleel. Neither opinion is marked "correct" — that choice belongs
--    to the application layer, never to this table.
-- -----------------------------------------------------------------------------

INSERT INTO texts (kitab_id, parent_text_id, text_kind, language_code, position_ref, content, status) VALUES
    ((SELECT kitab_id FROM kitabs WHERE slug = 'masail-demo'), NULL, 'original', 'en', 'demo:1',
     'Masala: What is the permitted duration for wiping over leather socks (mash ''ala al-khuffayn) during wudu?', 'pending'),
    ((SELECT kitab_id FROM kitabs WHERE slug = 'masail-demo'), NULL, 'original', 'en', 'demo:1:hanafi-ruling',
     'Hanafi ruling: one day and night (24 hours) for a resident, three days and nights (72 hours) for a traveller.', 'pending'),
    ((SELECT kitab_id FROM kitabs WHERE slug = 'masail-demo'), NULL, 'original', 'en', 'demo:1:shafii-ruling',
     'Shafi''i ruling: one day and night for a resident, three days and nights for a traveller (durations align with the Hanafi position for this masala, though evidentiary reasoning is presented separately per madhhab).', 'pending'),
    ((SELECT kitab_id FROM kitabs WHERE slug = 'demo-hadith-sample'), NULL, 'original', 'en', 'demo:1',
     '[DEMO/PLACEHOLDER — NOT A VERIFIED HADITH TEXT] A narration commonly cited as evidence for wiping over leather socks during wudu. Replace with an authentic, isnad-verified hadith text sourced through the verification pipeline before publishing.', 'pending');

INSERT INTO fiqh_opinions (masala_text_id, madhhab_id, ruling_text_id, evidence_text_id, source_kitab_id) VALUES
    ((SELECT text_id FROM texts WHERE position_ref = 'demo:1' AND kitab_id = (SELECT kitab_id FROM kitabs WHERE slug = 'masail-demo')),
     (SELECT madhhab_id FROM madhhabs WHERE slug = 'hanafi'),
     (SELECT text_id FROM texts WHERE position_ref = 'demo:1:hanafi-ruling'),
     (SELECT text_id FROM texts WHERE position_ref = 'demo:1' AND kitab_id = (SELECT kitab_id FROM kitabs WHERE slug = 'demo-hadith-sample')),
     (SELECT kitab_id FROM kitabs WHERE slug = 'masail-demo')),
    ((SELECT text_id FROM texts WHERE position_ref = 'demo:1' AND kitab_id = (SELECT kitab_id FROM kitabs WHERE slug = 'masail-demo')),
     (SELECT madhhab_id FROM madhhabs WHERE slug = 'shafii'),
     (SELECT text_id FROM texts WHERE position_ref = 'demo:1:shafii-ruling'),
     (SELECT text_id FROM texts WHERE position_ref = 'demo:1' AND kitab_id = (SELECT kitab_id FROM kitabs WHERE slug = 'demo-hadith-sample')),
     (SELECT kitab_id FROM kitabs WHERE slug = 'masail-demo'));

COMMIT;
