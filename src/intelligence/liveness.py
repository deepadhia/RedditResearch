"""Is a Reddit lead still up? And will a reply from your account survive?

1. Removed posts. Reddit removes spam and rule-breaking posts after we have stored them, and our copy still looks live.
   Reddit's own JSON endpoints return 403 to unauthenticated scripts (checked 2026-12-02), but Arctic Shift re-crawls
   each post about a week after it is made and records the outcome in `_meta` (`removal_type`, `was_deleted_later`,
   `edited_title: "[ Removed by moderator ]"`). Measured on 2026-12-02: 23 of 249 re-crawled recent posts in the lead
   subreddits (about 9%) had been removed, including that day's #2 queue lead. Removed or deleted posts are hidden
   (`raw_posts.is_ghost = 1`, the existing hide flag, so every digest skips them). Posts not yet re-crawled are kept
   but flagged "not re-checked yet".
2. Account restrictions. AutoModerator in some subreddits deletes comments from new or low-karma accounts. Those
   removal notices are in the stored comments, so the subreddits that do it can be flagged before you reply there.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import time
import urllib.request
from typing import Dict, Iterable, List

logger = logging.getLogger(__name__)

ARCTIC_IDS = "https://arctic-shift.photon-reddit.com/api/posts/ids?ids="
BATCH = 250
RECHECK_SECONDS = 20 * 3600


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS post_status (
        reddit_post_id TEXT PRIMARY KEY, status TEXT NOT NULL, checked_at INTEGER NOT NULL)""")


def classify(post: Dict) -> str:
    """removed / deleted / live (re-crawled and still up) / unverified (not re-crawled yet)."""
    meta = post.get("_meta") or {}
    if meta.get("removal_type") or post.get("removed_by_category") or "removed by" in str(meta.get("edited_title", "")).lower() \
            or (post.get("selftext") or "").strip() in ("[removed]",):
        return "removed"
    if meta.get("was_deleted_later") or post.get("author") == "[deleted]" or (post.get("selftext") or "").strip() == "[deleted]":
        return "deleted"
    return "live" if meta.get("retrieved_2nd_on") else "unverified"


def _fetch(ids: List[str]) -> List[Dict]:
    req = urllib.request.Request(ARCTIC_IDS + ",".join(ids), headers={"User-Agent": "lead-research/1.0"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.loads(resp.read().decode("utf-8")).get("data", [])


def check(conn: sqlite3.Connection, ids: Iterable[str], now: int = 0, fetch=_fetch) -> Dict[str, str]:
    """Status for each Reddit post id (HN and warm-contact ids are skipped). Cached for ~a day; removed/deleted posts are hidden in raw_posts.
    A network failure leaves posts as 'unknown' rather than dropping them."""
    ensure_table(conn)
    now = now or int(time.time())
    ids = [i for i in dict.fromkeys(ids) if i and "_" not in i]  # Reddit ids never contain "_"; hn_ / warm_ ids are not Reddit posts
    cached = {r[0]: r[1] for r in conn.execute(
        f"SELECT reddit_post_id, status FROM post_status WHERE checked_at >= ? AND reddit_post_id IN ({','.join('?' * len(ids))})",
        (now - RECHECK_SECONDS, *ids))} if ids else {}
    # a removal is final, so cached removed/deleted never needs a refetch
    todo = [i for i in ids if i not in cached]
    out = dict(cached)
    for start in range(0, len(todo), BATCH):
        chunk = todo[start: start + BATCH]
        try:
            posts = fetch(chunk)
        except Exception as e:
            logger.warning("Liveness check failed (%s); keeping %d posts unchecked", e, len(chunk))
            out.update({i: "unknown" for i in chunk})
            continue
        got = {p.get("id"): classify(p) for p in posts if p.get("id")}
        for i in chunk:
            status = got.get(i, "unknown")
            out[i] = status
            conn.execute("INSERT OR REPLACE INTO post_status (reddit_post_id, status, checked_at) VALUES (?, ?, ?)", (i, status, now))
            if status in ("removed", "deleted"):
                conn.execute("UPDATE raw_posts SET is_ghost = 1 WHERE reddit_post_id = ?", (i,))
    return out


def restricted_subreddits(conn: sqlite3.Connection, min_notices: int = 3) -> Dict[str, int]:
    """Subreddits where AutoModerator removed comments for karma / account-age rules, with the number of such notices seen."""
    rows = conn.execute(
        "SELECT lower(p.subreddit), COUNT(*) FROM raw_comments c JOIN raw_posts p ON p.reddit_post_id = c.reddit_post_id "
        "WHERE lower(c.author) = 'automoderator' AND (c.body LIKE '%karma%' OR c.body LIKE '%account age%' OR c.body LIKE '%account is too new%') "
        "GROUP BY lower(p.subreddit)").fetchall()
    return {sub: n for sub, n in rows if n >= min_notices}
