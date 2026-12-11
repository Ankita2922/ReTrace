from difflib import SequenceMatcher
import os
import re

from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for
import mysql.connector

load_dotenv()

MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")

if not MYSQL_PASSWORD:
    raise RuntimeError(
        "MYSQL_PASSWORD .env file mein nahi mila. "
        "Project ke main folder mein .env file check karo."
    )

app = Flask(__name__)

DB_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "localhost"),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
    "user": os.getenv("MYSQL_USER", "root"),
    "password": MYSQL_PASSWORD,
    "database": os.getenv("MYSQL_DATABASE", "retrace_db"),
}

if DB_CONFIG["host"] != "localhost":
    DB_CONFIG.update({
        "ssl_ca": os.path.join(os.path.dirname(__file__), "isrgrootx1.pem"),
        "ssl_verify_cert": True,
        "ssl_verify_identity": True,
    })

def word_similarity(text_a, text_b):
    words_a = set(re.findall(r"\w+", text_a.lower()))
    words_b = set(re.findall(r"\w+", text_b.lower()))

    if not words_a and not words_b:
        return 0

    union = words_a | words_b
    overlap = len(words_a & words_b) / len(union)

    clean_a = " ".join(re.findall(r"\w+", text_a.lower()))
    clean_b = " ".join(re.findall(r"\w+", text_b.lower()))
    sequence_match = SequenceMatcher(None, clean_a, clean_b).ratio()

    return (overlap + sequence_match) / 2


def load_entries():
    connection = mysql.connector.connect(**DB_CONFIG)
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT
            entry.id,
            entry.mistake,
            entry.fix,
            entry.created_at,
            entry.previous_entry_id,
            CASE
                WHEN entry.previous_entry_id IS NULL THEN
                    (
                        SELECT COUNT(*) + 1
                        FROM mistake_entries AS repeat_entry
                        WHERE repeat_entry.previous_entry_id = entry.id
                    )
                ELSE
                    (
                        SELECT COUNT(*) + 1
                        FROM mistake_entries AS repeat_entry
                        WHERE repeat_entry.previous_entry_id = entry.previous_entry_id
                    )
            END AS occurrence_count
        FROM mistake_entries AS entry
        ORDER BY entry.id DESC
    """)
    entries = cursor.fetchall()

    cursor.execute("""
        SELECT
            original.id,
            original.mistake,
            original.fix,
            COUNT(repeat_entry.id) + 1 AS occurrence_count
        FROM mistake_entries AS original
        LEFT JOIN mistake_entries AS repeat_entry
            ON repeat_entry.previous_entry_id = original.id
        WHERE original.previous_entry_id IS NULL
        GROUP BY original.id, original.mistake, original.fix
        ORDER BY original.id DESC
    """)
    original_entries = cursor.fetchall()

    cursor.close()
    connection.close()

    return entries, original_entries


@app.route("/", methods=["GET", "POST"])
def home():
    status = request.args.get("status", "")

    if request.method == "POST":
        action = request.form.get("action", "")
        mistake = request.form.get("mistake", "").strip()
        fix = request.form.get("fix", "").strip()

        if action == "find_matches":
            entries, original_entries = load_entries()

            suggestions = sorted(
                original_entries,
                key=lambda entry: word_similarity(mistake, entry["mistake"]),
                reverse=True
            )

            return render_template(
                "index.html",
                entries=entries,
                suggestions=suggestions,
                pending_mistake=mistake,
                pending_fix=fix,
                show_suggestions=True,
                status=""
            )

        if action == "save":
            selected_entry_id = request.form.get("previous_entry_id")
            previous_entry_id = None
            show_reminder = False

            connection = mysql.connector.connect(**DB_CONFIG)
            cursor = connection.cursor()

            if selected_entry_id:
                previous_entry_id = int(selected_entry_id)

                cursor.execute("""
                    SELECT COUNT(*)
                    FROM mistake_entries
                    WHERE id = %s OR previous_entry_id = %s
                """, (previous_entry_id, previous_entry_id))

                current_occurrences = cursor.fetchone()[0]
                show_reminder = current_occurrences >= 3

            cursor.execute("""
                INSERT INTO mistake_entries (mistake, fix, previous_entry_id)
                VALUES (%s, %s, %s)
            """, (mistake, fix, previous_entry_id))

            connection.commit()
            cursor.close()
            connection.close()

            if show_reminder:
                return redirect(url_for("home", status="repeat_reminder"))

            return redirect(url_for("home"))

    entries, original_entries = load_entries()

    return render_template(
        "index.html",
        entries=entries,
        suggestions=[],
        pending_mistake="",
        pending_fix="",
        show_suggestions=False,
        status=status
    )


@app.route("/delete/<int:entry_id>", methods=["POST"])
def delete_entry(entry_id):
    connection = mysql.connector.connect(**DB_CONFIG)
    cursor = connection.cursor()

    cursor.execute(
        "SELECT COUNT(*) FROM mistake_entries WHERE previous_entry_id = %s",
        (entry_id,)
    )
    linked_repeats = cursor.fetchone()[0]

    if linked_repeats > 0:
        cursor.close()
        connection.close()
        return redirect(url_for("home", status="has_repeats"))

    cursor.execute(
        "DELETE FROM mistake_entries WHERE id = %s",
        (entry_id,)
    )
    connection.commit()

    cursor.close()
    connection.close()

    return redirect(url_for("home", status="deleted"))


if __name__ == "__main__":
    app.run(debug=True)