"""Implementation of the 6 MCP tools for Reddit Opportunity & Career Intelligence."""
import json
from typing import Dict, Any, List, Optional
from src.storage.repository import Repository

def search_opportunities(
    query: Optional[str] = None,
    subreddits: Optional[List[str]] = None,
    days: int = 30,
    intent: Optional[List[str]] = None,
    technical_fit: Optional[List[str]] = None,
    commercial_signal: Optional[List[str]] = None,
    action: Optional[List[str]] = None,
    minimum_confidence: float = 0.5,
    limit: int = 20
) -> List[Dict[str, Any]]:
    """Search surfaced opportunities filtered by intent, technical fit, and commercial signal."""
    repo = Repository()
    opps = repo.get_opportunities(
        intents=intent,
        technical_fits=technical_fit,
        commercial_signals=commercial_signal,
        actions=action,
        min_confidence=minimum_confidence,
        limit=limit
    )

    if query:
        q_lower = query.lower()
        opps = [o for o in opps if q_lower in o["title"].lower() or q_lower in o["problem_summary"].lower()]

    return opps

def get_opportunity(opportunity_id: str) -> Optional[Dict[str, Any]]:
    """Get full details of a single opportunity including evidence and inferences."""
    repo = Repository()
    opps = repo.get_opportunities(limit=5000)
    for o in opps:
        if o["id"] == opportunity_id:
            return o
    return None

def search_jobs(
    query: Optional[str] = None,
    skills: Optional[List[str]] = None,
    remote: Optional[bool] = None,
    limit: int = 20
) -> List[Dict[str, Any]]:
    """Search structured job intelligence."""
    repo = Repository()
    with repo._conn() as conn:
        rows = conn.execute(
            """
            SELECT j.*, p.title, p.subreddit, p.permalink
            FROM job_intelligence j
            JOIN raw_posts p ON j.reddit_post_id = p.reddit_post_id
            ORDER BY j.created_utc DESC LIMIT ?
            """,
            (limit * 2,)
        ).fetchall()

        results = [dict(r) for r in rows]
        for r in results:
            r["skills"] = json.loads(r["skills_json"]) if r.get("skills_json") else []

        if query:
            q_lower = query.lower()
            results = [r for r in results if q_lower in r["role_title"].lower()]

        if skills:
            target_skills = [s.lower() for s in skills]
            results = [r for r in results if any(ts in [s.lower() for s in r["skills"]] for ts in target_skills)]

        if remote is not None:
            status_match = "Remote" if remote else "On-site"
            results = [r for r in results if status_match.lower() in r["remote_status"].lower()]

        return results[:limit]

def search_interview_intelligence(
    technology: Optional[str] = None,
    round_type: Optional[str] = None,
    limit: int = 20
) -> List[Dict[str, Any]]:
    """Search interview experiences, coding rounds, and system design patterns."""
    repo = Repository()
    with repo._conn() as conn:
        query = """
            SELECT i.*, p.title, p.subreddit, p.permalink
            FROM interview_intelligence i
            JOIN raw_posts p ON i.reddit_post_id = p.reddit_post_id
            WHERE 1=1
        """
        params = []
        if round_type:
            query += " AND i.round_type = ?"
            params.append(round_type)
        query += " ORDER BY i.source_date DESC LIMIT ?"
        params.append(limit * 2)

        rows = conn.execute(query, params).fetchall()
        results = [dict(r) for r in rows]
        for r in results:
            r["technologies"] = json.loads(r["technologies_json"]) if r.get("technologies_json") else []

        if technology:
            t_lower = technology.lower()
            results = [r for r in results if any(t_lower in t.lower() for t in r["technologies"])]

        return results[:limit]

def record_outcome(
    opportunity_id: str,
    status: str,
    notes: Optional[str] = None,
    amount: Optional[float] = None,
    currency: Optional[str] = None
) -> Dict[str, Any]:
    """Record conversion outcome (contacted, interview, paid, etc.) for feedback tracking."""
    repo = Repository()
    repo.record_outcome(
        opportunity_id=opportunity_id,
        status=status,
        notes=notes,
        amount=amount,
        currency=currency
    )
    return {"status": "SUCCESS", "opportunity_id": opportunity_id, "new_status": status}

def get_market_intelligence(days: int = 30) -> Dict[str, Any]:
    """Aggregate market demand and repeated technology frequencies."""
    repo = Repository()
    with repo._conn() as conn:
        jobs = conn.execute("SELECT skills_json FROM job_intelligence").fetchall()
        freq: Dict[str, int] = {}
        for j in jobs:
            skills = json.loads(j["skills_json"]) if j["skills_json"] else []
            for s in skills:
                freq[s] = freq.get(s, 0) + 1

        sorted_skills = sorted(freq.items(), key=lambda x: x[1], reverse=True)
        return {
            "window_days": days,
            "top_requested_skills": sorted_skills,
            "total_job_samples": len(jobs)
        }
