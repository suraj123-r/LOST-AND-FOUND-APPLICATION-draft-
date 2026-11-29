-- Lost and Found Application: database schema (SQLite).
-- Timestamps are stored as UTC text "YYYY-MM-DD HH:MM:SS".

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    phone         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id),
    report_type     TEXT NOT NULL CHECK (report_type IN ('lost', 'found')),
    category        TEXT NOT NULL,
    title           TEXT NOT NULL,
    description     TEXT NOT NULL,
    location        TEXT NOT NULL,
    item_date       TEXT NOT NULL,
    image_filename  TEXT,
    hidden_details  TEXT,                       -- private verification details, never public
    status          TEXT NOT NULL DEFAULT 'Submitted'
                    CHECK (status IN ('Submitted','Under Review','Potential Match Found',
                                      'Verification Pending','Approved','Rejected',
                                      'Item Returned','Closed')),
    is_hidden       INTEGER NOT NULL DEFAULT 0, -- admin moderation (inappropriate / duplicate)
    hidden_reason   TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_user   ON items(user_id);
CREATE INDEX IF NOT EXISTS idx_items_filter ON items(report_type, category, status);

CREATE TABLE IF NOT EXISTS claims (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id          INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    claimant_id      INTEGER NOT NULL REFERENCES users(id),
    claim_type       TEXT NOT NULL CHECK (claim_type IN ('ownership', 'found_report')),
    details          TEXT NOT NULL,             -- identifying info from the claimant (private)
    status           TEXT NOT NULL DEFAULT 'Pending Finder Review'
                     CHECK (status IN ('Pending Finder Review','Under Admin Review',
                                       'Approved','Rejected','Returned','Withdrawn')),
    finder_response  TEXT CHECK (finder_response IN ('confirmed', 'disputed')),
    finder_note      TEXT,
    rejection_reason TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_claims_item ON claims(item_id);
-- one live claim per person per item
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_claim ON claims(item_id, claimant_id)
    WHERE status IN ('Pending Finder Review', 'Under Admin Review', 'Approved');

CREATE TABLE IF NOT EXISTS verification_records (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id      INTEGER NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
    verifier_id   INTEGER NOT NULL REFERENCES users(id),
    verifier_role TEXT NOT NULL CHECK (verifier_role IN ('finder', 'admin')),
    decision      TEXT NOT NULL CHECK (decision IN ('confirmed','disputed','approved','rejected','returned')),
    note          TEXT,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS status_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id     INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    old_status  TEXT,
    new_status  TEXT NOT NULL,
    changed_by  INTEGER REFERENCES users(id),
    note        TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message      TEXT NOT NULL,
    link         TEXT,
    is_read      INTEGER NOT NULL DEFAULT 0,
    email_status TEXT NOT NULL DEFAULT 'not_configured'
                 CHECK (email_status IN ('not_configured', 'sent', 'failed')),
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, is_read);

CREATE TABLE IF NOT EXISTS feedback (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id    INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    rating     INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment    TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (item_id, user_id)
);

CREATE TABLE IF NOT EXISTS admin_activity (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id    INTEGER NOT NULL REFERENCES users(id),
    action      TEXT NOT NULL,
    target_type TEXT,
    target_id   INTEGER,
    details     TEXT,
    created_at  TEXT NOT NULL
);

-- Support table for the forgot-password workflow (only a hash of the token is stored)
CREATE TABLE IF NOT EXISTS password_resets (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    used       INTEGER NOT NULL DEFAULT 0
);
