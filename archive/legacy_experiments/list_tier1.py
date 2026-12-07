import json
import sqlite3
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

with open('scratch/market_intelligence_18fields.json', encoding='utf-8') as f:
    data = json.load(f)

tier1 = [d for d in data if d['evidence_tier'] == 'TIER_1_REPLICABLE']
print(f"Total Tier-1 Cases: {len(tier1)}\n")

conn = sqlite3.connect('data/reddit_intel.db')
conn.row_factory = sqlite3.Row

for i, t in enumerate(tier1, 1):
    pid = t['reddit_post_id']
    r = conn.execute('SELECT title, body, permalink FROM raw_posts WHERE reddit_post_id=?', (pid,)).fetchone()
    body_len = len(r['body']) if r and r['body'] else 0
    sub = t['subreddit']
    author = t['author']
    score = t['replicability_score']
    title = t['title'][:65]
    print(f"{i:2d}. [{score:4.1f}] r/{sub:18} u/{author:20} (len: {body_len:5d}) | {title}")

conn.close()
