import sqlite3
import sys

sys.stdout.reconfigure(encoding='utf-8')
conn = sqlite3.connect('data/reddit_intel.db')
c = conn.cursor()

queries = [
    ("Backend / Distributed Systems", "SELECT title, score, subreddit FROM raw_posts WHERE (title LIKE '%backend%' OR title LIKE '%distributed%' OR title LIKE '%microservices%') AND (title LIKE '%offer%' OR title LIKE '%salary%' OR title LIKE '%career%' OR title LIKE '%lpa%' OR title LIKE '%hiring%') ORDER BY score DESC LIMIT 10"),
    ("DevOps / Platform / Cloud", "SELECT title, score, subreddit FROM raw_posts WHERE (title LIKE '%devops%' OR title LIKE '%sre%' OR title LIKE '%cloud%' OR title LIKE '%platform%') AND (title LIKE '%offer%' OR title LIKE '%salary%' OR title LIKE '%career%' OR title LIKE '%lpa%' OR title LIKE '%hiring%') ORDER BY score DESC LIMIT 10"),
    ("Data / ML / AI Engineering", "SELECT title, score, subreddit FROM raw_posts WHERE (title LIKE '%data engineer%' OR title LIKE '%ml engineer%' OR title LIKE '%ai%') AND (title LIKE '%offer%' OR title LIKE '%salary%' OR title LIKE '%career%' OR title LIKE '%lpa%' OR title LIKE '%hiring%') ORDER BY score DESC LIMIT 10"),
    ("Quant / High Pay Offers", "SELECT title, score, subreddit FROM raw_posts WHERE (title LIKE '%quant%' OR title LIKE '%fintech%' OR title LIKE '%trading%' OR title LIKE '%30 lpa%' OR title LIKE '%40 lpa%' OR title LIKE '%50 lpa%') ORDER BY score DESC LIMIT 10")
]

for category, q in queries:
    print(f"\n==================== {category} ====================")
    for title, score, sub in c.execute(q).fetchall():
        print(f"[{sub}] (Score: {score}) {title}")
