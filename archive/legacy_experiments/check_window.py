import sqlite3
from datetime import datetime, timezone

conn = sqlite3.connect('data/reddit_intel.db')
c = conn.cursor()
c.execute('SELECT MIN(created_utc), MAX(created_utc), COUNT(*) FROM raw_posts')
min_ts, max_ts, count = c.fetchone()
min_dt = datetime.fromtimestamp(min_ts, tz=timezone.utc)
max_dt = datetime.fromtimestamp(max_ts, tz=timezone.utc)
days_span = (max_ts - min_ts) / 86400
print(f"Total raw posts: {count}")
print(f"Date range: {min_dt.strftime('%Y-%m-%d %H:%M')} to {max_dt.strftime('%Y-%m-%d %H:%M')} ({days_span:.1f} days)")

c.execute('SELECT subreddit, count(*), min(created_utc), max(created_utc) FROM raw_posts GROUP BY subreddit')
for r in c.fetchall():
    s_dt = datetime.fromtimestamp(r[2], tz=timezone.utc).strftime('%Y-%m-%d')
    e_dt = datetime.fromtimestamp(r[3], tz=timezone.utc).strftime('%Y-%m-%d')
    print(f"  {r[0]:25} | count: {r[1]:5} | {s_dt} to {e_dt}")
conn.close()
