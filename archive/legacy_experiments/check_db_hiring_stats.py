"""Check existing database statistics for developer hiring boards."""
import sqlite3

conn = sqlite3.connect("data/reddit_intel.db")
cur = conn.cursor()

print("--- Posts by Subreddit in DB ---")
cur.execute("""
    SELECT subreddit, COUNT(*) as post_count,
           SUM(CASE WHEN intent = 'A' THEN 1 ELSE 0 END) as hiring_intent,
           SUM(CASE WHEN cv_match = 'CV_MATCH_STRONG' THEN 1 ELSE 0 END) as strong_cv,
           SUM(CASE WHEN weekend_fit IN ('WEEKEND_NOW', 'WEEKEND_POSSIBLE', 'REVIEW') THEN 1 ELSE 0 END) as weekend_candidates
    FROM opportunities
    WHERE subreddit IN ('developers_hire', 'hiredev', 'FullStackDevelopers', 'devjobs', 'forhire')
    GROUP BY subreddit
""")
for row in cur.fetchall():
    print(f"Subreddit: r/{row[0]:<20} | Total: {row[1]:<5} | Hiring Intent: {row[2]:<4} | Strong CV: {row[3]:<4} | Weekend Candidates: {row[4]}")

conn.close()
