"""Islamic Data Center — admin dashboard.

Covers most of the schema in database/schema.sql from the web UI:

- Overview: real-time stat counts.
- Kitabs: create/edit/delete, plus their `texts` rows (create/edit/delete).
- Authors: create (needed as the translator_author_id dropdown source).
- Scholars: create, list with approval counts, activate/deactivate.
- Verification queue: review pending/verified/needs_review texts, see their
  verify_pipeline.py verification_log history, run verification directly
  from the UI (verification_core.py, imported here directly since it lives
  in this same directory — no duplicated diff logic), and
  submit a scholar_approvals decision.

Two invariants preserved everywhere in this file:
  1. `content_checksum` is never set by this app — database/schema.sql's
     trg_texts_checksum (BEFORE INSERT/UPDATE OF content) computes it.
  2. `texts.status` is never set directly by this app — it only ever
     changes as a side effect of trg_scholar_approvals_apply (via a
     scholar_approvals insert) or the verification run promoting an exact
     match from 'pending' to 'verified'.

Every route requires HTTP Basic Auth — see auth.py and README.md. It is a
stopgap, not a real per-scholar user system.
"""

import os

import psycopg2

from flask import Flask, flash, redirect, render_template, request, url_for

from auth import check_request_auth
from db import get_db_connection
import verification_core

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-only-not-for-production")

TEXT_KINDS = ["original", "translation", "tafsir", "commentary", "transliteration"]
QUEUE_STATUSES = ["pending", "verified", "needs_review"]
APPROVAL_DECISIONS = ["approved", "rejected", "needs_review"]
ALL_STATUSES = ["pending", "verified", "published", "needs_review", "rejected"]


@app.before_request
def _enforce_auth():
    return check_request_auth()


# -----------------------------------------------------------------------------
# Overview
# -----------------------------------------------------------------------------

@app.route("/")
def overview():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM kitabs;")
            kitab_count = cur.fetchone()["n"]

            cur.execute("SELECT status, count(*) AS n FROM texts GROUP BY status;")
            status_counts = {row["status"]: row["n"] for row in cur.fetchall()}
            text_count = sum(status_counts.values())

            cur.execute("SELECT count(*) AS n FROM scholars;")
            scholar_count = cur.fetchone()["n"]

            cur.execute("SELECT count(*) AS n FROM scholar_approvals;")
            approval_count = cur.fetchone()["n"]
    return render_template(
        "overview.html",
        kitab_count=kitab_count,
        text_count=text_count,
        status_counts=status_counts,
        all_statuses=ALL_STATUSES,
        scholar_count=scholar_count,
        approval_count=approval_count,
    )


# -----------------------------------------------------------------------------
# Kitabs
# -----------------------------------------------------------------------------

@app.route("/kitabs")
def kitabs():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT k.kitab_id, k.slug, k.title_en, k.title_ar, k.title_bn,
                       k.kitab_type, k.total_units,
                       c.name_en AS category_name_en, c.name_bn AS category_name_bn,
                       (SELECT count(*) FROM texts t WHERE t.kitab_id = k.kitab_id) AS text_count
                FROM kitabs k
                JOIN categories c ON c.category_id = k.category_id
                ORDER BY c.sort_order, k.title_en;
                """
            )
            kitab_rows = cur.fetchall()

            cur.execute("SELECT category_id, name_en, name_bn FROM categories ORDER BY sort_order;")
            categories = cur.fetchall()
    return render_template("kitabs.html", kitabs=kitab_rows, categories=categories)


@app.route("/kitabs", methods=["POST"])
def create_kitab():
    fields = {
        "category_id": request.form.get("category_id"),
        "slug": request.form.get("slug", "").strip(),
        "title_en": request.form.get("title_en", "").strip(),
        "title_ar": request.form.get("title_ar", "").strip() or None,
        "title_bn": request.form.get("title_bn", "").strip() or None,
        "kitab_type": request.form.get("kitab_type", "").strip(),
        "description": request.form.get("description", "").strip() or None,
    }
    if not fields["category_id"] or not fields["slug"] or not fields["title_en"] or not fields["kitab_type"]:
        flash("Category, slug, title_en, and kitab_type are required.", "error")
        return redirect(url_for("kitabs"))

    with get_db_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO kitabs (category_id, slug, title_en, title_ar, title_bn, kitab_type, description)
                    VALUES (%(category_id)s, %(slug)s, %(title_en)s, %(title_ar)s, %(title_bn)s, %(kitab_type)s, %(description)s)
                    RETURNING kitab_id;
                    """,
                    fields,
                )
                kitab_id = cur.fetchone()["kitab_id"]
            conn.commit()
            flash(f"Created kitab '{fields['title_en']}' (kitab_id={kitab_id}).", "success")
        except psycopg2.Error as e:
            conn.rollback()
            flash(f"Could not create kitab: {e.pgerror or e}", "error")
    return redirect(url_for("kitabs"))


@app.route("/kitabs/<int:kitab_id>/edit", methods=["POST"])
def edit_kitab(kitab_id):
    fields = {
        "kitab_id": kitab_id,
        "category_id": request.form.get("category_id"),
        "slug": request.form.get("slug", "").strip(),
        "title_en": request.form.get("title_en", "").strip(),
        "title_ar": request.form.get("title_ar", "").strip() or None,
        "title_bn": request.form.get("title_bn", "").strip() or None,
        "kitab_type": request.form.get("kitab_type", "").strip(),
        "description": request.form.get("description", "").strip() or None,
    }
    if not fields["category_id"] or not fields["slug"] or not fields["title_en"] or not fields["kitab_type"]:
        flash("Category, slug, title_en, and kitab_type are required.", "error")
        return redirect(url_for("kitab_detail", kitab_id=kitab_id))

    with get_db_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE kitabs
                    SET category_id = %(category_id)s, slug = %(slug)s, title_en = %(title_en)s,
                        title_ar = %(title_ar)s, title_bn = %(title_bn)s, kitab_type = %(kitab_type)s,
                        description = %(description)s
                    WHERE kitab_id = %(kitab_id)s;
                    """,
                    fields,
                )
            conn.commit()
            flash(f"Updated kitab_id={kitab_id}.", "success")
        except psycopg2.Error as e:
            conn.rollback()
            flash(f"Could not update kitab: {e.pgerror or e}", "error")
    return redirect(url_for("kitab_detail", kitab_id=kitab_id))


@app.route("/kitabs/<int:kitab_id>/delete", methods=["POST"])
def delete_kitab(kitab_id):
    with get_db_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) AS n FROM texts WHERE kitab_id = %s;", (kitab_id,))
                text_count = cur.fetchone()["n"]
                if text_count > 0:
                    flash(
                        f"Cannot delete kitab_id={kitab_id}: it still has {text_count} text row(s). "
                        f"Delete or move those first.",
                        "error",
                    )
                    return redirect(url_for("kitabs"))

                cur.execute("DELETE FROM kitabs WHERE kitab_id = %s;", (kitab_id,))
            conn.commit()
            flash(f"Deleted kitab_id={kitab_id}.", "success")
        except psycopg2.Error as e:
            conn.rollback()
            flash(f"Could not delete kitab: {e.pgerror or e}", "error")
    return redirect(url_for("kitabs"))


@app.route("/kitabs/<int:kitab_id>")
def kitab_detail(kitab_id):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT k.kitab_id, k.slug, k.title_en, k.title_ar, k.title_bn, k.kitab_type,
                       k.description, k.category_id, c.name_en AS category_name_en
                FROM kitabs k JOIN categories c ON c.category_id = k.category_id
                WHERE k.kitab_id = %s;
                """,
                (kitab_id,),
            )
            kitab = cur.fetchone()
            if kitab is None:
                flash(f"No kitab with kitab_id={kitab_id}.", "error")
                return redirect(url_for("kitabs"))

            cur.execute("SELECT category_id, name_en, name_bn FROM categories ORDER BY sort_order;")
            categories = cur.fetchall()

            cur.execute(
                """
                SELECT text_id, parent_text_id, text_kind, language_code, position_ref,
                       content, content_checksum, status
                FROM texts
                WHERE kitab_id = %s
                ORDER BY position_ref, text_kind;
                """,
                (kitab_id,),
            )
            texts = cur.fetchall()

            cur.execute(
                """
                SELECT text_id, position_ref, content
                FROM texts
                WHERE kitab_id = %s AND text_kind = 'original'
                ORDER BY position_ref;
                """,
                (kitab_id,),
            )
            originals = cur.fetchall()
    return render_template(
        "kitab_detail.html",
        kitab=kitab, categories=categories, texts=texts, originals=originals, text_kinds=TEXT_KINDS,
    )


# -----------------------------------------------------------------------------
# Texts (nested under a kitab for creation, top-level for edit/delete/verify)
# -----------------------------------------------------------------------------

@app.route("/kitabs/<int:kitab_id>/texts", methods=["POST"])
def create_text(kitab_id):
    text_kind = request.form.get("text_kind", "").strip()
    language_code = request.form.get("language_code", "").strip()
    position_ref = request.form.get("position_ref", "").strip()
    content = request.form.get("content", "")
    parent_text_id_raw = request.form.get("parent_text_id", "").strip()

    if text_kind not in TEXT_KINDS:
        flash(f"Invalid text_kind '{text_kind}'.", "error")
        return redirect(url_for("kitab_detail", kitab_id=kitab_id))
    if not language_code or not position_ref or not content:
        flash("language_code, position_ref, and content are required.", "error")
        return redirect(url_for("kitab_detail", kitab_id=kitab_id))

    if text_kind == "original":
        # schema.sql chk_parent_matches_kind requires parent_text_id IS NULL here.
        parent_text_id = None
    else:
        if not parent_text_id_raw:
            flash(f"text_kind '{text_kind}' requires a parent (original) text.", "error")
            return redirect(url_for("kitab_detail", kitab_id=kitab_id))
        parent_text_id = int(parent_text_id_raw)

    with get_db_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO texts (kitab_id, parent_text_id, text_kind, language_code, position_ref, content)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING text_id, content_checksum;
                    """,
                    (kitab_id, parent_text_id, text_kind, language_code, position_ref, content),
                )
                new_row = cur.fetchone()
            conn.commit()
            flash(
                f"Inserted text_id={new_row['text_id']} — checksum set by trigger: {new_row['content_checksum']}",
                "success",
            )
        except psycopg2.Error as e:
            conn.rollback()
            flash(f"Could not insert text: {e.pgerror or e}", "error")
    return redirect(url_for("kitab_detail", kitab_id=kitab_id))


@app.route("/texts/<int:text_id>/edit", methods=["POST"])
def edit_text(text_id):
    kitab_id = int(request.form.get("kitab_id"))
    language_code = request.form.get("language_code", "").strip()
    position_ref = request.form.get("position_ref", "").strip()
    content = request.form.get("content", "")

    if not language_code or not position_ref or not content:
        flash("language_code, position_ref, and content are required.", "error")
        return redirect(url_for("kitab_detail", kitab_id=kitab_id))

    with get_db_connection() as conn:
        try:
            with conn.cursor() as cur:
                # content_checksum is NOT set here — editing `content` re-fires
                # trg_texts_checksum (schema.sql) automatically.
                cur.execute(
                    """
                    UPDATE texts
                    SET language_code = %s, position_ref = %s, content = %s
                    WHERE text_id = %s
                    RETURNING content_checksum;
                    """,
                    (language_code, position_ref, content, text_id),
                )
                new_checksum = cur.fetchone()["content_checksum"]
            conn.commit()
            flash(f"Updated text_id={text_id} — checksum re-computed by trigger: {new_checksum}", "success")
        except psycopg2.Error as e:
            conn.rollback()
            flash(f"Could not update text: {e.pgerror or e}", "error")
    return redirect(url_for("kitab_detail", kitab_id=kitab_id))


@app.route("/texts/<int:text_id>/delete", methods=["POST"])
def delete_text(text_id):
    kitab_id = int(request.form.get("kitab_id"))
    with get_db_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) AS n FROM texts WHERE parent_text_id = %s;", (text_id,))
                child_count = cur.fetchone()["n"]
                if child_count > 0:
                    flash(
                        f"Cannot delete text_id={text_id}: {child_count} row(s) reference it as "
                        f"parent_text_id (translations/tafsir derived from it). Delete those first.",
                        "error",
                    )
                    return redirect(url_for("kitab_detail", kitab_id=kitab_id))

                cur.execute("DELETE FROM texts WHERE text_id = %s;", (text_id,))
            conn.commit()
            flash(f"Deleted text_id={text_id}.", "success")
        except psycopg2.Error as e:
            conn.rollback()
            flash(
                f"Could not delete text: {e.pgerror or e} "
                f"(it may still be referenced from fiqh_opinions).",
                "error",
            )
    return redirect(url_for("kitab_detail", kitab_id=kitab_id))


def _flash_verification_outcomes(outcomes, redirect_endpoint, **redirect_kwargs):
    if not outcomes:
        flash(
            "No applicable pending Quran/Hadith original texts found to verify "
            "(verification only applies to text_kind='original' rows in quran/hadith_collection kitabs).",
            "error",
        )
        return redirect(url_for(redirect_endpoint, **redirect_kwargs))

    matched = sum(1 for o in outcomes if o.result == "match")
    summary = ", ".join(f"text_id={o.text_id} -> {o.result}" for o in outcomes)
    flash(f"Verification run: {matched}/{len(outcomes)} matched and promoted to 'verified'. ({summary})", "success")
    return redirect(url_for(redirect_endpoint, **redirect_kwargs))


@app.route("/texts/<int:text_id>/verify", methods=["POST"])
def verify_text(text_id):
    with get_db_connection() as conn:
        provider = verification_core.LocalFixtureReferenceProvider()
        outcomes = verification_core.run(conn, provider, text_id=text_id, checked_by="dashboard")
    return _flash_verification_outcomes(outcomes, "queue")


@app.route("/kitabs/<int:kitab_id>/verify", methods=["POST"])
def verify_kitab(kitab_id):
    with get_db_connection() as conn:
        provider = verification_core.LocalFixtureReferenceProvider()
        outcomes = verification_core.run(conn, provider, kitab_id=kitab_id, checked_by="dashboard")
    return _flash_verification_outcomes(outcomes, "queue")


# -----------------------------------------------------------------------------
# Authors
# -----------------------------------------------------------------------------

@app.route("/authors")
def authors():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT author_id, name_en, name_ar, name_bn, birth_year_hijri, death_year_hijri, bio
                FROM authors ORDER BY name_en;
                """
            )
            author_rows = cur.fetchall()
    return render_template("authors.html", authors=author_rows)


@app.route("/authors", methods=["POST"])
def create_author():
    fields = {
        "name_en": request.form.get("name_en", "").strip(),
        "name_ar": request.form.get("name_ar", "").strip() or None,
        "name_bn": request.form.get("name_bn", "").strip() or None,
        "birth_year_hijri": request.form.get("birth_year_hijri", "").strip() or None,
        "death_year_hijri": request.form.get("death_year_hijri", "").strip() or None,
        "bio": request.form.get("bio", "").strip() or None,
    }
    if not fields["name_en"]:
        flash("name_en is required.", "error")
        return redirect(url_for("authors"))

    with get_db_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO authors (name_en, name_ar, name_bn, birth_year_hijri, death_year_hijri, bio)
                    VALUES (%(name_en)s, %(name_ar)s, %(name_bn)s, %(birth_year_hijri)s, %(death_year_hijri)s, %(bio)s)
                    RETURNING author_id;
                    """,
                    fields,
                )
                author_id = cur.fetchone()["author_id"]
            conn.commit()
            flash(f"Created author '{fields['name_en']}' (author_id={author_id}).", "success")
        except psycopg2.Error as e:
            conn.rollback()
            flash(f"Could not create author: {e.pgerror or e}", "error")
    return redirect(url_for("authors"))


# -----------------------------------------------------------------------------
# Scholars
# -----------------------------------------------------------------------------

@app.route("/scholars")
def scholars():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.scholar_id, s.name_en, s.name_bn, s.credentials, s.affiliation,
                       s.contact_email, s.is_active,
                       (SELECT count(*) FROM scholar_approvals sa WHERE sa.scholar_id = s.scholar_id) AS approval_count
                FROM scholars s
                ORDER BY s.name_en;
                """
            )
            scholar_rows = cur.fetchall()
    return render_template("scholars.html", scholars=scholar_rows)


@app.route("/scholars", methods=["POST"])
def create_scholar():
    fields = {
        "name_en": request.form.get("name_en", "").strip(),
        "name_bn": request.form.get("name_bn", "").strip() or None,
        "credentials": request.form.get("credentials", "").strip() or None,
        "affiliation": request.form.get("affiliation", "").strip() or None,
        "contact_email": request.form.get("contact_email", "").strip() or None,
    }
    if not fields["name_en"]:
        flash("নাম (name_en) আবশ্যক।", "error")
        return redirect(url_for("scholars"))

    with get_db_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO scholars (name_en, name_bn, credentials, affiliation, contact_email)
                    VALUES (%(name_en)s, %(name_bn)s, %(credentials)s, %(affiliation)s, %(contact_email)s)
                    RETURNING scholar_id;
                    """,
                    fields,
                )
                scholar_id = cur.fetchone()["scholar_id"]
            conn.commit()
            flash(f"নতুন স্কলার যোগ হয়েছে: {fields['name_en']} (scholar_id={scholar_id})", "success")
        except psycopg2.Error as e:
            conn.rollback()
            flash(f"স্কলার যোগ করা যায়নি: {e.pgerror or e}", "error")
    return redirect(url_for("scholars"))


@app.route("/scholars/<int:scholar_id>/toggle", methods=["POST"])
def toggle_scholar(scholar_id):
    with get_db_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE scholars SET is_active = NOT is_active WHERE scholar_id = %s RETURNING is_active;",
                    (scholar_id,),
                )
                row = cur.fetchone()
                if row is None:
                    flash(f"No scholar with scholar_id={scholar_id}.", "error")
                    return redirect(url_for("scholars"))
                new_state = row["is_active"]
            conn.commit()
            flash(f"scholar_id={scholar_id} is now {'active' if new_state else 'inactive'}.", "success")
        except psycopg2.Error as e:
            conn.rollback()
            flash(f"Could not toggle scholar: {e.pgerror or e}", "error")
    return redirect(url_for("scholars"))


# -----------------------------------------------------------------------------
# Scholar verification queue
# -----------------------------------------------------------------------------

@app.route("/queue")
def queue():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT t.text_id, t.kitab_id, k.title_en AS kitab_title, k.kitab_type,
                       t.text_kind, t.language_code, t.position_ref, t.content, t.content_checksum, t.status
                FROM texts t
                JOIN kitabs k ON k.kitab_id = t.kitab_id
                WHERE t.status = ANY(%s::text_status[])
                ORDER BY t.status, k.title_en, t.position_ref;
                """,
                (QUEUE_STATUSES,),
            )
            rows = cur.fetchall()

            queue_items = []
            for row in rows:
                cur.execute(
                    """
                    SELECT vl.verification_id, vl.result, vl.similarity_score, vl.diff_summary,
                           vl.checked_at, vl.checked_by, vs.name AS source_name
                    FROM verification_log vl
                    JOIN verification_sources vs ON vs.source_id = vl.source_id
                    WHERE vl.text_id = %s
                    ORDER BY vl.checked_at DESC;
                    """,
                    (row["text_id"],),
                )
                item = dict(row)
                item["verification_log"] = cur.fetchall()
                item["verifiable"] = row["text_kind"] == "original" and row["kitab_type"] in ("quran", "hadith_collection")
                queue_items.append(item)

            cur.execute("SELECT scholar_id, name_en, name_bn FROM scholars WHERE is_active ORDER BY name_en;")
            scholars_active = cur.fetchall()
    return render_template(
        "queue.html", queue_items=queue_items, scholars=scholars_active, decisions=APPROVAL_DECISIONS
    )


@app.route("/approvals", methods=["POST"])
def create_approval():
    text_id = request.form.get("text_id", "").strip()
    scholar_id = request.form.get("scholar_id", "").strip()
    decision = request.form.get("decision", "").strip()
    notes = request.form.get("notes", "").strip() or None

    if not text_id or not scholar_id or decision not in APPROVAL_DECISIONS:
        flash("text_id, scholar_id, এবং সিদ্ধান্ত (decision) আবশ্যক।", "error")
        return redirect(url_for("queue"))

    with get_db_connection() as conn:
        try:
            with conn.cursor() as cur:
                # texts.status is NOT set here — trg_scholar_approvals_apply (schema.sql)
                # flips it as a side effect of this INSERT.
                cur.execute(
                    """
                    INSERT INTO scholar_approvals (text_id, scholar_id, decision, notes)
                    VALUES (%s, %s, %s, %s)
                    RETURNING approval_id;
                    """,
                    (int(text_id), int(scholar_id), decision, notes),
                )
                approval_id = cur.fetchone()["approval_id"]

                cur.execute("SELECT status FROM texts WHERE text_id = %s;", (int(text_id),))
                new_status = cur.fetchone()["status"]
            conn.commit()
            flash(
                f"অনুমোদন রেকর্ড হয়েছে (approval_id={approval_id})। "
                f"ট্রিগার text_id={text_id}-এর status পরিবর্তন করেছে -> '{new_status}'.",
                "success",
            )
        except psycopg2.Error as e:
            conn.rollback()
            flash(f"অনুমোদন সংরক্ষণ করা যায়নি: {e.pgerror or e}", "error")
    return redirect(url_for("queue"))


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5050)
