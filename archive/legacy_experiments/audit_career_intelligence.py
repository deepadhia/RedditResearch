import sqlite3
import sys
import codecs

if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())
    sys.stderr = codecs.getwriter("utf-8")(sys.stderr.detach())

conn = sqlite3.connect("data/reddit_intel.db")
conn.row_factory = sqlite3.Row
cur = conn.cursor()

count = cur.execute("SELECT COUNT(*) FROM opportunities WHERE opportunity_type = 'CAREER_INTELLIGENCE'").fetchone()[0]
print(f"Total CAREER_INTELLIGENCE opportunities: {count}")

print("\nBreakdown by action:")
for r in cur.execute("SELECT action, COUNT(*) FROM opportunities WHERE opportunity_type = 'CAREER_INTELLIGENCE' GROUP BY action").fetchall():
    print(f"  {r[0]:<15}: {r[1]}")

print("\nBreakdown by priority_tier:")
for r in cur.execute("SELECT priority_tier, COUNT(*) FROM opportunities WHERE opportunity_type = 'CAREER_INTELLIGENCE' GROUP BY priority_tier").fetchall():
    print(f"  {r[0]:<15}: {r[1]}")

print("\nBreakdown by subreddit:")
for r in cur.execute("""
    SELECT p.subreddit, COUNT(*) 
    FROM opportunities o 
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id 
    WHERE o.opportunity_type = 'CAREER_INTELLIGENCE' 
    GROUP BY p.subreddit 
    ORDER BY COUNT(*) DESC
""").fetchall():
    print(f"  r/{r[0]:<20}: {r[1]}")

print("\nSample posts in CAREER_INTELLIGENCE (10 samples):")
for r in cur.execute("""
    SELECT o.id, o.action, o.priority_tier, p.subreddit, p.title, o.why_matched
    FROM opportunities o 
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id 
    WHERE o.opportunity_type = 'CAREER_INTELLIGENCE' 
    LIMIT 10
""").fetchall():
    print(f"[{r['id']}] [{r['action']}] [r/{r['subreddit']}] {r['title'][:70]}")

conn.close()
