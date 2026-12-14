from datetime import timedelta
from difflib import SequenceMatcher
from email.message import EmailMessage
from functools import wraps
import hmac
import os
import re
import smtplib

from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for
from flask_wtf.csrf import CSRFProtect
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
import mysql.connector
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
SECRET_KEY = os.getenv("SECRET_KEY")

if not MYSQL_PASSWORD:
    raise RuntimeError(
        "MYSQL_PASSWORD was not found. Check the .env file in the project folder."
    )

if not SECRET_KEY:
    raise RuntimeError(
        "SECRET_KEY was not found. Set it in the local .env file or hosting environment variables."
    )

app = Flask(__name__)
app.config.update(
    SECRET_KEY=SECRET_KEY,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "False").lower() == "true",
    PERMANENT_SESSION_LIFETIME=timedelta(days=14),
)
csrf = CSRFProtect(app)

DB_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "localhost"),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
    "user": os.getenv("MYSQL_USER", "root"),
    "password": MYSQL_PASSWORD,
    "database": os.getenv("MYSQL_DATABASE", "retrace_db"),
}

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", SMTP_USERNAME)

if DB_CONFIG["host"] != "localhost":
    DB_CONFIG.update({
        "ssl_ca": os.path.join(os.path.dirname(__file__), "isrgrootx1.pem"),
        "ssl_verify_cert": True,
        "ssl_verify_identity": True,
    })


def db_connect():
    return mysql.connector.connect(**DB_CONFIG)


def owner_setup_required():
    connection = db_connect()
    cursor = connection.cursor()
    cursor.execute("SELECT COUNT(*) FROM users")
    needs_setup_key = cursor.fetchone()[0] == 0
    cursor.close()
    connection.close()
    return needs_setup_key


def password_reset_serializer():
    return URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="retrace-password-reset")


def send_password_reset_email(recipient, reset_url):
    if not SMTP_USERNAME or not SMTP_PASSWORD or not SMTP_FROM:
        return False

    message = EmailMessage()
    message["Subject"] = "Reset your ReTrace password"
    message["From"] = SMTP_FROM
    message["To"] = recipient
    message.set_content(
        "We received a request to reset your ReTrace password.\n\n"
        f"Use this link within 30 minutes: {reset_url}\n\n"
        "If you did not request this, you can ignore this email."
    )

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
        server.starttls()
        server.login(SMTP_USERNAME, SMTP_PASSWORD)
        server.send_message(message)

    return True


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped_view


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


def load_entries(user_id):
    connection = db_connect()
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
                          AND repeat_entry.user_id = entry.user_id
                    )
                ELSE
                    (
                        SELECT COUNT(*) + 1
                        FROM mistake_entries AS repeat_entry
                        WHERE repeat_entry.previous_entry_id = entry.previous_entry_id
                          AND repeat_entry.user_id = entry.user_id
                    )
            END AS occurrence_count
        FROM mistake_entries AS entry
        WHERE entry.user_id = %s
        ORDER BY entry.id DESC
    """, (user_id,))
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
            AND repeat_entry.user_id = original.user_id
        WHERE original.previous_entry_id IS NULL
          AND original.user_id = %s
        GROUP BY original.id, original.mistake, original.fix
        ORDER BY original.id DESC
    """, (user_id,))
    original_entries = cursor.fetchall()

    cursor.close()
    connection.close()

    return entries, original_entries


@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("home"))

    needs_setup_key = owner_setup_required()

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or len(email) > 254 or "@" not in email:
            flash("Enter a valid email address.", "error")
            return render_template("register.html", needs_setup_key=needs_setup_key)

        if len(password) < 10:
            flash("Password must be at least 10 characters long.", "error")
            return render_template("register.html", needs_setup_key=needs_setup_key)

        connection = db_connect()
        cursor = connection.cursor()
        cursor.execute("SELECT COUNT(*) FROM users")
        is_first_account = cursor.fetchone()[0] == 0

        if is_first_account:
            expected_setup_key = os.getenv("INITIAL_ACCOUNT_KEY", "")
            submitted_setup_key = request.form.get("setup_key", "")
            if not expected_setup_key or not hmac.compare_digest(
                submitted_setup_key, expected_setup_key
            ):
                cursor.close()
                connection.close()
                flash("The owner setup key is required to create the first account.", "error")
                return render_template("register.html", needs_setup_key=True)

        cursor.execute("SELECT id FROM users WHERE email = %s", (email,))
        if cursor.fetchone():
            cursor.close()
            connection.close()
            flash("An account with this email already exists. Log in instead.", "error")
            return render_template("register.html", needs_setup_key=needs_setup_key)

        cursor.execute(
            "INSERT INTO users (email, password_hash) VALUES (%s, %s)",
            (email, generate_password_hash(password)),
        )
        user_id = cursor.lastrowid

        # Existing entries were created before accounts existed. Give them to
        # the first account so they remain available to the project owner.
        if is_first_account:
            cursor.execute(
                "UPDATE mistake_entries SET user_id = %s WHERE user_id IS NULL",
                (user_id,),
            )

        connection.commit()
        cursor.close()
        connection.close()

        session.clear()
        session["user_id"] = user_id
        session["email"] = email
        session.permanent = True
        return redirect(url_for("home"))

    return render_template("register.html", needs_setup_key=needs_setup_key)


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("home"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        connection = db_connect()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT id, email, password_hash FROM users WHERE email = %s",
            (email,),
        )
        user = cursor.fetchone()
        cursor.close()
        connection.close()

        if not user or not check_password_hash(user["password_hash"], password):
            flash("The email or password is incorrect.", "error")
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["id"]
        session["email"] = user["email"]
        session.permanent = True
        return redirect(url_for("home"))

    return render_template("login.html")


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()

        if not email or len(email) > 254 or "@" not in email:
            flash("Enter a valid email address.", "error")
            return render_template("forgot_password.html")

        if not SMTP_USERNAME or not SMTP_PASSWORD or not SMTP_FROM:
            flash("Password recovery is not configured yet. Please try again later.", "error")
            return render_template("forgot_password.html")

        connection = db_connect()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT id, email, password_hash FROM users WHERE email = %s",
            (email,),
        )
        user = cursor.fetchone()
        cursor.close()
        connection.close()

        if user:
            token = password_reset_serializer().dumps({
                "user_id": user["id"],
                "password_hash": user["password_hash"],
            })
            reset_url = url_for("reset_password", token=token, _external=True)
            try:
                send_password_reset_email(user["email"], reset_url)
            except Exception:
                app.logger.exception("Password reset email delivery failed")

        flash(
            "If an account with that email exists, a password reset link has been sent.",
            "success",
        )
        return render_template("forgot_password.html")

    return render_template("forgot_password.html")


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        token_data = password_reset_serializer().loads(token, max_age=1800)
    except (BadSignature, SignatureExpired):
        return render_template("reset_password.html", valid_token=False)

    connection = db_connect()
    cursor = connection.cursor(dictionary=True)
    cursor.execute(
        "SELECT id, password_hash FROM users WHERE id = %s",
        (token_data.get("user_id"),),
    )
    user = cursor.fetchone()

    if not user or user["password_hash"] != token_data.get("password_hash"):
        cursor.close()
        connection.close()
        return render_template("reset_password.html", valid_token=False)

    if request.method == "POST":
        password = request.form.get("password", "")
        confirmation = request.form.get("confirmation", "")

        if len(password) < 10:
            flash("Password must be at least 10 characters long.", "error")
            cursor.close()
            connection.close()
            return render_template("reset_password.html", valid_token=True)

        if password != confirmation:
            flash("The passwords do not match.", "error")
            cursor.close()
            connection.close()
            return render_template("reset_password.html", valid_token=True)

        cursor.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (generate_password_hash(password), user["id"]),
        )
        connection.commit()
        cursor.close()
        connection.close()
        flash("Your password has been reset. Log in with your new password.", "success")
        return redirect(url_for("login"))

    cursor.close()
    connection.close()
    return render_template("reset_password.html", valid_token=True)


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/", methods=["GET", "POST"])
@login_required
def home():
    status = request.args.get("status", "")
    user_id = session["user_id"]

    if request.method == "POST":
        action = request.form.get("action", "")
        mistake = request.form.get("mistake", "").strip()
        fix = request.form.get("fix", "").strip()

        if not mistake or not fix:
            flash("Enter both the mistake and its fix.", "error")
            return redirect(url_for("home"))

        if action == "find_matches":
            entries, original_entries = load_entries(user_id)
            suggestions = sorted(
                original_entries,
                key=lambda entry: word_similarity(mistake, entry["mistake"]),
                reverse=True,
            )

            return render_template(
                "index.html",
                entries=entries,
                suggestions=suggestions,
                pending_mistake=mistake,
                pending_fix=fix,
                show_suggestions=True,
                status="",
                user_email=session.get("email", ""),
            )

        if action == "save":
            selected_entry_id = request.form.get("previous_entry_id")
            previous_entry_id = None
            show_reminder = False

            connection = db_connect()
            cursor = connection.cursor()

            if selected_entry_id:
                previous_entry_id = int(selected_entry_id)
                cursor.execute(
                    "SELECT id FROM mistake_entries WHERE id = %s AND user_id = %s",
                    (previous_entry_id, user_id),
                )
                if not cursor.fetchone():
                    cursor.close()
                    connection.close()
                    flash("That entry was not found in your account. Please try again.", "error")
                    return redirect(url_for("home"))

                cursor.execute("""
                    SELECT COUNT(*)
                    FROM mistake_entries
                    WHERE user_id = %s
                      AND (id = %s OR previous_entry_id = %s)
                """, (user_id, previous_entry_id, previous_entry_id))
                current_occurrences = cursor.fetchone()[0]
                show_reminder = current_occurrences >= 3

            cursor.execute("""
                INSERT INTO mistake_entries (mistake, fix, previous_entry_id, user_id)
                VALUES (%s, %s, %s, %s)
            """, (mistake, fix, previous_entry_id, user_id))

            connection.commit()
            cursor.close()
            connection.close()

            if show_reminder:
                return redirect(url_for("home", status="repeat_reminder"))

            return redirect(url_for("home"))

    entries, _ = load_entries(user_id)

    return render_template(
        "index.html",
        entries=entries,
        suggestions=[],
        pending_mistake="",
        pending_fix="",
        show_suggestions=False,
        status=status,
        user_email=session.get("email", ""),
    )


@app.post("/delete/<int:entry_id>")
@login_required
def delete_entry(entry_id):
    user_id = session["user_id"]
    connection = db_connect()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT COUNT(*)
        FROM mistake_entries
        WHERE previous_entry_id = %s AND user_id = %s
    """, (entry_id, user_id))
    linked_repeats = cursor.fetchone()[0]

    if linked_repeats > 0:
        cursor.close()
        connection.close()
        return redirect(url_for("home", status="has_repeats"))

    cursor.execute(
        "DELETE FROM mistake_entries WHERE id = %s AND user_id = %s",
        (entry_id, user_id),
    )
    was_deleted = cursor.rowcount > 0
    connection.commit()

    cursor.close()
    connection.close()

    return redirect(url_for("home", status="deleted" if was_deleted else "not_found"))


if __name__ == "__main__":
    app.run(debug=True)
