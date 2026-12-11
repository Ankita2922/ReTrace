# ReTrace

ReTrace is a learning log for coding mistakes. Save a mistake and its fix, then link a repeat to an earlier entry.

## Features

- Save mistakes and their fixes
- Review possible earlier entries before saving
- Link a repeat to its original entry
- Track occurrence counts
- Show a reminder from the fourth linked occurrence onward
- Expand and collapse saved entries
- Delete entries
- Switch between light and dark mode
- Responsive layout for phone, tablet, and desktop

## Technologies

- HTML
- CSS
- JavaScript (inline scripts in `index.html` for the theme toggle)
- Python with Flask
- MySQL

## Project structure

```text
ReTrace/
├── app.py
├── README.md
├── templates/
│   └── index.html
└── static/
    └── style.css
```

## Setup

1. Install Python, MySQL Server, and MySQL Workbench.
2. Open a terminal in the ReTrace project folder.
3. Install the required Python packages:

   ```bash
   pip install flask mysql-connector-python
   ```

4. Connect to your local MySQL Server in MySQL Workbench and run:

   ```sql
   CREATE DATABASE IF NOT EXISTS retrace_db;

   USE retrace_db;

   CREATE TABLE IF NOT EXISTS mistake_entries (
       id INT AUTO_INCREMENT PRIMARY KEY,
       mistake TEXT NOT NULL,
       fix TEXT NOT NULL,
       previous_entry_id INT NULL,
       created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
       CONSTRAINT fk_previous_entry
           FOREIGN KEY (previous_entry_id)
           REFERENCES mistake_entries(id)
   );
   ```

5. In `app.py`, set the `password` value in `DB_CONFIG` to your MySQL password. Keep your password private.
6. Start the app:

   ```bash
   python app.py
   ```

7. Open this address in your browser:

   ```text
   http://127.0.0.1:5000
   ```

## Repeat matching

ReTrace sorts earlier entries by wording similarity. Review the suggested mistake and its fix, then confirm whether the new entry is a repeat or a new mistake.