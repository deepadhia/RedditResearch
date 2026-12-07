import sqlite3
import json
import re

conn = sqlite3.connect('data/reddit_intel.db')
conn.row_factory = sqlite3.Row

# Let's search for operational pain phrases in B2B / business subreddits
pain_keywords = [
    "doing this manually",
    "manually",
    "exporting csv",
    "export to csv",
    "webhook",
    "webhooks",
    "lost leads",
    "lead triage",
    "lead generation",
    "inventory sync",
    "order sync",
    "not getting notifications",
    "missed leads",
    "zapier is too expensive",
    "n8n",
    "connect shopify"
]

subreddits = ['shopify', 'ecommerce', 'smallbusiness', 'Entrepreneur', 'n8n', 'sweatystartup', 'SaaS']

query = f"""
    SELECT reddit_post_id, subreddit, author, title, body, created_utc, permalink
    FROM raw_posts
    WHERE subreddit IN ({','.join(['?']*len(subreddits))})
      AND is_ghost = 0
    ORDER BY created_utc DESC
"""

rows = conn.execute(query, subreddits).fetchall()
print(f"Total clean business posts scanned: {len(rows)}")

matches = []
for r in rows:
    text = f"{r['title']}\n{r['body']}".lower()
    found_kws = [kw for kw in pain_keywords if kw in text]
    if found_kws:
        # Exclude self-promotion or vendors selling
        if not re.search(r"\b(i built|my app|we launched|check out my|i am offering)\b", r['title'].lower()):
            matches.append({
                "id": r['reddit_post_id'],
                "sub": r['subreddit'],
                "author": r['author'],
                "title": r['title'],
                "body": r['body'],
                "url": f"https://reddit.com{r['permalink']}",
                "keywords": found_kws,
                "created_utc": r['created_utc']
            })

print(f"Verified operational pain posts found: {len(matches)}\n")
for m in matches[:10]:
    print(f"[{m['id']}] r/{m['sub']} by u/{m['author']}")
    print(f"  Title   : {m['title']}")
    print(f"  Keywords: {', '.join(m['keywords'])}")
    print(f"  Excerpt : {m['body'][:200].replace(chr(10), ' ')}...")
    print(f"  Link    : {m['url']}\n")
