-- Run this once in TiDB Cloud SQL Editor before deploying the account-enabled app.
USE retrace_db;

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    email VARCHAR(254) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Run only once: add an owner column to existing ReTrace entries.
ALTER TABLE mistake_entries
    ADD COLUMN user_id INT NULL;
