import sqlite3
import sys
import codecs

if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())
    sys.stderr = codecs.getwriter("utf-8")(sys.stderr.detach())

conn = sqlite3.connect("data/reddit_intel.db")
conn.row_factory = sqlite3.Row
cur = conn.cursor()

rows = cur.execute("""
    SELECT o.id, o.priority_tier, o.action, o.intent, o.cv_match, o.delivery_fit, o.competition_level, o.differentiation_angle,
           p.subreddit, p.title
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.priority_tier IN ('P1', 'P2', 'P3')
    ORDER BY o.priority_tier ASC, o.action DESC
""").fetchall()

print(f"Total in P1/P2/P3: {len(rows)}")
for r in rows:
    t = r["priority_tier"]
    act = r["action"]
    intent = r["intent"]
    sub = r["subreddit"]
    title = r["title"]
    diff = r["differentiation_angle"] or "None"
    print(f"[{t}] [{act:<14}] [Intent: {intent}] [r/{sub}] {title[:70]} | Diff: {diff}")

conn.close()
