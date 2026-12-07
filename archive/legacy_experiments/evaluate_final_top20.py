import sqlite3
import json
import sys
import codecs

if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())

conn = sqlite3.connect("data/reddit_intel.db")
conn.row_factory = sqlite3.Row
cur = conn.cursor()

# Query top opportunities prioritizing DM_NOW, then RESEARCH_FIRST, then highest confidence
cur.execute("""
    SELECT o.*, p.title, p.body, p.subreddit, p.author, p.permalink, p.created_utc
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
""")

rows = [dict(r) for r in cur.fetchall()][:12]
print(f"Total Top Candidates Retrieved: {len(rows)}\n")

for i, r in enumerate(rows, 1):
    print(f"--- CANDIDATE {i:02d} ---")
    print(f"ID         : {r['id']}")
    print(f"Subreddit  : r/{r['subreddit']}")
    print(f"Title      : {r['title']}")
    print(f"URL        : https://reddit.com{r['permalink']}")
    print(f"Author     : u/{r['author']}")
    print(f"Action     : {r['action']}")
    print(f"CV Match   : {r.get('cv_match')}")
    print(f"Bucket     : {r.get('category_bucket')}")
    print(f"Tech Match : {r['technical_match']}")
    print(f"Comm Ev    : {r['commercial_evidence']}")
    print(f"Confidence : {r['overall_confidence']}")
    print(f"Next Step  : {r['recommended_next_step']}")
    print(f"Body Intro : {r.get('body', '')[:300].strip().replace(chr(10), ' ')}")
    print()
