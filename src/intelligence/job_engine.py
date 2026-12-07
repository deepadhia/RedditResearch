"""Job intelligence extraction engine."""
import json
import re
from typing import Dict, Any, List, Optional
from src.storage.repository import Repository
from src.pipeline.filter_heuristic import HeuristicFilter
from src.intelligence.extractors import extract_job_facts

class JobEngine:
    def __init__(self, repo: Optional[Repository] = None, heuristic: Optional[HeuristicFilter] = None):
        self.repo = repo or Repository()
        self.heuristic = heuristic or HeuristicFilter()

    def extract_and_store_jobs(self, posts: List[Dict[str, Any]]) -> int:
        count = 0
        with self.repo._conn() as conn:
            for p in posts:
                title = p.get("title", "")
                body = p.get("body", "")
                author = (p.get("author") or "").strip().lower()
                title_lower = title.strip().lower()
                text = f"{title}\n{body}".lower()

                # Filter out ghost authors and wiped/stub bodies
                if author in ["[deleted]", "automoderator", "reddit", ""]:
                    continue
                clean_body = (body or "").strip()
                if not clean_body or clean_body.lower() in ["[removed]", "[deleted]"] or len(clean_body) < 50:
                    continue

                # Exclude freelancer self-promotion, job seekers, and vendor noise
                is_vendor, _ = self.heuristic.is_vendor_noise(title, clean_body)
                if is_vendor:
                    continue
                if re.search(r"(\[|\(|\b)\s*(for\s*[-_]?\s*hire|freelancer\s*for\s*hire|developer\s*for\s*hire|available\s*for\s*hire)\b", title_lower):
                    continue
                if re.search(r"\b(need\s+(?:a\s+)?job|looking\s+for\s+(?:a\s+)?(?:job|internship)|offering\s+.*salary\s+for\s+referral)\b", title_lower):
                    continue

                # Exclude bot/scam patterns and agency blasts
                if re.search(r"\b(?:rent|monetiz\w+|use)\s+(?:your\s+)?(?:upwork|linkedin|freelancer)\s+(?:profile|account)\b|\bprofile\s+monetization\b|\bmanage\s+ip\s+diversity\b|\bextra\s+laptop/device\b", text):
                    continue
                if re.search(r"\b(?:contact|dm|message)\s+(?:me\s+)?(?:on\s+)?(?:whatsapp|telegram)\b|(?:t\.me|wa\.me)/", text):
                    continue
                if re.search(r"\bhave\s+an\s+app\s+idea\?\s*let\'?s\s+turn\s+it\s+into\s+reality\b|\btourism\s+&\s+travel\s+applications\b|\bwe\s+are\s+a\s+(?:leading\s+)?software\s+development\s+agency\b", text):
                    continue

                # Must be an explicit hiring post by a client or recruiter
                is_hiring = bool(re.search(r"\[hiring\]|\b(?:we\s+are|company\s+is|team\s+is)\s+hiring\b|\bhiring\s+(?:a|an|for)\b", title_lower)) or (
                    "hiring" in title_lower and not re.search(r"\bfor\s*hire\b", title_lower)
                )
                if not is_hiring:
                    continue

                facts = extract_job_facts(title, body)

                cursor = conn.execute(
                    """
                    INSERT INTO job_intelligence (
                        reddit_post_id, role_title, company_type, employment_type,
                        experience_required, location, remote_status, compensation, currency,
                        skills_json, frameworks_json, cloud_json, database_json,
                        ai_requirements, automation_requirements,
                        project_description, created_utc, is_ghost
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                    ON CONFLICT(reddit_post_id) DO NOTHING
                    """,
                    (p["reddit_post_id"], title[:250]) + job_row_values(facts) + (
                        body[:3000] if body else title,
                        p["created_utc"],
                    ),
                )
                if cursor.rowcount == 1:
                    count += 1
        return count


def job_row_values(facts: Dict[str, Any]) -> tuple:
    """Column values (company_type .. automation_requirements) for a job_intelligence row."""
    return (
        facts["company_type"], facts["employment_type"], facts["experience_required"],
        facts["location"], facts["remote_status"], facts["compensation"], facts["currency"],
        json.dumps(facts["skills"]), json.dumps(facts["frameworks"]), json.dumps(facts["cloud"]),
        json.dumps(facts["databases"]),
        ", ".join(facts["ai"]) or None, ", ".join(facts["automation"]) or None,
    )


def refresh_job_intelligence(conn) -> Dict[str, int]:
    """Re-derive structured fields for every existing job_intelligence row from its raw post.

    Rows are updated in place; none are added or removed, so downstream joins and
    review history stay valid. Returns counts of rows seen and rows that gained data.
    """
    rows = conn.execute(
        "SELECT j.id, p.title, p.body FROM job_intelligence j JOIN raw_posts p ON p.reddit_post_id = j.reddit_post_id"
    ).fetchall()
    stats = {"rows": 0, "with_compensation": 0, "with_experience": 0, "with_location": 0, "ai_eval_gigs": 0}
    for r in rows:
        facts = extract_job_facts(r["title"] or "", r["body"] or "")
        conn.execute(
            """UPDATE job_intelligence SET company_type=?, employment_type=?, experience_required=?, location=?,
               remote_status=?, compensation=?, currency=?, skills_json=?, frameworks_json=?, cloud_json=?,
               database_json=?, ai_requirements=?, automation_requirements=? WHERE id=?""",
            job_row_values(facts) + (r["id"],),
        )
        stats["rows"] += 1
        stats["with_compensation"] += facts["compensation"] is not None
        stats["with_experience"] += facts["experience_required"] != "unknown"
        stats["with_location"] += facts["location"] != "unknown"
        stats["ai_eval_gigs"] += bool(facts["ai_eval_gig"])
    return stats
