"""Manual relevance labels for extracted problem evidence."""
import sqlite3


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS insight_source_reviews (
            theme_id TEXT NOT NULL,
            reddit_post_id TEXT NOT NULL,
            verdict TEXT NOT NULL CHECK(verdict IN ('RELEVANT', 'NOT_RELEVANT')),
            notes TEXT NOT NULL DEFAULT '',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(theme_id, reddit_post_id),
            FOREIGN KEY(reddit_post_id) REFERENCES raw_posts(reddit_post_id) ON DELETE CASCADE
        )
    """)


def save_review(conn: sqlite3.Connection, theme_id: str, post_id: str,
                verdict: str, notes: str) -> None:
    if verdict not in {"RELEVANT", "NOT_RELEVANT"}:
        raise ValueError("Invalid relevance verdict")
    if not isinstance(notes, str) or len(notes) > 2000:
        raise ValueError("Notes must be at most 2,000 characters")
    ensure_table(conn)
    if conn.execute("SELECT 1 FROM raw_posts WHERE reddit_post_id=?", (post_id,)).fetchone() is None:
        raise ValueError("Post not found")
    conn.execute("""
        INSERT INTO insight_source_reviews (theme_id, reddit_post_id, verdict, notes)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(theme_id, reddit_post_id) DO UPDATE SET
            verdict=excluded.verdict, notes=excluded.notes, updated_at=CURRENT_TIMESTAMP
    """, (theme_id, post_id, verdict, notes))
