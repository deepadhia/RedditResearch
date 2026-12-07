"""Backfill script for Competition Intelligence v2 and Priority Tiers (P1-P4).
Reads canonical opportunities from SQLite, recalculates Competition v2 and Priority Tiers
using historical post age (snapshot-relative), and updates the opportunities table safely.
"""
import sys
import codecs
import json
import sqlite3
import time
from pathlib import Path

# Ensure UTF-8 console output
if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())
    sys.stderr = codecs.getwriter("utf-8")(sys.stderr.detach())

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.storage.db import get_db_connection, init_db
from src.pipeline.classifier import OpportunityClassifier

def run_backfill(db_path: str = "data/reddit_intel.db"):
    init_db()
    conn = get_db_connection(db_path)
    conn.row_factory = sqlite3.Row
    classifier = OpportunityClassifier()

    print("=" * 65)
    print("STARTING COMPETITION INTELLIGENCE v2 RECLASSIFICATION & BACKFILL")
    print("=" * 65)

    cur = conn.cursor()
    # Fetch all canonical opportunities joined with their raw post data
    rows = cur.execute("""
        SELECT o.id, o.intent, o.cv_match, o.delivery_fit, o.action,
               p.reddit_post_id, p.subreddit, p.author, p.title, p.body,
               p.created_utc, p.num_comments, p.score, p.link_flair_text,
               p.last_seen_at, p.ingested_at
        FROM opportunities o
        JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    """).fetchall()

    total = len(rows)
    print(f"Total canonical opportunities to evaluate: {total}")

    updates = []
    tier_counts = {"P1": 0, "P2": 0, "P3": 0, "P4": 0}
    level_counts = {"LOW_APPARENT": 0, "MEDIUM_APPARENT": 0, "HIGH_APPARENT": 0, "UNKNOWN": 0}
    action_counts = {}

    start_time = time.time()
    for idx, r in enumerate(rows, 1):
        post_dict = dict(r)
        
        # Run classification with historical post snapshot
        opp = classifier.classify(post_dict)

        comp_level = opp.get("competition_level", "UNKNOWN")
        comp_conf = opp.get("competition_confidence", "LOW")
        appl_cnt = opp.get("applicant_count")
        velocity = opp.get("engagement_velocity", 0.0)
        comp_ev = json.dumps(opp.get("competition_evidence", []))
        priority = opp.get("priority_tier", "P4")
        diff_angle = opp.get("differentiation_angle")
        action = opp.get("action", "IGNORE")
        next_step = opp.get("recommended_next_step", "")
        comp_sig = opp.get("competition_signal", "UNKNOWN")
        comp_reasons = json.dumps(opp.get("competition_reasons", []))

        tier_counts[priority] = tier_counts.get(priority, 0) + 1
        level_counts[comp_level] = level_counts.get(comp_level, 0) + 1
        action_counts[action] = action_counts.get(action, 0) + 1

        updates.append((
            comp_level, comp_conf, appl_cnt, velocity, comp_ev,
            priority, diff_angle, action, next_step, comp_sig, comp_reasons,
            r["id"]
        ))

    # Batch update SQLite in chunks
    print("\nWriting updates to SQLite database...")
    batch_size = 1000
    for i in range(0, len(updates), batch_size):
        batch = updates[i:i + batch_size]
        cur.executemany("""
            UPDATE opportunities SET
                competition_level = ?,
                competition_confidence = ?,
                applicant_count = ?,
                engagement_velocity = ?,
                competition_evidence = ?,
                priority_tier = ?,
                differentiation_angle = ?,
                action = ?,
                recommended_next_step = ?,
                competition_signal = ?,
                competition_reasons = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, batch)
        conn.commit()

    elapsed = time.time() - start_time
    print(f"Successfully updated {len(updates)} records in {elapsed:.2f} seconds!")

    print("\n" + "=" * 65)
    print("BACKFILL AUDIT & DISTRIBUTION SUMMARY")
    print("=" * 65)

    print("\nPriority Tier Distribution (P1-P4):")
    for t in ["P1", "P2", "P3", "P4"]:
        pct = (tier_counts.get(t, 0) / total) * 100 if total else 0
        print(f"  {t:<5} : {tier_counts.get(t, 0):6d} ({pct:5.2f}%)")

    print("\nCompetition Level Distribution:")
    for lvl in ["LOW_APPARENT", "MEDIUM_APPARENT", "HIGH_APPARENT", "UNKNOWN"]:
        pct = (level_counts.get(lvl, 0) / total) * 100 if total else 0
        print(f"  {lvl:<16} : {level_counts.get(lvl, 0):6d} ({pct:5.2f}%)")

    print("\nAction Distribution:")
    for act, count in sorted(action_counts.items(), key=lambda x: x[1], reverse=True):
        pct = (count / total) * 100 if total else 0
        print(f"  {act:<16} : {count:6d} ({pct:5.2f}%)")

    conn.close()

if __name__ == "__main__":
    run_backfill()
