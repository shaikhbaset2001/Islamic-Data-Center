"""Islamic Data Center — scholar verification & raw data entry dashboard.

Two jobs, per the schema in database/schema.sql:

1. Raw data entry: create kitabs, and add `texts` rows under them. Content
   checksums are never computed here — database/schema.sql already has a
   BEFORE INSERT/UPDATE trigger (trg_texts_checksum) for that.

2. Scholar verification queue: show texts awaiting a decision, with their
   database/pipeline/verify_pipeline.py verification_log history, and let a
   scholar record a scholar_approvals row. texts.status is never set
   directly from this app — trg_scholar_approvals_apply (schema.sql) flips
   it when that row is inserted.

Every route requires HTTP Basic Auth — see auth.py and README.md. It is a
stopgap, not a real per-scholar user system.
"""

import os

import psycopg2

from flask import Flask, flash, redirect, render_template, request, url_for

from auth import check_request_auth
from db import get_db_connection

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-only-not-for-production")

TEXT_KINDS = ["original", "translation", "tafsir", "commentary", "transliteration"]
QUEUE_STATUSES = ["pending", "verified", "needs_review"]
APPROVAL_DECISIONS = ["approved", "rejected", "needs_review"]


@app.before_request
def _enforce_auth():
    return check_request_auth()


# -----------------------------------------------------------------------------
# 1. Raw data entry
# -----------------------------------------------------------------------------

@app.route("/")
def index():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT k.kitab_id, k.slug, k.title_en, k.title_ar, k.title_bn,
                       k.kitab_type, k.total_units,
                       c.name_en AS category_name_en, c.name_bn AS category_name_bn
                FROM kitabs k
                JOIN categories c ON c.category_id = k.category_id
                ORDER BY c.sort_order, k.title_en;
                """
            )
            kitabs = cur.fetchall()

            cur.execute("SELECT category_id, name_en, name_bn FROM categories ORDER BY sort_order;")
            categories = cur.fetchall()
    return render_template("index.html", kitabs=kitabs, categories=categories)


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
        return redirect(url_for("index"))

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
    return redirect(url_for("index"))


@app.route("/kitabs/<int:kitab_id>")
def kitab_detail(kitab_id):
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT k.kitab_id, k.slug, k.title_en, k.title_ar, k.title_bn, k.kitab_type,
                       c.name_en AS category_name_en
                FROM kitabs k JOIN categories c ON c.category_id = k.category_id
                WHERE k.kitab_id = %s;
                """,
                (kitab_id,),
            )
            kitab = cur.fetchone()
            if kitab is None:
                flash(f"No kitab with kitab_id={kitab_id}.", "error")
                return redirect(url_for("index"))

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
        "kitab_detail.html", kitab=kitab, texts=texts, originals=originals, text_kinds=TEXT_KINDS
    )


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


# -----------------------------------------------------------------------------
# 2. Scholar verification queue
# -----------------------------------------------------------------------------

@app.route("/queue")
def queue():
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT t.text_id, t.kitab_id, k.title_en AS kitab_title, t.text_kind,
                       t.language_code, t.position_ref, t.content, t.content_checksum, t.status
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
                           vl.checked_at, vs.name AS source_name
                    FROM verification_log vl
                    JOIN verification_sources vs ON vs.source_id = vl.source_id
                    WHERE vl.text_id = %s
                    ORDER BY vl.checked_at DESC;
                    """,
                    (row["text_id"],),
                )
                item = dict(row)
                item["verification_log"] = cur.fetchall()
                queue_items.append(item)

            cur.execute("SELECT scholar_id, name_en, name_bn FROM scholars WHERE is_active ORDER BY name_en;")
            scholars = cur.fetchall()
    return render_template(
        "queue.html", queue_items=queue_items, scholars=scholars, decisions=APPROVAL_DECISIONS
    )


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
        return redirect(url_for("queue"))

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
    return redirect(url_for("queue"))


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
