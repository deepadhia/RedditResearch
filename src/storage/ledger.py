"""Time and income ledger: is the time spent on outreach paying off, per channel?

Tables:
  effort_log  — hours worked and money received, entered with `log time` / `log income`
  lead_events — every status change made with `lead mark` (prospect_reviews keeps only the latest status)
  queue_log   — which lead was offered on which day and through which channel (warm / job / partner / service / ai_eval)

Money is shown in INR. Conversion uses fixed approximate rates (FX below), good enough for a scoreboard, not for accounting.
"""
from __future__ import annotations

import sqlite3
import time
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional

FX = {"INR": 1.0, "USD": 87.0, "EUR": 94.0, "GBP": 110.0}  # approximate, 2026-12
CHANNELS = ("warm", "job", "partner", "service", "ai_eval", "other")
REPLIED = ("REPLIED", "CALL", "PROPOSAL", "PAID")


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS effort_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('time', 'income')),
        amount REAL NOT NULL, currency TEXT, channel TEXT NOT NULL DEFAULT 'other', lead_id TEXT, note TEXT NOT NULL DEFAULT '')""")
    conn.execute("""CREATE TABLE IF NOT EXISTS lead_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, lead_id TEXT NOT NULL, status TEXT NOT NULL, ts INTEGER NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS queue_log (
        lead_id TEXT NOT NULL, day TEXT NOT NULL, channel TEXT NOT NULL, PRIMARY KEY (lead_id, day))""")


def to_inr(amount: float, currency: str) -> float:
    cur = (currency or "INR").upper()
    if cur not in FX:
        raise ValueError(f"Currency must be one of {', '.join(FX)}")
    return amount * FX[cur]


def log_time(conn: sqlite3.Connection, hours: float, channel: str = "other", note: str = "", ts: Optional[int] = None) -> None:
    if not 0 < hours <= 16:
        raise ValueError("Hours must be between 0 and 16 per entry")
    ensure_tables(conn)
    conn.execute("INSERT INTO effort_log (ts, kind, amount, channel, note) VALUES (?, 'time', ?, ?, ?)",
                 (ts or int(time.time()), hours, _channel(channel), note))


def log_income(conn: sqlite3.Connection, amount: float, currency: str = "INR", channel: str = "other", lead_id: Optional[str] = None,
               note: str = "", ts: Optional[int] = None) -> None:
    if amount <= 0:
        raise ValueError("Income must be positive")
    to_inr(amount, currency)  # validates the currency
    ensure_tables(conn)
    conn.execute("INSERT INTO effort_log (ts, kind, amount, currency, channel, lead_id, note) VALUES (?, 'income', ?, ?, ?, ?, ?)",
                 (ts or int(time.time()), amount, currency.upper(), _channel(channel), lead_id, note))


def record_event(conn: sqlite3.Connection, lead_id: str, status: str, ts: Optional[int] = None) -> None:
    ensure_tables(conn)
    conn.execute("INSERT INTO lead_events (lead_id, status, ts) VALUES (?, ?, ?)", (lead_id, status.upper(), ts or int(time.time())))


def record_queue(conn: sqlite3.Connection, items: Iterable[Dict[str, Any]], day: str) -> None:
    ensure_tables(conn)
    conn.executemany("INSERT OR IGNORE INTO queue_log (lead_id, day, channel) VALUES (?, ?, ?)",
                     [(i["id"], day, i["channel"]) for i in items])


def times_shown(conn: sqlite3.Connection, before_day: str) -> Dict[str, int]:
    """How many earlier days each lead was offered in the queue (used to retire leads you keep skipping)."""
    ensure_tables(conn)
    return {r[0]: r[1] for r in conn.execute("SELECT lead_id, COUNT(*) FROM queue_log WHERE day < ? GROUP BY lead_id", (before_day,))}


def _channel(ch: str) -> str:
    ch = (ch or "other").lower()
    return ch if ch in CHANNELS else "other"


def channel_of(conn: sqlite3.Connection, lead_id: str) -> str:
    """The channel a lead came through: the queue's record, else inferred from its source."""
    ensure_tables(conn)
    row = conn.execute("SELECT channel FROM queue_log WHERE lead_id=? ORDER BY day DESC LIMIT 1", (lead_id,)).fetchone()
    if row:
        return row[0]
    if lead_id.startswith("hn_"):
        return "job"
    if lead_id.startswith("warm_"):
        return "warm"
    kind = conn.execute("SELECT kind FROM lead_seen WHERE reddit_post_id=?", (lead_id,)).fetchone() if _has(conn, "lead_seen") else None
    return {"hiring": "job", "problem": "service"}.get(kind[0] if kind else "", "other")


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def scoreboard(conn: sqlite3.Connection, now: Optional[int] = None, windows=(7, 30, None)) -> Dict[str, Any]:
    """Hours, outreach, replies and income per window and per channel, plus INR per hour and a stop signal per channel."""
    ensure_tables(conn)
    now = now or int(time.time())
    events = conn.execute("SELECT lead_id, status, ts FROM lead_events").fetchall()
    effort = conn.execute("SELECT ts, kind, amount, currency, channel, lead_id FROM effort_log").fetchall()
    paid_reviews = []
    if _has(conn, "prospect_reviews"):
        paid_reviews = conn.execute(
            "SELECT reddit_post_id, paid_amount, paid_currency, CAST(strftime('%s', updated_at) AS INTEGER) FROM prospect_reviews "
            "WHERE status='PAID' AND paid_amount > 0").fetchall()
    ledger_leads = {e[5] for e in effort if e[1] == "income" and e[5]}
    chan = {}

    def ch(lead_id: str) -> str:
        if lead_id not in chan:
            chan[lead_id] = channel_of(conn, lead_id)
        return chan[lead_id]

    out: Dict[str, Any] = {"windows": {}, "channels": {}}
    for days in windows:
        since = now - days * 86400 if days else 0
        contacted = {e[0] for e in events if e[1] == "CONTACTED" and e[2] >= since}
        replied = {e[0] for e in events if e[1] in REPLIED and e[2] >= since}
        hours = sum(e[2] for e in effort if e[1] == "time" and e[0] >= since)
        income = sum(to_inr(e[2], e[3]) for e in effort if e[1] == "income" and e[0] >= since)
        income += sum(to_inr(r[1], r[2]) for r in paid_reviews if r[0] not in ledger_leads and (r[3] or 0) >= since)
        out["windows"][days or "all"] = {"hours": hours, "contacted": len(contacted), "replied": len(replied), "income_inr": income,
                                         "inr_per_hour": (income / hours) if hours else None}
    per: Dict[str, Dict[str, float]] = defaultdict(lambda: {"contacted": 0, "replied": 0, "paid": 0, "income_inr": 0.0, "hours": 0.0})
    for lead in {e[0] for e in events if e[1] == "CONTACTED"}:
        per[ch(lead)]["contacted"] += 1
    for lead in {e[0] for e in events if e[1] in REPLIED}:
        per[ch(lead)]["replied"] += 1
    for lead in {e[0] for e in events if e[1] == "PAID"}:
        per[ch(lead)]["paid"] += 1
    for e in effort:
        if e[1] == "time":
            per[e[4]]["hours"] += e[2]
        else:
            per[ch(e[5]) if e[5] else e[4]]["income_inr"] += to_inr(e[2], e[3])
    for r in paid_reviews:
        if r[0] not in ledger_leads:
            per[ch(r[0])]["income_inr"] += to_inr(r[1], r[2])
    for name, d in per.items():
        d["signal"] = channel_signal(d)
    out["channels"] = dict(per)
    return out


def channel_signal(d: Dict[str, float]) -> str:
    """Plain verdict for a channel. Thresholds are rules of thumb: ~20 contacts is the least that says anything."""
    if d["income_inr"] > 0:
        return "earning: do more of this"
    if d["contacted"] < 20:
        return f"too early ({int(d['contacted'])} of 20 contacts)"
    if d["replied"] == 0:
        return "20+ contacts, no replies: change the message or drop this channel"
    if d["replied"] / d["contacted"] < 0.05:
        return "reply rate under 5%: rewrite the first message"
    return "getting replies: push replies to calls and proposals"


def scoreboard_lines(sb: Dict[str, Any]) -> List[str]:
    w = sb["windows"]
    fmt = lambda d: (f"{d['hours']:.1f} h, {d['contacted']} contacted, {d['replied']} replied, ₹{d['income_inr']:,.0f}"
                     + (f" (₹{d['inr_per_hour']:,.0f}/h)" if d["inr_per_hour"] is not None else ""))
    lines = ["## Scoreboard", "", f"- **Last 7 days:** {fmt(w[7])}", f"- **Last 30 days:** {fmt(w[30])}", f"- **All time:** {fmt(w['all'])}", ""]
    if sb["channels"]:
        lines += ["| Channel | Hours | Contacted | Replied | Paid | Income | Verdict |", "|---|---|---|---|---|---|---|"]
        for name, d in sorted(sb["channels"].items()):
            lines.append(f"| {name} | {d['hours']:.1f} | {int(d['contacted'])} | {int(d['replied'])} | {int(d['paid'])} | ₹{d['income_inr']:,.0f} | {d['signal']} |")
        lines.append("")
    if not w["all"]["hours"]:
        lines += ["Log your time after each session (`python -m src.cli.main log time 0.5`) so the scoreboard can tell you what an hour earns.", ""]
    return lines
