import sqlite3
import json

conn = sqlite3.connect('data/reddit_intel.db')
conn.execute("UPDATE raw_posts SET is_ghost = 1 WHERE reddit_post_id = ?", ('1xvz09t',))
conn.execute("UPDATE opportunities SET action = 'IGNORE', priority_tier = 'P4', risk_flags = ? WHERE canonical_post_id = ?", 
             (json.dumps(["POST_DELETED_BY_AUTHOR"]), '1xvz09t'))
conn.commit()
print("Successfully quarantined 1xvz09t as ghost in db.")
