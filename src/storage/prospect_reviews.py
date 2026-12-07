"""Human validation and outreach outcomes keyed to the original Reddit post."""
import sqlite3

STATUSES = {"NEW", "VERIFIED", "CONTACTED", "REPLIED", "CALL", "PROPOSAL", "PAID", "REJECTED"}


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS prospect_reviews (
            reddit_post_id TEXT PRIMARY KEY,
            status TEXT NOT NULL DEFAULT 'NEW',
            notes TEXT NOT NULL DEFAULT '',
            paid_amount REAL,
            paid_currency TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(reddit_post_id) REFERENCES raw_posts(reddit_post_id) ON DELETE CASCADE
        )
    """)


def save_review(conn: sqlite3.Connection, post_id: str, status: str,
                notes: str = "", paid_amount=None, paid_currency: str = "USD") -> None:
    if status not in STATUSES:
        raise ValueError("Invalid status")
    if len(notes) > 2000:
        raise ValueError("Notes must be at most 2,000 characters")
    if status == "PAID":
        if paid_amount is None or not (0 < float(paid_amount) < 1_000_000_000):
            raise ValueError("A positive paid amount is required for PAID")
        if paid_currency not in {"USD", "INR", "EUR", "GBP"}:
            raise ValueError("Unsupported currency")
    else:
        paid_amount = None
        paid_currency = None
    ensure_table(conn)
    if conn.execute("SELECT 1 FROM raw_posts WHERE reddit_post_id=?", (post_id,)).fetchone() is None:
        raise ValueError("Post not found")
    conn.execute("""
        INSERT INTO prospect_reviews (reddit_post_id, status, notes, paid_amount, paid_currency)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(reddit_post_id) DO UPDATE SET
            status=excluded.status, notes=excluded.notes,
            paid_amount=excluded.paid_amount, paid_currency=excluded.paid_currency,
            updated_at=CURRENT_TIMESTAMP
    """, (post_id, status, notes, paid_amount, paid_currency))
