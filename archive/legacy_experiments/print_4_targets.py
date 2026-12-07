import sqlite3
import sys
import codecs

if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())

conn = sqlite3.connect("data/reddit_intel.db")
conn.row_factory = sqlite3.Row

ids = ['opp_1wqkq88', 'opp_1wr0hqf', 'opp_1wrivhh', 'opp_1wotlm7']
for opp_id in ids:
    r = conn.execute("""
        SELECT o.id, p.subreddit, p.title, p.author, p.permalink, p.body, o.technical_match, o.commercial_evidence
        FROM opportunities o
        JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
        WHERE o.id = ?
    """, (opp_id,)).fetchone()
    if r:
        print("=" * 60)
        print(f"ID        : {r['id']} (r/{r['subreddit']})")
        print(f"Title     : {r['title']}")
        print(f"Author    : u/{r['author']}")
        print(f"URL       : https://reddit.com{r['permalink']}")
        print(f"Tech      : {r['technical_match']}")
        print(f"Comm      : {r['commercial_evidence']}")
        print("Body:")
        print(r['body'])
        print()
