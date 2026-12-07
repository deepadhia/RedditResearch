import sqlite3
import json

conn = sqlite3.connect('data/reddit_intel.db')
conn.row_factory = sqlite3.Row

rows = conn.execute("""
    SELECT o.id, o.canonical_post_id, o.priority_tier, o.action, o.cv_match, o.opportunity_type, 
           o.budget_tier, p.title, p.subreddit, p.author, p.permalink, p.created_utc, length(p.body) as blen
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.action IN ('DM_NOW', 'RESEARCH_FIRST')
      AND o.priority_tier IN ('P1', 'P2')
      AND p.is_ghost = 0
    ORDER BY p.created_utc DESC
    LIMIT 20
""").fetchall()

print(f"Found {len(rows)} active P1/P2 opportunities:")
for r in rows:
    print(f"[{r['id']}] Tier:{r['priority_tier']} | Budget:{r['budget_tier']} | r/{r['subreddit']} | u/{r['author']}")
    print(f"  Title: {r['title'][:80]}")
    print(f"  Link : https://reddit.com{r['permalink']}\n")
