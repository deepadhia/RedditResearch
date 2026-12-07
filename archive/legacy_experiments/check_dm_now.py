import sqlite3
import json
import sys
import codecs

if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())

conn = sqlite3.connect("data/reddit_intel.db")
conn.row_factory = sqlite3.Row
cur = conn.cursor()

cur.execute("""
    SELECT o.id, p.subreddit, p.title, p.permalink, o.technical_match, o.commercial_evidence, o.category_bucket, o.overall_confidence, o.action, o.cv_match
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.action IN ('DM_NOW', 'RESEARCH_FIRST')
    ORDER BY 
        CASE o.action WHEN 'DM_NOW' THEN 1 ELSE 2 END,
        CASE o.cv_match WHEN 'CV_MATCH_STRONG' THEN 1 WHEN 'CV_MATCH_PARTIAL' THEN 2 ELSE 3 END,
        o.overall_confidence DESC
    LIMIT 20
""")

rows = [dict(r) for r in cur.fetchall()]
print(f"Top Actionable Opportunities found (DM_NOW & RESEARCH_FIRST): {len(rows)}")
for r in rows:
    print(f"\n[{r['action']}] [{r['cv_match']}] [{r['category_bucket']}] r/{r['subreddit']}")
    print(f"  Title  : {r['title']}")
    print(f"  Match  : {r['technical_match']}")
    print(f"  Comm   : {r['commercial_evidence']}")
    print(f"  URL    : https://reddit.com{r['permalink']}")
