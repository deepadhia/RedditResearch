import sqlite3

conn = sqlite3.connect('data/reddit_intel.db')
conn.row_factory = sqlite3.Row

r = conn.execute("SELECT title, body, author, permalink FROM raw_posts WHERE reddit_post_id = '1xvoko0'").fetchone()
if r:
    print(f"TITLE: {r['title']}")
    print(f"BODY:\n{r['body']}")
