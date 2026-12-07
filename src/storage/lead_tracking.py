"""Lead tracking: remember which leads you have seen and acted on, and turn that into a follow-up queue and funnel.

Status and notes live in the existing `prospect_reviews` table (the web dashboard reads it too), so a lead marked
here shows up there. `lead_seen` adds what that table lacks: when a lead first appeared and which tier it had,
which is what makes "new since last run" badges and per-tier conversion possible.
"""
from __future__ import annotations

import sqlite3
import time
from typing import Any, Dict, Iterable, List, Optional, Set

from src.storage.prospect_reviews import STATUSES, ensure_table as ensure_reviews, save_review

ACTIONED = {"CONTACTED", "REPLIED", "CALL", "PROPOSAL", "PAID", "REJECTED"}
CONTACTED_OR_BEYOND = ("CONTACTED", "REPLIED", "CALL", "PROPOSAL", "PAID")
REPLIED_OR_BEYOND = ("REPLIED", "CALL", "PROPOSAL", "PAID")
CALL_OR_BEYOND = ("CALL", "PROPOSAL", "PAID")
PROPOSAL_OR_BEYOND = ("PROPOSAL", "PAID")


def ensure_tables(conn: sqlite3.Connection) -> None:
    ensure_reviews(conn)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS lead_seen (
               reddit_post_id TEXT PRIMARY KEY,
               kind TEXT NOT NULL,
               tier TEXT NOT NULL,
               first_seen INTEGER NOT NULL,
               last_seen INTEGER NOT NULL
           )""")


def is_first_run(conn: sqlite3.Connection) -> bool:
    """True if no lead has ever been recorded. Check this once per run, before the first record_seen call."""
    ensure_tables(conn)
    return conn.execute("SELECT COUNT(*) FROM lead_seen").fetchone()[0] == 0


def record_seen(conn: sqlite3.Connection, leads: Iterable[Dict[str, Any]], kind: str, now: Optional[int] = None,
                first_run: Optional[bool] = None) -> Set[str]:
    """Remember leads and return the ids first seen in this call.

    On the very first run everything is "new", which would make the badge meaningless, so nothing is returned.
    When one run records several lists (hiring, then problem leads), the caller must pass the same `first_run`
    to every call: otherwise the second list would see a non-empty table and flag every lead as new.
    """
    ensure_tables(conn)
    now = now or int(time.time())
    if first_run is None:
        first_run = is_first_run(conn)
    new_ids: Set[str] = set()
    for l in leads:
        row = conn.execute("SELECT 1 FROM lead_seen WHERE reddit_post_id=?", (l["id"],)).fetchone()
        if row is None:
            conn.execute("INSERT INTO lead_seen (reddit_post_id, kind, tier, first_seen, last_seen) VALUES (?,?,?,?,?)",
                         (l["id"], kind, l["tier"], now, now))
            if not first_run:
                new_ids.add(l["id"])
        else:
            conn.execute("UPDATE lead_seen SET last_seen=?, tier=? WHERE reddit_post_id=?", (now, l["tier"], l["id"]))
    return new_ids


def mark(conn: sqlite3.Connection, post_id: str, status: str, notes: str = "", amount: Optional[float] = None, currency: str = "USD") -> None:
    """Set a lead's status (validated by prospect_reviews.save_review: PAID needs a positive amount)."""
    status = status.upper()
    if status not in STATUSES:
        raise ValueError(f"Status must be one of {', '.join(sorted(STATUSES))}")
    ensure_tables(conn)
    save_review(conn, post_id, status, notes, amount, currency)
    from src.storage.ledger import record_event  # history for the scoreboard; prospect_reviews keeps only the latest status
    record_event(conn, post_id, status)


def post_link(permalink: Optional[str]) -> str:
    """Reddit permalinks are paths; Hacker News leads store a full URL; a warm contact's link is however you reach them."""
    if not permalink:
        return ""
    if permalink.startswith("http"):
        return permalink
    return f"https://reddit.com{permalink}" if permalink.startswith("/") else permalink


def status_map(conn: sqlite3.Connection, ids: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, Any]]:
    """{post_id: {status, notes, updated_at (epoch), paid_amount, paid_currency}} for reviewed leads."""
    ensure_tables(conn)
    rows = conn.execute(
        "SELECT reddit_post_id, status, notes, paid_amount, paid_currency, CAST(strftime('%s', updated_at) AS INTEGER) AS ts FROM prospect_reviews").fetchall()
    wanted = set(ids) if ids is not None else None
    return {r["reddit_post_id"]: {"status": r["status"], "notes": r["notes"], "updated_at": r["ts"],
                                  "paid_amount": r["paid_amount"], "paid_currency": r["paid_currency"]}
            for r in rows if wanted is None or r["reddit_post_id"] in wanted}


def followups(conn: sqlite3.Connection, now: Optional[int] = None, contacted_days: int = 3, active_days: int = 5) -> List[Dict[str, Any]]:
    """Leads that need a nudge: contacted with no reply for `contacted_days`, or in an active stage untouched for `active_days`."""
    ensure_tables(conn)
    now = now or int(time.time())
    from src.storage.warm_network import ensure_table as ensure_warm
    ensure_warm(conn)
    # warm contacts (people you know) have no post link: show how you reach them instead
    rows = conn.execute(
        """SELECT v.reddit_post_id AS id, v.status, v.notes, CAST(strftime('%s', v.updated_at) AS INTEGER) AS ts, p.title, p.subreddit,
                  COALESCE(NULLIF(p.permalink, ''), w.reach) AS permalink
           FROM prospect_reviews v JOIN raw_posts p ON p.reddit_post_id = v.reddit_post_id
           LEFT JOIN warm_contacts w ON w.id = v.reddit_post_id
           WHERE v.status IN ('CONTACTED', 'REPLIED', 'CALL', 'PROPOSAL')""").fetchall()
    out = []
    for r in rows:
        age_days = (now - (r["ts"] or now)) / 86400
        limit = contacted_days if r["status"] == "CONTACTED" else active_days
        if age_days >= limit:
            action = {"CONTACTED": "no reply yet: send one short follow-up, then let it go",
                      "REPLIED": "they replied: move it forward (ask for a call or details)",
                      "CALL": "call held: send the proposal or a clear next step",
                      "PROPOSAL": "proposal sent: ask if they have questions"}[r["status"]]
            out.append({"id": r["id"], "status": r["status"], "days": int(age_days), "title": r["title"], "sub": r["subreddit"],
                        "notes": r["notes"], "action": action, "link": post_link(r["permalink"])})
    out.sort(key=lambda x: -x["days"])
    return out


def funnel(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Counts at each stage, conversion between stages, per lead type and tier, and revenue by currency."""
    ensure_tables(conn)
    status_counts = {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) AS n FROM prospect_reviews GROUP BY status")}
    total = lambda names: sum(status_counts.get(s, 0) for s in names)
    stages = {"contacted": total(CONTACTED_OR_BEYOND), "replied": total(REPLIED_OR_BEYOND), "call": total(CALL_OR_BEYOND),
              "proposal": total(PROPOSAL_OR_BEYOND), "paid": status_counts.get("PAID", 0)}
    rate = lambda a, b: (a / b) if b else None
    by_tier: Dict[str, Dict[str, int]] = {}
    for r in conn.execute(
            """SELECT s.kind, s.tier, v.status, COUNT(*) AS n FROM prospect_reviews v JOIN lead_seen s ON s.reddit_post_id = v.reddit_post_id
               WHERE v.status IN ('CONTACTED','REPLIED','CALL','PROPOSAL','PAID') GROUP BY s.kind, s.tier, v.status"""):
        key = f"{r['kind']}:{r['tier']}"
        d = by_tier.setdefault(key, {"contacted": 0, "replied": 0, "paid": 0})
        d["contacted"] += r["n"]
        d["replied"] += r["n"] if r["status"] in REPLIED_OR_BEYOND else 0
        d["paid"] += r["n"] if r["status"] == "PAID" else 0
    revenue = {r["paid_currency"]: r["total"] for r in conn.execute(
        "SELECT paid_currency, SUM(paid_amount) AS total FROM prospect_reviews WHERE status='PAID' AND paid_amount > 0 GROUP BY paid_currency")}
    return {"status_counts": status_counts, "stages": stages,
            "reply_rate": rate(stages["replied"], stages["contacted"]), "call_rate": rate(stages["call"], stages["replied"]),
            "paid_rate": rate(stages["paid"], stages["contacted"]), "by_tier": by_tier, "revenue": revenue}
