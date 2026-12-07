"""Comprehensive safe additive database quarantine migration for deleted and bot ghost posts."""
import json
import logging
import re
import sqlite3
from typing import Dict, Any, Optional
from src.storage.db import get_db_connection, init_db
from src.pipeline.filter_heuristic import HeuristicFilter

logger = logging.getLogger(__name__)

def run_quarantine_migration(db_path: Optional[str] = None) -> Dict[str, Any]:
    """Safely updates existing ghost/deleted and bot/scam posts without deleting any records."""
    init_db(db_path)
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    hf = HeuristicFilter()

    # 1. Quarantine raw_posts (Mark is_ghost = 1)
    cursor.execute("""
        UPDATE raw_posts
        SET is_ghost = 1
        WHERE body IS NULL 
           OR body = '' 
           OR body IN ('[removed]', '[deleted]') 
           OR length(trim(body)) < 40
           OR author IS NULL 
           OR author = ''
           OR author IN ('[deleted]', 'AutoModerator', 'reddit')
           OR title IN ('[deleted by user]', '[removed by reddit]', '[deleted]', '[removed]')
    """)
    raw_ghost_quarantined = cursor.rowcount

    # 2. Quarantine dead/ghost records in opportunities
    cursor.execute("""
        UPDATE opportunities
        SET action = 'IGNORE',
            category_bucket = 'NOISE',
            intent = 'E',
            opportunity_type = 'GHOST_POST',
            risk_flags = '["GHOST_OR_DELETED_POST"]',
            why_matched = 'Quarantined: post content was deleted, removed, or is an uninformative stub.'
        WHERE id IN (
            SELECT o.id
            FROM opportunities o
            JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
            WHERE p.is_ghost = 1
        )
    """)
    opps_ghost_quarantined = cursor.rowcount

    # 3. Quarantine bot/scam and vendor noise records in opportunities
    cursor.execute("""
        SELECT o.id, p.title, p.body, p.author
        FROM opportunities o
        JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
        WHERE o.opportunity_type != 'GHOST_POST'
    """)
    rows = cursor.fetchall()
    opps_scam_ids = []
    for r in rows:
        opp_id, title, body, author = r[0], r[1], r[2], r[3]
        sample_text = f"{title} {body[:500] if body else ''}"
        if hf.bot_scam_regex.search(sample_text):
            opps_scam_ids.append(opp_id)

    if opps_scam_ids:
        placeholders = ",".join("?" for _ in opps_scam_ids)
        cursor.execute(f"""
            UPDATE opportunities
            SET action = 'IGNORE',
                category_bucket = 'NOISE',
                intent = 'E',
                opportunity_type = 'IGNORE',
                risk_flags = '["BOT_SCAM_OR_AGENCY_BLAST"]',
                why_matched = 'Quarantined: flagged as profile monetization scam, bot funnel, or agency blast.'
            WHERE id IN ({placeholders})
        """, opps_scam_ids)

    # 4. Quarantine dead/ghost records in job_intelligence
    cursor.execute("""
        UPDATE job_intelligence
        SET is_ghost = 1
        WHERE reddit_post_id IN (
            SELECT j.reddit_post_id
            FROM job_intelligence j
            JOIN raw_posts p ON j.reddit_post_id = p.reddit_post_id
            WHERE p.is_ghost = 1
               OR j.project_description IS NULL
               OR j.project_description IN ('[removed]', '[deleted]', '')
               OR length(trim(j.project_description)) < 50
        )
    """)
    jobs_ghost_quarantined = cursor.rowcount

    # 5. Quarantine freelancer self-promotion, job-seekers, and bot scams in job_intelligence
    cursor.execute("""
        SELECT j.id, j.reddit_post_id, j.role_title, j.project_description
        FROM job_intelligence j
        WHERE j.is_ghost = 0
    """)
    active_jobs = cursor.fetchall()
    jobs_to_quarantine_ids = []

    job_seeker_regex = re.compile(
        r"\b(hire\s+me|seeking\s+(?:an?\s+)?(?:job|internship|role)|open\s+to\s+work|"
        r"looking\s+for\s+(?:a\s+)?(?:job|internship|work|client)|"
        r"i\s+need\s+a\s+job|available\s+for\s+(?:hire|work))\b",
        re.IGNORECASE
    )

    for r in active_jobs:
        jid, pid, title, desc = r[0], r[1], r[2], r[3]
        sample_text = f"{title} {desc[:500] if desc else ''}"
        
        # Check vendor noise / [for hire]
        is_vendor, _ = hf.is_vendor_noise(title, desc or "")
        if is_vendor:
            jobs_to_quarantine_ids.append(jid)
            continue
            
        # Check bot scam
        if hf.bot_scam_regex.search(sample_text):
            jobs_to_quarantine_ids.append(jid)
            continue
            
        # Check job seeker request
        if job_seeker_regex.search(title):
            jobs_to_quarantine_ids.append(jid)
            continue

    if jobs_to_quarantine_ids:
        placeholders = ",".join("?" for _ in jobs_to_quarantine_ids)
        cursor.execute(f"""
            UPDATE job_intelligence
            SET is_ghost = 1
            WHERE id IN ({placeholders})
        """, jobs_to_quarantine_ids)

    # 6. Quarantine dead/ghost records in interview_intelligence
    cursor.execute("""
        UPDATE interview_intelligence
        SET is_ghost = 1
        WHERE question_or_problem IS NULL 
           OR question_or_problem IN ('[removed]', '[deleted]', '') 
           OR length(trim(question_or_problem)) < 50
           OR reddit_post_id IN (
               SELECT reddit_post_id FROM raw_posts WHERE is_ghost = 1
           )
    """)
    interviews_quarantined = cursor.rowcount

    conn.commit()
    conn.close()

    return {
        "status": "SUCCESS",
        "raw_ghost_quarantined": raw_ghost_quarantined,
        "opps_ghost_quarantined": opps_ghost_quarantined,
        "opps_scam_quarantined": len(opps_scam_ids),
        "jobs_ghost_quarantined": jobs_ghost_quarantined,
        "jobs_vendor_or_scam_quarantined": len(jobs_to_quarantine_ids),
        "interviews_quarantined": interviews_quarantined
    }

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    res = run_quarantine_migration()
    print("Comprehensive Quarantine Migration Results:", json.dumps(res, indent=2))
