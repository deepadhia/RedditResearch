"""SQLite database connection and initialization manager."""
import os
import sqlite3
from pathlib import Path
from typing import Optional, Any

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "reddit_intel.db"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

def _parse_timestamp(val: bytes) -> Any:
    """Robust timestamp converter handling both SQLite default and ISO-8601 strings."""
    if not val:
        return None
    s = val.decode("utf-8")
    try:
        # Handles ISO-8601 (e.g. 2026-11-15T00:00:00Z or with offsets)
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        pass
    try:
        # Handles SQLite default format YYYY-MM-DD HH:MM:SS
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return s

from datetime import datetime
sqlite3.register_converter("timestamp", _parse_timestamp)
sqlite3.register_converter("TIMESTAMP", _parse_timestamp)

def get_db_connection(db_path: Optional[Any] = None) -> sqlite3.Connection:
    target_path = Path(db_path) if db_path else DEFAULT_DB_PATH
    target_path.parent.mkdir(parents=True, exist_ok=True)
    
    conn = sqlite3.connect(
        str(target_path),
        detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES,
        timeout=30.0
    )
    # Enable WAL mode for high concurrency and robust writes
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    # Windows UTF-8 text factory
    conn.text_factory = lambda b: b.decode("utf-8", errors="replace")
    conn.row_factory = sqlite3.Row
    return conn

def migrate_db(conn: sqlite3.Connection) -> None:
    """Safe additive migration for existing databases."""
    cursor = conn.cursor()
    
    # 1. Opportunities new columns
    cursor.execute("PRAGMA table_info(opportunities)")
    existing_cols = {row["name"] for row in cursor.fetchall()}
    
    new_cols = [
        ("weekend_fit", "TEXT DEFAULT 'UNKNOWN'"),
        ("verification_status", "TEXT DEFAULT 'UNKNOWN'"),
        ("verification_signals", "TEXT"),
        ("competition_signal", "TEXT DEFAULT 'UNKNOWN'"),
        ("competition_reasons", "TEXT"),
        ("competition_level", "TEXT DEFAULT 'UNKNOWN'"),
        ("competition_confidence", "TEXT DEFAULT 'LOW'"),
        ("applicant_count", "INTEGER"),
        ("engagement_velocity", "REAL DEFAULT 0.0"),
        ("competition_evidence", "TEXT DEFAULT '[]'"),
        ("priority_tier", "TEXT DEFAULT 'P4'"),
        ("differentiation_angle", "TEXT"),
        ("delivery_fit", "TEXT DEFAULT 'OUTSIDE_SCOPE'"),
        ("opportunity_type", "TEXT DEFAULT 'IGNORE'"),
        ("risk_flags", "TEXT"),
        ("why_matched", "TEXT"),
        ("budget_tier", "TEXT DEFAULT 'UNKNOWN'")
    ]
    for col_name, col_type in new_cols:
        if col_name not in existing_cols:
            cursor.execute(f"ALTER TABLE opportunities ADD COLUMN {col_name} {col_type};")

    # 2. Check and migrate outcomes table constraint if needed
    cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='outcomes'")
    row = cursor.fetchone()
    if row and "DISCOVERED" not in row[0]:
        cursor.execute("ALTER TABLE outcomes RENAME TO outcomes_old")
        cursor.execute("""
            CREATE TABLE outcomes (
                opportunity_id TEXT PRIMARY KEY,
                status TEXT NOT NULL CHECK(status IN (
                    'DISCOVERED', 'VERIFIED', 'CONTACTED', 'REPLIED', 
                    'CALL_SCHEDULED', 'CALL_COMPLETED', 'PROPOSAL_SENT', 
                    'OFFER_RECEIVED', 'PAID', 'COMPLETED', 'REJECTED', 
                    'NO_RESPONSE', 'EXPIRED', 'SCAM', 'WITHDRAWN',
                    'NEW', 'REVIEWED', 'CONVERSATION', 'CALL', 'INTERVIEW', 'NOT_RELEVANT'
                )),
                previous_status TEXT,
                contacted_at TIMESTAMP,
                response_at TIMESTAMP,
                response_type TEXT,
                conversation_at TIMESTAMP,
                call_at TIMESTAMP,
                interview_at TIMESTAMP,
                paid_at TIMESTAMP,
                amount REAL,
                currency TEXT,
                notes TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
            );
        """)
        cursor.execute("""
            INSERT INTO outcomes (opportunity_id, status, contacted_at, response_at, response_type, conversation_at, call_at, interview_at, paid_at, amount, currency, notes, updated_at)
            SELECT opportunity_id, status, contacted_at, response_at, response_type, conversation_at, call_at, interview_at, paid_at, amount, currency, notes, updated_at FROM outcomes_old;
        """)
        cursor.execute("DROP TABLE outcomes_old")
    else:
        cursor.execute("PRAGMA table_info(outcomes)")
        outcome_cols = {r["name"] for r in cursor.fetchall()}
        if "previous_status" not in outcome_cols:
            cursor.execute("ALTER TABLE outcomes ADD COLUMN previous_status TEXT;")

    # 3. Create outcome_history table if not exists
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS outcome_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            opportunity_id TEXT NOT NULL,
            previous_status TEXT,
            new_status TEXT NOT NULL,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
        );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_outcome_history_opp ON outcome_history(opportunity_id);")

    # 4. Create new indexes for opportunities
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_opp_weekend_fit ON opportunities(weekend_fit);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_opp_verification ON opportunities(verification_status);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_opp_competition ON opportunities(competition_signal);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_opp_comp_level ON opportunities(competition_level);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_opp_priority_tier ON opportunities(priority_tier);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_opp_delivery_fit ON opportunities(delivery_fit);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_opp_budget_tier ON opportunities(budget_tier);")
    # 5. Create prospects table if not exists or migrate new columns
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS prospects (
            id TEXT PRIMARY KEY,
            reddit_post_id TEXT UNIQUE NOT NULL,
            subreddit TEXT NOT NULL,
            author TEXT NOT NULL,
            title TEXT NOT NULL,
            pain_summary TEXT NOT NULL,
            business_impact TEXT NOT NULL,
            matched_playbook TEXT NOT NULL,
            playbook_confidence REAL NOT NULL,
            acquisition_hours INTEGER DEFAULT 4,
            sales_hours INTEGER DEFAULT 3,
            implementation_hours INTEGER DEFAULT 15,
            total_initial_hours INTEGER DEFAULT 22,
            initial_build_hours INTEGER NOT NULL,
            ongoing_monthly_hours INTEGER NOT NULL,
            setup_price_min REAL NOT NULL,
            setup_price_max REAL NOT NULL,
            recurring_monthly_price REAL NOT NULL,
            steady_state_hourly_rate REAL DEFAULT 0.0,
            year_1_effective_rate REAL DEFAULT 0.0,
            payback_period_months REAL DEFAULT 0.0,
            effective_hourly_rate REAL NOT NULL,
            maintenance_burden TEXT NOT NULL CHECK(maintenance_burden IN ('LOW', 'MEDIUM', 'HIGH')),
            recommended_diagnostic TEXT NOT NULL,
            prospect_score REAL NOT NULL,
            created_utc INTEGER NOT NULL,
            evaluated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(reddit_post_id) REFERENCES raw_posts(reddit_post_id)
        );
    """)
    cursor.execute("PRAGMA table_info(prospects)")
    prosp_cols = {r["name"] for r in cursor.fetchall()}
    new_prosp_cols = [
        ("acquisition_hours", "INTEGER DEFAULT 4"),
        ("sales_hours", "INTEGER DEFAULT 3"),
        ("implementation_hours", "INTEGER DEFAULT 15"),
        ("total_initial_hours", "INTEGER DEFAULT 22"),
        ("steady_state_hourly_rate", "REAL DEFAULT 0.0"),
        ("year_1_effective_rate", "REAL DEFAULT 0.0"),
        ("payback_period_months", "REAL DEFAULT 0.0")
    ]
    for col_name, col_type in new_prosp_cols:
        if col_name not in prosp_cols:
            cursor.execute(f"ALTER TABLE prospects ADD COLUMN {col_name} {col_type};")

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_prospect_score ON prospects(prospect_score DESC);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_prospect_playbook ON prospects(matched_playbook);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_prospect_burden ON prospects(maintenance_burden);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_prospect_y1_rate ON prospects(year_1_effective_rate DESC);")

    # 6. Job intelligence ghost quarantine column
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='job_intelligence'")
    if cursor.fetchone():
        cursor.execute("PRAGMA table_info(job_intelligence)")
        job_cols = {row["name"] for row in cursor.fetchall()}
        if "is_ghost" not in job_cols:
            cursor.execute("ALTER TABLE job_intelligence ADD COLUMN is_ghost INTEGER DEFAULT 0;")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_job_is_ghost ON job_intelligence(is_ghost);")

    # 7. Raw posts ghost quarantine column
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='raw_posts'")
    if cursor.fetchone():
        cursor.execute("PRAGMA table_info(raw_posts)")
        raw_cols = {row["name"] for row in cursor.fetchall()}
        if "is_ghost" not in raw_cols:
            cursor.execute("ALTER TABLE raw_posts ADD COLUMN is_ghost INTEGER DEFAULT 0;")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_raw_posts_is_ghost ON raw_posts(is_ghost);")

    # 8. Interview intelligence ghost quarantine column
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='interview_intelligence'")
    if cursor.fetchone():
        cursor.execute("PRAGMA table_info(interview_intelligence)")
        int_cols = {row["name"] for row in cursor.fetchall()}
        if "is_ghost" not in int_cols:
            cursor.execute("ALTER TABLE interview_intelligence ADD COLUMN is_ghost INTEGER DEFAULT 0;")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_interview_is_ghost ON interview_intelligence(is_ghost);")

    # 9. External Jobs table (JobSpy)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS external_jobs (
            id TEXT PRIMARY KEY,
            site TEXT NOT NULL,
            title TEXT NOT NULL,
            company TEXT NOT NULL,
            location TEXT,
            job_url TEXT UNIQUE NOT NULL,
            job_url_direct TEXT,
            min_amount REAL,
            max_amount REAL,
            currency TEXT DEFAULT 'USD',
            interval TEXT DEFAULT 'hourly',
            is_remote INTEGER DEFAULT 1,
            description TEXT,
            skills_json TEXT DEFAULT '[]',
            rate_tier TEXT DEFAULT 'UNKNOWN',
            emails_json TEXT DEFAULT '[]',
            posted_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ext_jobs_site ON external_jobs(site);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ext_jobs_rate_tier ON external_jobs(rate_tier);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ext_jobs_created ON external_jobs(created_at DESC);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ext_jobs_title ON external_jobs(title);")

    conn.commit()

def init_db(db_path: Optional[Path] = None) -> None:
    conn = get_db_connection(db_path)
    try:
        # Check if opportunities exists; if so, migrate columns first so indexes succeed
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='opportunities'")
        if cursor.fetchone():
            migrate_db(conn)
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            schema_sql = f.read()
        conn.executescript(schema_sql)
        migrate_db(conn)
        conn.commit()
    finally:
        conn.close()

if __name__ == "__main__":
    init_db()
    print("Database initialized successfully at:", DEFAULT_DB_PATH)
