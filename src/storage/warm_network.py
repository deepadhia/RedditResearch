"""Warm network: people you already know, as a channel in the daily queue.

Why: in the 2026-12-03 research (reports/ai_earning_research_2026-12-03.md) every credible developer income story got its first
client through a relationship (a friend's call centre, a past client, a founder met online), while cold pitching was the most
common failure story. So the people you know are worth a slot every day.

Each contact gets an id `warm_<n>` and a stub row in `raw_posts` (subreddit `warm_network`, empty body, `is_ghost = 1`), so
`lead mark`, follow-ups, the funnel and the scoreboard work for contacts exactly as for posts, while every digest, legacy
pipeline and report skips them (they all filter ghost rows or short bodies). Contact details stay in this local database only.
"""
from __future__ import annotations

import csv
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

SUBREDDIT = "warm_network"
PREFIX = "warm_"


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS warm_contacts (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, relation TEXT NOT NULL DEFAULT '', org TEXT NOT NULL DEFAULT '',
        reach TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', added_at INTEGER NOT NULL)""")


def _next_id(conn: sqlite3.Connection) -> str:
    nums = [int(r[0][len(PREFIX):]) for r in conn.execute("SELECT id FROM warm_contacts") if r[0][len(PREFIX):].isdigit()]
    return f"{PREFIX}{max(nums, default=0) + 1}"


def add_contact(conn: sqlite3.Connection, name: str, relation: str = "", org: str = "", reach: str = "", note: str = "",
                now: Optional[int] = None) -> str:
    """Add a person you know. `reach` is how you talk to them (a profile link, 'WhatsApp', an email); `note` is what they do
    or a problem you suspect. Returns the contact id. The same name and organisation are not added twice."""
    name = (name or "").strip()
    if not name:
        raise ValueError("A contact needs a name")
    ensure_table(conn)
    org = (org or "").strip()
    dup = conn.execute("SELECT id FROM warm_contacts WHERE lower(name)=lower(?) AND lower(org)=lower(?)", (name, org)).fetchone()
    if dup:
        return dup[0]
    now = now or int(time.time())
    cid = _next_id(conn)
    conn.execute("INSERT INTO warm_contacts (id, name, relation, org, reach, note, added_at) VALUES (?,?,?,?,?,?,?)",
                 (cid, name, (relation or "").strip(), org, (reach or "").strip(), (note or "").strip(), now))
    title = name + (f" ({org})" if org else "")
    conn.execute("INSERT OR IGNORE INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, source, is_ghost) "
                 "VALUES (?, ?, 'me', ?, '', ?, ?, 'manual', 1)",
                 (cid, SUBREDDIT, title, now, reach if reach.startswith("http") else ""))
    return cid


def import_csv(conn: sqlite3.Connection, path: Path, now: Optional[int] = None) -> int:
    """Add contacts from a CSV with a header row: name, relation, org, reach, note (only name is required). Returns how many were new."""
    ensure_table(conn)
    before = conn.execute("SELECT COUNT(*) FROM warm_contacts").fetchone()[0]
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            if row.get("name"):
                add_contact(conn, row["name"], row.get("relation", ""), row.get("org", ""), row.get("reach", ""), row.get("note", ""), now)
    return conn.execute("SELECT COUNT(*) FROM warm_contacts").fetchone()[0] - before


def contacts(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """All contacts, oldest first, with their outreach status (None until you mark one)."""
    ensure_table(conn)
    rows = conn.execute(
        "SELECT w.*, v.status FROM warm_contacts w LEFT JOIN prospect_reviews v ON v.reddit_post_id = w.id ORDER BY w.added_at, w.id"
    ).fetchall() if _has(conn, "prospect_reviews") else conn.execute("SELECT w.*, NULL AS status FROM warm_contacts w ORDER BY w.added_at, w.id").fetchall()
    return [dict(r) for r in rows]


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def first_name(name: str) -> str:
    return (name or "").strip().split(" ")[0] or "there"


def draft_warm(contact: Dict[str, Any], profile: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """A short discovery message: ask about one painful task, never pitch. Meant to be rewritten in your own voice."""
    at = f" at {contact['org']}" if contact.get("org") else ""
    msg = (f"Hi {first_name(contact['name'])}, hope you're doing well. Quick one: I've been building backend systems and AI automations "
           "(things like turning emails or forms into a system automatically, fixing payment and webhook problems, internal dashboards) "
           "and I'm looking for two or three real problems to work on this month.\n\n"
           f"Is there a task someone{at} does by hand every week that eats hours or keeps going wrong? If something comes to mind I'd be glad "
           "to look at it, no obligation. And if you know someone with a problem like that, an intro would mean a lot.")
    return {"category": "warm", "label": "Warm contact", "public_reply": "", "dm": msg}
