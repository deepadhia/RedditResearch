"""Extract source-linked, reviewable problem patterns from Reddit posts.

These are candidate observations. Counts are deduplicated posts and independent
authors, not customer counts or proof of willingness to pay.
"""
import re
import sqlite3
import time
from typing import Any

from src.intelligence.prospecting_engine import (
    NON_BUYER_TITLE_REGEX, RESEARCH_OR_NEWS_REGEX,
    SHOWCASE_BODY_REGEX, SHOWCASE_TITLE_REGEX,
)
from src.pipeline.filter_heuristic import HeuristicFilter


BUYER_SUBS = {
    "smallbusiness", "shopify", "ecommerce", "quickbooks",
    "bookkeeping", "msp", "logistics", "contractor", "hvac", "plumbing",
}
PRACTITIONER_SUBS = {"n8n", "nocode"}
THEMES = {
    "manual_tracking": {
        "title": "Manual tracking and spreadsheet work",
        "topic": r"\b(?:spreadsheet|excel|google sheets|paper forms|paper logs)\b",
        "problem": r"\b(?:manual|slow|error\w*|can't|cannot|replac\w*|still using|messy|duplicate\w*|wast\w*|tired)\b",
        "next_question": "Which recurring task takes time or causes errors, and who owns its budget?",
    },
    "payment_breakage": {
        "title": "Payment and invoicing failures",
        "topic": r"\b(?:payment|billing|invoice|stripe|checkout)\b",
        "problem": r"\b(?:fail\w*|error\w*|duplicate\w*|stuck|reconcil\w*|manual)\b",
        "source_subs": {"smallbusiness", "ecommerce", "quickbooks", "bookkeeping", "msp", "logistics"},
        "context": r"\b(?:software|system|app|account|stripe|quickbooks|invoice|billing|checkout|payment link)\b",
        "next_question": "Is the failure in software, a payment provider, or the buyer's process?",
    },
    "workflow_reliability": {
        "title": "Automation and integration failures",
        "topic": r"\b(?:workflow|webhook|sync|integration|automation)\b",
        "problem": r"\b(?:fail\w*|error\w*|stuck|broken|duplicate\w*|manual|silent|miss\w*)\b",
        "next_question": "What breaks, how often, and what happens when it does?",
    },
    "lead_handling": {
        "title": "Missed or slow lead follow-up",
        "topic": r"\b(?:lead follow.up|lead routing|lead response|lead intake|missed calls?|inbound leads?|booking requests?)\b",
        "problem": r"\b(?:miss\w*|los\w*|slow|manual|hours|stuck|can't|cannot|delay\w*)\b",
        "next_question": "Are leads being lost, and can the owner quantify that loss?",
    },
}

OWNER = re.compile(r"\b(?:i|we|our|my|us)\b", re.I)
SELLER_BODY = re.compile(
    r"\b(?:i|we)\s+(?:built|made|launched|created|developed|am building|are building|offer|provide)\b",
    re.I,
)
RESEARCH_BODY = re.compile(r"\b(?:in most operations i have seen|a question that comes up a lot)\b", re.I)
SPEND = re.compile(r"\b(?:i|we|our business)\s+(?:pay|paid|spend|spent|budget)\b.{0,90}?(?:\$|₹|usd|inr)", re.I)
WORKAROUND = re.compile(r"\b(?:i|we|our)\b.{0,100}?\b(?:manually|spreadsheet|google sheets|excel|copy.paste|whatsapp)\b", re.I)


def _problem_sentence(body: str, theme: dict[str, str]) -> str | None:
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", body[:1600].replace("’", "'")):
        sentence = re.sub(r"\s+", " ", sentence).strip(" -*#>")
        if not 30 <= len(sentence) <= 500:
            continue
        if (OWNER.search(sentence)
                and re.search(theme["topic"], sentence, re.I)
                and re.search(theme["problem"], sentence, re.I)):
            return sentence[:300]
    return None


def extract_problem_insights(conn: sqlite3.Connection, days: int = 90) -> dict[str, Any]:
    days = max(1, min(days, 365))
    cutoff = int(time.time()) - days * 86400
    rows = conn.execute("""
        SELECT reddit_post_id, subreddit, author, title, body, created_utc
        FROM raw_posts
        WHERE created_utc >= ? AND is_ghost = 0
          AND author NOT IN ('[deleted]', 'AutoModerator', 'reddit', '')
          AND body NOT IN ('[removed]', '[deleted]', '')
          AND length(trim(body)) >= 40
        ORDER BY created_utc DESC
    """, (cutoff,)).fetchall()
    comment_counts = {row[0]: row[1] for row in conn.execute(
        "SELECT reddit_post_id, COUNT(*) FROM raw_comments GROUP BY reddit_post_id"
    )}
    noise_filter = HeuristicFilter()
    candidates: dict[str, list[dict[str, Any]]] = {key: [] for key in THEMES}
    seen: set[tuple[str, str]] = set()
    considered = 0

    for raw in rows:
        post = dict(raw)
        subreddit = post["subreddit"].casefold()
        if subreddit not in BUYER_SUBS | PRACTITIONER_SUBS:
            continue
        title = post["title"]
        body = post["body"] or ""
        key = (post["author"].casefold(), re.sub(r"\W+", " ", title.casefold()).strip())
        if key in seen:
            continue
        seen.add(key)
        opening = f"{title}\n{body[:900]}".replace("’", "'")
        if (NON_BUYER_TITLE_REGEX.search(title.replace("’", "'"))
                or SHOWCASE_TITLE_REGEX.search(title)
                or SHOWCASE_BODY_REGEX.search(body[:400])
                or RESEARCH_OR_NEWS_REGEX.search(opening)
                or RESEARCH_BODY.search(body[:500].replace("’", "'"))
                or SELLER_BODY.search(body[:500])
                or noise_filter.is_vendor_noise(title, body)[0]):
            continue
        considered += 1
        for theme_id, theme in THEMES.items():
            if "source_subs" in theme and subreddit not in theme["source_subs"]:
                continue
            if subreddit in PRACTITIONER_SUBS and theme_id != "workflow_reliability":
                continue
            quote = _problem_sentence(body, theme)
            if quote is None:
                continue
            if "context" in theme and not re.search(theme["context"], f"{title}\n{quote}", re.I):
                continue
            candidates[theme_id].append({
                "id": post["reddit_post_id"],
                "title": title,
                "subreddit": post["subreddit"],
                "author": post["author"],
                "created_utc": post["created_utc"],
                "quote": quote,
                "source_type": "PRACTITIONER" if subreddit in PRACTITIONER_SUBS else "BUSINESS_POST",
                "spend_signal": bool(SPEND.search(body[:1600].replace("’", "'"))),
                "workaround_signal": bool(WORKAROUND.search(body[:1600].replace("’", "'"))),
                "comments_ingested": comment_counts.get(post["reddit_post_id"], 0),
                "url": f"https://www.reddit.com/r/{post['subreddit']}/comments/{post['reddit_post_id']}/",
            })

    insights = []
    for theme_id, theme in THEMES.items():
        posts = candidates[theme_id]
        independent_authors = len({p["author"].casefold() for p in posts})
        posts.sort(key=lambda p: (p["source_type"] == "BUSINESS_POST", p["spend_signal"],
                                  p["workaround_signal"], p["created_utc"]), reverse=True)
        insights.append({
            "id": theme_id,
            "title": theme["title"],
            "candidate_posts": len(posts),
            "independent_authors": independent_authors,
            "business_posts": sum(p["source_type"] == "BUSINESS_POST" for p in posts),
            "practitioner_posts": sum(p["source_type"] == "PRACTITIONER" for p in posts),
            "self_reported_spend_posts": sum(p["spend_signal"] for p in posts),
            "workaround_posts": sum(p["workaround_signal"] for p in posts),
            "posts_with_comments_ingested": sum(p["comments_ingested"] > 0 for p in posts),
            "next_question": theme["next_question"],
            "evidence_level": "REPEATED_CANDIDATE" if independent_authors >= 2 else "SINGLE_OR_NO_SIGNAL",
            "sources": posts[:30],
        })
    insights.sort(key=lambda i: (i["business_posts"], i["independent_authors"]), reverse=True)
    return {"window_days": days, "posts_scanned": len(rows), "posts_after_noise_filter": considered,
            "method": "First-person problem sentences; source labels and spend/workaround flags are heuristic and require manual review.",
            "insights": insights}
