import sqlite3

conn = sqlite3.connect('data/reddit_intel.db')
conn.row_factory = sqlite3.Row

rows = conn.execute("""
    SELECT reddit_post_id, subreddit, author, title, body, created_utc, permalink
    FROM raw_posts
    WHERE subreddit IN ('shopify', 'ecommerce')
      AND is_ghost = 0
      AND (
          body LIKE '%manually%' 
          OR body LIKE '%inventory%' 
          OR body LIKE '%order%' 
          OR body LIKE '%shipping%' 
          OR body LIKE '%sync%'
          OR title LIKE '%manually%'
          OR title LIKE '%sync%'
      )
    ORDER BY created_utc DESC
    LIMIT 15
""").fetchall()

print(f"Top eCommerce / Shopify Operational Friction Posts: {len(rows)}")
for r in rows:
    print(f"[{r['reddit_post_id']}] r/{r['subreddit']} by u/{r['author']}")
    print(f"  Title  : {r['title']}")
    print(f"  Excerpt: {r['body'][:160].replace(chr(10), ' ')}...")
    print(f"  Link   : https://reddit.com{r['permalink']}\n")
