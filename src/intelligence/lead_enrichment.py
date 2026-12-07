"""Thread enrichment: read a lead's comments to judge whether it is worth replying to.

Three questions the post alone cannot answer:
  * Is the poster a live human? (the OP replied in the thread: the Reddit version of a ghost posting is an author who never comes back)
  * Is it already solved? (the OP says it worked / fixed / solved)
  * How crowded is it? (how many other people already pitched services or applied)
Replying early to an unsolved problem whose author is active and where nobody has pitched yet is the best case.
"""
from __future__ import annotations

import logging
import re
import time
from typing import Any, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

_PITCH = re.compile(
    r"\b(?:dm\s+me|pm\s+me|message\s+me|inbox\s+me|i\s+can\s+(?:help|build|fix|set\s+(?:it\s+)?up|do\s+this)|happy\s+to\s+help\s+(?:you\s+)?(?:build|set|fix)|"
    r"reach\s+out|hire\s+me|my\s+agency|we\s+(?:offer|build|specialize)|check\s+(?:out\s+)?my|i\s+specialize|i\s+(?:do|build)\s+this\s+for|"
    r"link\s+in\s+(?:my\s+)?(?:bio|profile))\b", re.I)
_SOLVED = re.compile(
    r"\b(?:solved|resolved|fixed\s+it|that\s+(?:worked|did\s+it|fixed\s+it)|got\s+it\s+(?:working|sorted)|problem\s+solved|issue\s+(?:is\s+)?(?:fixed|resolved)|"
    r"sorted\s+(?:it\s+)?out|working\s+now|it\s+works\s+now|thanks?[,!.]?\s+(?:that\s+)?(?:worked|fixed))\b", re.I)
_APPLIED = re.compile(r"\b(?:dm'?d|pm'?d|sent\s+(?:you\s+)?(?:a\s+)?(?:dm|message|pm)|i'?m\s+interested|interested[.!]?$|applied|just\s+messaged)\b", re.I)
_DELETED = {"[deleted]", "automoderator", ""}


def thread_metrics(comments: Sequence[Dict[str, Any]], op_author: Optional[str]) -> Dict[str, Any]:
    """Summarise a comment thread: OP activity, whether it is solved, how many others pitched or applied."""
    op = (op_author or "").strip().lower()
    op_comments = [c for c in comments if (c.get("author") or "").strip().lower() == op and op not in _DELETED]
    others = [c for c in comments if (c.get("author") or "").strip().lower() not in _DELETED and (c.get("author") or "").strip().lower() != op]
    pitch_authors = {(c["author"] or "").lower() for c in others if _PITCH.search(c.get("body") or "")}
    applied_authors = {(c["author"] or "").lower() for c in others if _APPLIED.search((c.get("body") or "").strip())}
    answers = sum(1 for c in others if len((c.get("body") or "")) >= 120 and not _PITCH.search(c.get("body") or ""))
    return {"comments": len(comments), "op_replies": len(op_comments), "op_active": bool(op_comments),
            "solved": any(_SOLVED.search(c.get("body") or "") for c in op_comments),
            "pitches": len(pitch_authors), "applicants": len(applied_authors), "answers": answers}


def apply_thread_signals(lead: Dict[str, Any], t: Dict[str, Any]) -> Dict[str, Any]:
    """Fold thread metrics into a lead's score, reasons and flags. A solved thread is marked, not hidden silently."""
    lead["thread"] = t
    flags, reasons = list(lead.get("flags", [])), list(lead.get("reasons", []))
    if t["solved"]:
        flags.append("OP says it is solved")
        lead["solved"] = True
    if t["op_active"]:
        reasons.append(f"poster replied in the thread ({t['op_replies']}x): a live human")
        lead["score"] = round(lead.get("score", 0) + 1.5, 1)
    elif t["comments"] >= 3:
        flags.append("poster has not replied to any comment")
        lead["score"] = round(lead.get("score", 0) - 0.5, 1)
    if t["pitches"] >= 3:
        flags.append(f"crowded: {t['pitches']} people already pitched")
        lead["score"] = round(lead.get("score", 0) - 1.5, 1)
    elif t["pitches"]:
        flags.append(f"{t['pitches']} already pitched")
    elif t["comments"] and not t["solved"]:
        reasons.append("nobody has pitched yet")
        lead["score"] = round(lead.get("score", 0) + 0.5, 1)
    if t["applicants"] >= 5:
        flags.append(f"{t['applicants']} visible applicants")
    lead["flags"], lead["reasons"] = flags, reasons
    return lead


def enrich_leads(conn, repo, adapter, leads: List[Dict[str, Any]], top_n: int = 30, max_pages: int = 2) -> List[Dict[str, Any]]:
    """Fetch and store the comment threads of the first `top_n` leads, then add thread signals to them.

    Failures are per-lead: one unreachable thread leaves that lead un-enriched, never aborts the run.
    Fetched comments go into raw_comments, so a repeat run only re-reads them from the database
    unless the thread is young enough that new replies are likely.
    """
    now = int(time.time())
    for lead in leads[:top_n]:
        try:
            stored = conn.execute("SELECT COUNT(*) FROM raw_comments WHERE reddit_post_id=?", (lead["id"],)).fetchone()[0]
            young = now - (lead.get("created") or 0) < 3 * 86400
            if stored == 0 or young:
                batch = list(adapter.fetch_comments(lead["id"], max_pages=max_pages))
                repo.insert_raw_comments_batch(batch)
            rows = conn.execute("SELECT author, body FROM raw_comments WHERE reddit_post_id=?", (lead["id"],)).fetchall()
            comments = [{"author": r["author"], "body": r["body"]} for r in rows]
            apply_thread_signals(lead, thread_metrics(comments, lead.get("author")))
        except Exception as e:  # network / API trouble must not lose the lead
            logger.warning(f"Thread enrichment failed for {lead.get('id')}: {e}")
    return leads


def thread_cell(lead: Dict[str, Any]) -> str:
    """One short table cell describing the thread, e.g. 'OP replied 2x, 0 pitched, 7 comments'."""
    t = lead.get("thread")
    if not t:
        return "-"
    parts = []
    parts.append(f"OP replied {t['op_replies']}x" if t["op_active"] else ("OP silent" if t["comments"] >= 3 else "no replies yet"))
    parts.append(f"{t['pitches']} pitched")
    if t["applicants"]:
        parts.append(f"{t['applicants']} applied")
    parts.append(f"{t['comments']} comments")
    return ", ".join(parts)


def apply_stored_threads(conn, leads: List[Dict[str, Any]]) -> int:
    """Add thread signals from comments already in the database to leads that have none yet. No network.

    Returns how many leads gained thread data. Leads whose threads were not stored stay without it.
    """
    n = 0
    for lead in leads:
        if lead.get("thread"):
            continue
        rows = conn.execute("SELECT author, body FROM raw_comments WHERE reddit_post_id=?", (lead["id"],)).fetchall()
        if rows:
            apply_thread_signals(lead, thread_metrics([{"author": r["author"], "body": r["body"]} for r in rows], lead.get("author")))
            n += 1
    return n
