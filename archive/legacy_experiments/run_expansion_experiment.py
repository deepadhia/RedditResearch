"""50% Expansion Test & Top 20 Evaluation Runner.
Ingests 14 days of 8 additional subreddits, runs classification with CV-grounded matching,
and computes metrics A, B, C, D across the top 20 candidates.
"""
import codecs
import json
import logging
import sys
import time
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Fix Windows console UTF-8 output
if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())
    sys.stderr = codecs.getwriter("utf-8")(sys.stderr.detach())

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

from src.storage.db import init_db
from src.storage.repository import Repository
from src.pipeline.ingest import IngestionPipeline
from src.intelligence.opportunity_engine import OpportunityEngine
from src.intelligence.job_engine import JobEngine
from src.intelligence.interview_engine import InterviewEngine

EXPANSION_SUBREDDITS = [
    "forhire",
    "hireaideveloper",
    "FullStackDevelopers",
    "NoCode",
    "Zapier",
    "Entrepreneur",
    "SaaS",
    "developersIndia"
]

def main():
    init_db()
    repo = Repository()
    pipeline = IngestionPipeline(repo=repo)
    days = 14

    print("=" * 60)
    print("STEP 1: Ingesting 14-day window for 8 expansion subreddits")
    print("=" * 60)

    ingest_results = {}
    for sub in EXPANSION_SUBREDDITS:
        print(f"\n[INGESTING] r/{sub} (past {days} days)...")
        try:
            res = pipeline.ingest_subreddit(subreddit=sub, days=days)
            ingest_results[sub] = res
            print(f"  -> {res.get('posts_fetched', 0)} fetched, {res.get('posts_new', 0)} new (Status: {res.get('status')})")
        except Exception as e:
            logger.error(f"Failed ingesting r/{sub}: {e}")
            ingest_results[sub] = {"status": "FAILED", "error": str(e)}

    print("\n" + "=" * 60)
    print("STEP 2: Running 3-Stage Filtering, Deduplication & Classification")
    print("=" * 60)

    engine = OpportunityEngine(repo=repo)
    class_summary = engine.process_and_classify_all(limit=5000)
    print("\nClassification Summary:")
    for k, v in class_summary.items():
        print(f"  {k:30}: {v}")

    # Extract Job Market & Interview Intelligence
    print("\nExtracting Job Market & Interview Intelligence...")
    raw_posts = repo.get_raw_posts_for_subreddits(limit=5000)
    job_engine = JobEngine(repo)
    interview_engine = InterviewEngine(repo)
    jobs_saved = job_engine.extract_and_store_jobs(raw_posts)
    interviews_saved = interview_engine.extract_and_store_interviews(raw_posts)
    print(f"  Jobs Extracted & Stored       : {jobs_saved}")
    print(f"  Interviews Extracted & Stored : {interviews_saved}")

    print("\n" + "=" * 60)
    print("STEP 3: Aggregated Database Statistics")
    print("=" * 60)

    with repo._conn() as conn:
        total_raw = conn.execute("SELECT COUNT(*) FROM raw_posts").fetchone()[0]
        total_opps = conn.execute("SELECT COUNT(*) FROM opportunities").fetchone()[0]
        
        cv_counts = conn.execute("SELECT cv_match, COUNT(*) FROM opportunities GROUP BY cv_match").fetchall()
        bucket_counts = conn.execute("SELECT category_bucket, COUNT(*) FROM opportunities GROUP BY category_bucket").fetchall()
        action_counts = conn.execute("SELECT action, COUNT(*) FROM opportunities GROUP BY action").fetchall()
        intent_counts = conn.execute("SELECT intent, COUNT(*) FROM opportunities GROUP BY intent").fetchall()

    print(f"Total Raw Ingested Posts: {total_raw}")
    print(f"Total Canonical Opportunities: {total_opps}")
    
    print("\nCV Match Distribution:")
    for m, c in cv_counts:
        print(f"  {str(m):25}: {c}")

    print("\n5 Category Buckets:")
    for b, c in bucket_counts:
        print(f"  {str(b):25}: {c}")

    print("\nAction Distribution:")
    for a, c in action_counts:
        print(f"  {str(a):25}: {c}")

    print("\n" + "=" * 60)
    print("STEP 4: Top 20 Candidates for Manual Inspection")
    print("=" * 60)

    # Pull top candidates prioritizing DM_NOW, then RESEARCH_FIRST, then highest confidence
    # and CV_MATCH_STRONG / CV_MATCH_PARTIAL
    with repo._conn() as conn:
        top_rows = conn.execute("""
            SELECT o.*, p.title, p.subreddit, p.author, p.permalink, p.created_utc
            FROM opportunities o
            JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
            WHERE o.action IN ('DM_NOW', 'RESEARCH_FIRST', 'OBSERVE')
            ORDER BY 
                CASE o.action 
                    WHEN 'DM_NOW' THEN 1 
                    WHEN 'RESEARCH_FIRST' THEN 2 
                    ELSE 3 
                END,
                CASE o.cv_match
                    WHEN 'CV_MATCH_STRONG' THEN 1
                    WHEN 'CV_MATCH_PARTIAL' THEN 2
                    ELSE 3
                END,
                o.overall_confidence DESC,
                p.created_utc DESC
            LIMIT 20
        """).fetchall()

    top_20 = [dict(r) for r in top_rows]
    print(f"Found {len(top_20)} top opportunities for inspection.\n")

    for idx, item in enumerate(top_20, 1):
        print(f"[{idx:02d}] {item['id']} | r/{item['subreddit']} | {item['action']} | {item['cv_match']} | {item['category_bucket']}")
        print(f"     Title: {item['title'][:90]}")
        print(f"     URL  : https://reddit.com{item['permalink']}")
        print(f"     Tech : {item['technical_match']}")
        print(f"     Comm : {item['commercial_evidence']}")
        print(f"     Conf : {item['overall_confidence']:.2f} | Intent: {item['intent']}")
        print(f"     Next : {item['recommended_next_step']}")
        print("-" * 60)

    # Calculate Metrics A, B, C, D on Top 20
    if top_20:
        n = len(top_20)
        strong_or_partial = sum(1 for o in top_20 if o.get("cv_match") in ["CV_MATCH_STRONG", "CV_MATCH_PARTIAL"])
        real_opps = sum(1 for o in top_20 if o.get("category_bucket") in ["DIRECT_JOB_MATCH", "FREELANCE_BUSINESS_APP", "BUSINESS_PAIN", "ADJACENT_OPPORTUNITY"])
        direct_dm = sum(1 for o in top_20 if o.get("action") == "DM_NOW")

        metric_a = (strong_or_partial / n) * 100
        metric_b = (real_opps / n) * 100
        metric_c = (direct_dm / n) * 100

        print("\n" + "=" * 60)
        print("EXPERIMENT EVALUATION METRICS (TOP 20)")
        print("=" * 60)
        print(f"Metric A - Useful Output Rate (Strong + Partial CV Match) : {strong_or_partial}/{n} ({metric_a:.1f}%)")
        print(f"Metric B - Actual Opportunity Rate (Hiring/Pain/Apps)      : {real_opps}/{n} ({metric_b:.1f}%)")
        print(f"Metric C - Directly Actionable (Worth Contacting / DM_NOW): {direct_dm}/{n} ({metric_c:.1f}%)")
        print(f"Metric D - Career Intelligence Extracted                  : {jobs_saved} jobs, {interviews_saved} interview insights")
        print("=" * 60)

if __name__ == "__main__":
    main()
