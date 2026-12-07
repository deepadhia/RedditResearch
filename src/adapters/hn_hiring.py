"""Hacker News "Ask HN: Who is hiring?" threads: one top-level comment per company, posted monthly by `whoishiring`.

Measured on 2026-12-02: each monthly thread has 100-380 company posts, of which about 7-12 were remote, open worldwide or to
India, and in this profile's stack (e.g. Python worldwide $60-120K, backend contract $3-4K/month, remote India 12-22 LPA).
The companion "Freelancer? Seeking freelancer?" threads had **zero** client posts in six months (every post was a
freelancer selling), so they are deliberately not fetched.

Posts are stored in `raw_posts` (subreddit `hn_whoishiring`, id `hn_<comment id>`, permalink = the full HN URL) so the
existing lead tracking (`lead mark`, funnel, follow-ups) works for them unchanged.
"""
from __future__ import annotations

import html
import json
import logging
import re
import sqlite3
import urllib.request
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

ALGOLIA = "https://hn.algolia.com/api/v1"
SUBREDDIT = "hn_whoishiring"
SOURCE = "hackernews"


def _get(url: str, timeout: int = 60) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "lead-research/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def strip_html(text: str) -> str:
    """HN comment HTML to plain text, keeping paragraph breaks as newlines."""
    t = re.sub(r"<p>|<br\s*/?>", "\n", text or "", flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in t.splitlines() if line.strip())


def latest_hiring_threads(n: int = 2) -> List[Dict[str, Any]]:
    """The newest `n` "Who is hiring?" stories (id, title, created_at_i)."""
    data = _get(f"{ALGOLIA}/search_by_date?tags=story,author_whoishiring&hitsPerPage=20")
    hits = [h for h in data.get("hits", []) if re.search(r"who\s+is\s+hiring", h.get("title", ""), re.I)]
    return [{"id": h["objectID"], "title": h["title"], "created": h.get("created_at_i", 0)} for h in hits[:n]]


def fetch_thread_posts(story_id: str) -> List[Dict[str, Any]]:
    """Top-level comments of one thread as raw_posts rows (replies are discussion, not job posts)."""
    item = _get(f"{ALGOLIA}/items/{story_id}", timeout=120)
    rows = []
    for c in item.get("children", []):
        text = strip_html(c.get("text") or "")
        if len(text) < 60 or not c.get("author"):
            continue
        header = text.splitlines()[0]
        rows.append({
            "reddit_post_id": f"hn_{c['id']}", "subreddit": SUBREDDIT, "author": c["author"],
            "title": header[:300], "body": text, "created_utc": int(c.get("created_at_i") or item.get("created_at_i") or 0),
            "permalink": f"https://news.ycombinator.com/item?id={c['id']}", "num_comments": len(c.get("children") or []),
        })
    return rows


def store_posts(conn: sqlite3.Connection, rows: List[Dict[str, Any]]) -> int:
    """Insert new posts and refresh the text of existing ones (companies edit posts to say "filled"); outreach status is
    keyed by id, so it is kept. Returns the number of new posts."""
    known = {r[0] for r in conn.execute(
        f"SELECT reddit_post_id FROM raw_posts WHERE reddit_post_id IN ({','.join('?' * len(rows))})", [r["reddit_post_id"] for r in rows])} if rows else set()
    conn.executemany(
        "INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, num_comments, source) "
        "VALUES (:reddit_post_id, :subreddit, :author, :title, :body, :created_utc, :permalink, :num_comments, '" + SOURCE + "') "
        "ON CONFLICT(reddit_post_id) DO UPDATE SET title=excluded.title, body=excluded.body, num_comments=excluded.num_comments, "
        "last_seen_at=CURRENT_TIMESTAMP", rows)
    return sum(1 for r in rows if r["reddit_post_id"] not in known)


def refresh(conn: sqlite3.Connection, threads: int = 2) -> Dict[str, int]:
    """Fetch the latest `threads` monthly threads into raw_posts."""
    fetched = inserted = 0
    for t in latest_hiring_threads(threads):
        try:
            rows = fetch_thread_posts(t["id"])
        except Exception as e:  # one failed thread should not lose the other
            logger.warning("Could not fetch HN thread %s: %s", t["id"], e)
            continue
        fetched += len(rows)
        inserted += store_posts(conn, rows)
    conn.commit()
    return {"fetched": fetched, "new": inserted}
