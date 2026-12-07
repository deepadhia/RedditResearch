"""Reviews of the saved validation candidates, separate from discovered opportunities."""
import sqlite3


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS seed_candidate_reviews (
            candidate_id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            amount REAL,
            currency TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # Earlier versions saved lab feedback under a synthetic val_ opportunity ID.
    conn.execute("""
        INSERT OR IGNORE INTO seed_candidate_reviews
            (candidate_id, status, notes, amount, currency, updated_at)
        SELECT substr(opportunity_id, 5), status, coalesce(notes, ''),
               amount, currency, updated_at
        FROM outcomes WHERE opportunity_id LIKE 'val_%'
    """)


def save_review(conn: sqlite3.Connection, candidate_id: str, status: str,
                notes: str, amount, currency: str) -> None:
    ensure_table(conn)
    conn.execute("""
        INSERT INTO seed_candidate_reviews
            (candidate_id, status, notes, amount, currency)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(candidate_id) DO UPDATE SET
            status=excluded.status, notes=excluded.notes, amount=excluded.amount,
            currency=excluded.currency, updated_at=CURRENT_TIMESTAMP
    """, (candidate_id, status, notes, amount, currency))
