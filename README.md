# ReTrace

ReTrace helps coding learners remember mistakes, their fixes, and linked repeats.

## Features

- Individual email and password accounts
- Email-based password reset links that expire after 30 minutes
- Each user can view, add, link, and delete only their own entries
- Similarity suggestions before saving a mistake
- Repeat counts and a reminder on the fourth occurrence
- Expandable entries, dark mode, and responsive layout

## Technologies

- HTML, CSS, and JavaScript
- Python with Flask
- MySQL-compatible TiDB Cloud

## Local setup

1. Install the packages with `pip install -r requirements.txt`.
2. Copy `.env.example` to `.env` and fill it with your database values, a random `SECRET_KEY`, and a different random `INITIAL_ACCOUNT_KEY`. Use `SESSION_COOKIE_SECURE=False` for local HTTP. Never commit `.env`.
3. Create the database and original `mistake_entries` table using the SQL in the TiDB/Workbench setup instructions.
4. Run `user_accounts_migration.sql` once against that database to create `users` and add the `user_id` ownership column.
5. Start the app with `python app.py`, then open `http://127.0.0.1:5000`.

The first account needs the owner setup key and claims entries that existed before accounts were added. Later users can register without that key. New entries are scoped to the logged-in account.

## Hosting

Set the database variables, a strong `SECRET_KEY`, `INITIAL_ACCOUNT_KEY`, `SESSION_COOKIE_SECURE=True`, and Gmail SMTP environment variables in the host's environment-variable settings. Use a Google App Password for `SMTP_PASSWORD`, not your regular Gmail password. Do not upload `.env` or share credentials. The Vercel deployment also serves `public/static/style.css` for the app's stylesheet.

## Repeat matching

ReTrace sorts the current user's earlier entries by wording similarity. The user chooses whether a suggestion is truly the same mistake or should be saved as a new one.
