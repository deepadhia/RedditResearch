import sqlite3

conn = sqlite3.connect('data/reddit_intel.db')
conn.row_factory = sqlite3.Row

# Let's inspect active opportunities where action is actionable and post is not ghost
rows = conn.execute("""
    SELECT o.id, o.canonical_post_id, o.priority_tier, o.action, o.cv_match, o.opportunity_type,
           o.category_bucket, p.title, p.subreddit, p.author, p.permalink, p.created_utc, length(p.body) as blen
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.action IN ('DM_NOW', 'RESEARCH_FIRST')
      AND p.is_ghost = 0
    ORDER BY p.created_utc DESC
    LIMIT 25
""").fetchall()

print(f"Total actionable opportunities: {len(rows)}")
for r in rows:
    print(f"[{r['id']}] Tier:{r['priority_tier']} | Bucket:{r['category_bucket']} | r/{r['subreddit']} | u/{r['author']}")
    print(f"  Title: {r['title'][:80]}")
    print(f"  Link : https://reddit.com{r['permalink']}")
    print(f"  Action: {r['action']}\n")
