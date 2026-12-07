"""Compile exact data for Part A - J of the Outcome Intelligence & Weekend Freelance Report."""
import sqlite3
import json
import re
import sys
import codecs

if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())

conn = sqlite3.connect("data/reddit_intel.db")
conn.row_factory = sqlite3.Row
cur = conn.cursor()

# 1. Total counts by subreddit
subs = cur.execute("SELECT subreddit, count(*) FROM raw_posts GROUP BY subreddit ORDER BY count(*) DESC").fetchall()
print("=== Subreddit Raw Post Counts ===")
for s in subs:
    print(f"  r/{s[0]:22}: {s[1]}")

# 2. Date ranges
min_ts = cur.execute("SELECT MIN(created_utc), MAX(created_utc) FROM raw_posts").fetchone()
from datetime import datetime, timezone
d_min = datetime.fromtimestamp(min_ts[0], tz=timezone.utc).strftime("%Y-%m-%d")
d_max = datetime.fromtimestamp(min_ts[1], tz=timezone.utc).strftime("%Y-%m-%d")
print(f"\nCorpus Date Range: {d_min} to {d_max} (14 days)")

# 3. Pull all posts in r/forhire, r/hiredev, r/developers_hire, r/FullStackDevelopers that are [Hiring]
hiring_posts = cur.execute("""
    SELECT subreddit, reddit_post_id, title, author, permalink, body
    FROM raw_posts
    WHERE subreddit IN ('forhire', 'hiredev', 'developers_hire', 'FullStackDevelopers')
      AND (
          title LIKE '%[hiring]%' OR title LIKE '%hiring%' OR title LIKE '%looking for%'
          OR title LIKE '%[hire]%' OR title LIKE '%hire%'
      )
      AND title NOT LIKE '%[for hire]%' AND title NOT LIKE '%for hire]%' AND title NOT LIKE '%[forhire]%'
""").fetchall()
print(f"\nTotal potential [Hiring] posts in hiring subreddits: {len(hiring_posts)}")

conn.close()
