import sqlite3
from datetime import datetime, timezone

conn = sqlite3.connect('data/reddit_intel.db')
c = conn.cursor()

c.execute('SELECT MAX(created_utc) FROM raw_posts')
max_ts = c.fetchone()[0]
one_day_ago = max_ts - 86400

print(f"Max timestamp in DB: {datetime.fromtimestamp(max_ts, tz=timezone.utc)}")
print(f"Checking window: {datetime.fromtimestamp(one_day_ago, tz=timezone.utc)} to {datetime.fromtimestamp(max_ts, tz=timezone.utc)}\n")

c.execute("""
    SELECT o.id, o.priority_tier, o.action, o.competition_level, o.competition_confidence,
           p.num_comments, p.subreddit, p.created_utc, p.title, o.why_matched, o.differentiation_angle
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE p.created_utc >= ?
    ORDER BY o.priority_tier, p.created_utc DESC
""", (one_day_ago,))

rows = c.fetchall()
print(f"Total opportunities in the last 24h of DB: {len(rows)}")

by_tier = {}
for r in rows:
    tier = r[1]
    by_tier[tier] = by_tier.get(tier, 0) + 1
print(f"By tier in last 24h: {by_tier}\n")

for r in rows:
    post_time = datetime.fromtimestamp(r[7], tz=timezone.utc).strftime('%Y-%m-%d %H:%M')
    title = r[8][:50].encode('ascii', errors='replace').decode('ascii')
    print(f"[{r[1]}] {r[0]} | {r[2]:14} | {r[3]:15} | comm: {r[5]:2} | {r[6]:20} | {post_time} | {title}")

conn.close()
