import sqlite3

conn = sqlite3.connect('data/reddit_intel.db')
conn.row_factory = sqlite3.Row

rows = conn.execute("""
    SELECT reddit_post_id, subreddit, author, title, body, created_utc 
    FROM raw_posts 
    WHERE subreddit IN ('shopify', 'ecommerce', 'n8n') 
      AND is_ghost = 0
    ORDER BY created_utc DESC 
    LIMIT 10
""").fetchall()

print(f"Top 10 fresh B2B posts:")
for r in rows:
    print(f"[{r['reddit_post_id']}] r/{r['subreddit']} by u/{r['author']}")
    print(f"  Title: {r['title'][:80]}")
    print(f"  Body : {r['body'][:120]}...\n")
