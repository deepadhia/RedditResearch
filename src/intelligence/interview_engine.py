"""Interview intelligence extraction engine."""
import json
import re
from typing import Dict, Any, List, Optional
from src.storage.repository import Repository
from src.intelligence.extractors import extract_interview_facts, TIER_UNKNOWN

TECH_SUBREDDITS = {"developersindia", "cscareerquestions", "node", "reactjs", "webdev", "programming", "backend", "experienceddevs", "indiandevelopers"}
# A debrief needs several narrative cues (rounds, "they asked", outcome); one stray cue is usually advice-seeking.
MIN_DEBRIEF_SIGNAL = 3
# Genuine debriefs name the interview in the title; resume reviews, internship prep and offer debates mostly do not.
_TITLE_INTERVIEW = re.compile(
    r"(interview|round|\boa\b|online\s+assessment|assessment|\bloop\b|rejected|rejection|screening|technical\s+discussion|machine\s+coding)", re.I)
CONCEPT_TERMS = [
    "system design", "dsa", "event loop", "rate limiter", "indexing", "concurrency", "microservices",
    "lld", "hld", "machine coding", "oop", "caching", "sharding",
]
_INTERVIEW_WORDS = re.compile(
    r"\b(interview(?:ed|ing)?|coding round|system design|machine coding|take home|technical round|online assessment|\boa\b|interview questions?|interview experience)\b"
)


def classify_round(text: str) -> str:
    if re.search(r"\b(system design|hld|lld|architecture round)\b", text):
        return "system_design"
    if re.search(r"\b(machine coding|live coding|build a project)\b", text):
        return "machine_coding"
    if re.search(r"\b(take[-\s]home|assignment)\b", text):
        return "take_home"
    if re.search(r"\b(behavioral|hr round|managerial round|culture fit)\b", text):
        return "behavioral"
    return "dsa_coding"


def analyze_interview(title: str, body: str, subreddit: str = "") -> Optional[Dict[str, Any]]:
    """Structured facts for a first-hand interview experience, or None if the post is not one.

    A post qualifies only if it talks about interviews AND shows first-hand cues (rounds,
    'they asked', 'I was rejected after'...). Career-advice questions ("not getting interview
    calls"), coaching ads and for-hire posts are rejected.
    """
    title = title or ""
    body = body or ""
    text = f"{title}\n{body}".lower()
    if not _INTERVIEW_WORDS.search(text):
        return None
    if not _TITLE_INTERVIEW.search(title):
        return None
    facts = extract_interview_facts(title, body)
    if facts["promotional"] or facts["request"] or facts["signal"] < MIN_DEBRIEF_SIGNAL:
        return None
    sub = (subreddit or "").lower()
    if sub in ("sweatystartup", "smallbusiness", "entrepreneur"):
        if not re.search(r"\b(software|developer|engineer|coding|node|react|python|system design|dsa|api)\b", text):
            return None

    techs = list(facts["skills"])
    for term in CONCEPT_TERMS:
        # the skill extractor already names some of these with underscores ('system_design'); do not list both
        if re.search(r"\b" + re.escape(term) + r"\b", text) and term not in techs and term.replace(" ", "_") not in techs:
            techs.append(term)
    if not techs and sub not in TECH_SUBREDDITS:
        return None

    company = facts["company"]
    if not company:
        m = re.search(r"\b(?:interview(?:ed|ing)?\s+(?:at|with)|offer\s+from|applied\s+to)\s+([A-Z][a-zA-Z0-9_\-\.]{2,20})\b", f"{title}\n{body}")
        if m:
            company = m.group(1).capitalize()
    yoe = facts["yoe"]
    return {
        "company": company or "unknown",
        "company_tier": facts["company_tier"] if facts["company"] else TIER_UNKNOWN,
        "experience_level": f"{yoe:g} YOE" if yoe is not None else "unknown",
        "round_type": classify_round(text),
        "technologies": techs,
        "compensation_discussed": facts["compensation_discussed"],
        "rejection_reason": facts["rejection_reason"],
    }


class InterviewEngine:
    def __init__(self, repo: Optional[Repository] = None):
        self.repo = repo or Repository()

    def extract_and_store_interviews(self, posts: List[Dict[str, Any]]) -> int:
        count = 0
        with self.repo._conn() as conn:
            # Get existing post IDs to avoid duplicate insertions
            existing_post_ids = {
                row["reddit_post_id"]
                for row in conn.execute("SELECT reddit_post_id FROM interview_intelligence").fetchall()
            }

            for p in posts:
                post_id = p["reddit_post_id"]
                if post_id in existing_post_ids:
                    continue

                title = p.get("title", "")
                body = p.get("body", "")
                author = (p.get("author") or "").strip().lower()
                if author in ["[deleted]", "automoderator", "reddit", ""]:
                    continue
                clean_body = (body or "").strip()
                if not clean_body or clean_body.lower() in ["[removed]", "[deleted]"] or len(clean_body) < 50:
                    continue

                info = analyze_interview(title, body, p.get("subreddit", ""))
                if info is None:
                    continue

                cursor = conn.execute(
                    """
                    INSERT INTO interview_intelligence (
                        reddit_post_id, company_type, experience_level, round_type,
                        topic, question_or_problem, technologies_json,
                        compensation_discussed, rejection_reason, source_date, is_ghost
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (
                        post_id,
                        info["company"],
                        info["experience_level"],
                        info["round_type"],
                        title[:250],
                        body if body else title,
                        json.dumps(info["technologies"]),
                        info["compensation_discussed"],
                        info["rejection_reason"],
                        p["created_utc"],
                    ),
                )
                if cursor.rowcount == 1:
                    existing_post_ids.add(post_id)
                    count += 1
        return count


def refresh_interview_intelligence(conn, quarantine_noise: bool = False) -> Dict[str, int]:
    """Re-derive company, experience, compensation and technologies for existing interview rows.

    Rows that fail the first-hand-experience gate (ads, career-advice questions) are counted as
    `noise`. They are only hidden (is_ghost=1, the project's existing soft-quarantine flag)
    when `quarantine_noise` is True; nothing is deleted either way.
    """
    rows = conn.execute(
        "SELECT i.id, i.round_type, p.title, p.body, p.subreddit FROM interview_intelligence i "
        "JOIN raw_posts p ON p.reddit_post_id = i.reddit_post_id"
    ).fetchall()
    stats = {"rows": 0, "noise": 0, "hidden": 0, "with_company": 0, "with_experience": 0, "with_compensation": 0}
    for r in rows:
        stats["rows"] += 1
        info = analyze_interview(r["title"], r["body"], r["subreddit"])
        if info is None:
            stats["noise"] += 1
            if quarantine_noise:
                conn.execute("UPDATE interview_intelligence SET is_ghost = 1 WHERE id = ?", (r["id"],))
                stats["hidden"] += 1
            continue
        conn.execute(
            """UPDATE interview_intelligence SET company_type=?, experience_level=?, round_type=?,
               technologies_json=?, compensation_discussed=?, rejection_reason=? WHERE id=?""",
            (info["company"], info["experience_level"], info["round_type"], json.dumps(info["technologies"]),
             info["compensation_discussed"], info["rejection_reason"], r["id"]),
        )
        stats["with_company"] += info["company"] != "unknown"
        stats["with_experience"] += info["experience_level"] != "unknown"
        stats["with_compensation"] += info["compensation_discussed"] is not None
    return stats
