import sqlite3
import json

conn = sqlite3.connect('data/reddit_intel.db')
c = conn.cursor()

# Query opportunities that match all base DM_NOW criteria (CV_MATCH_STRONG, S1, P1, C1)
c.execute("""
    SELECT o.id, o.priority_tier, o.action, o.competition_level, o.competition_confidence, 
           o.engagement_velocity, p.num_comments, p.subreddit, p.title, o.why_matched, o.differentiation_angle
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.cv_match = 'CV_MATCH_STRONG' 
      AND o.technical_fit = 'S1' 
      AND o.commercial_signal = 'P1' 
      AND o.currentness = 'C1'
    ORDER BY o.priority_tier, o.id
""")

rows = c.fetchall()
print(f"Total base qualified candidates: {len(rows)}")
for r in rows:
    title = r[8][:45].encode('ascii', errors='replace').decode('ascii')
    print(f"[{r[1]}] {r[0]} | Action: {r[2]:14} | Comp: {r[3]:15} ({r[4]:6}) | Comm: {r[6]:3} | Sub: {r[7]:20} | {title}")

conn.close()
