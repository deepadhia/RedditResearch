import sqlite3
import codecs
import sys

# Force utf-8
sys.stdout = codecs.getwriter('utf-8')(sys.stdout.detach())

conn = sqlite3.connect('data/reddit_intel.db')
c = conn.cursor()

print("=== CHECKING THE 8 DM_NOW LEADS ===")
c.execute("""
    SELECT o.id, p.subreddit, o.priority_tier, o.opportunity_type, o.intent, o.commercial_signal, p.title, p.body
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.action = 'DM_NOW'
    ORDER BY o.priority_tier, o.id
""")
for r in c.fetchall():
    opp_id, sub, tier, opp_type, intent, comm, title, body = r
    body_clean = (body or '')[:120].replace('\n', ' ')
    print(f"[{tier}] {opp_id} | r/{sub:20} | Type: {opp_type:20} | Intent: {intent} | Comm: {comm}")
    print(f"     Title: {title}")
    print(f"     Body : {body_clean}")
    print("-" * 80)

print("\n=== CHECKING THE 17 P1 LEADS ===")
c.execute("""
    SELECT o.id, p.subreddit, o.action, o.opportunity_type, o.intent, o.commercial_signal, p.title, p.body
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.priority_tier = 'P1'
    ORDER BY o.action, o.id
""")
for r in c.fetchall():
    opp_id, sub, act, opp_type, intent, comm, title, body = r
    body_clean = (body or '')[:100].replace('\n', ' ')
    print(f"[{act:12}] {opp_id} | r/{sub:20} | Type: {opp_type:20} | Intent: {intent} | Comm: {comm}")
    print(f"     Title: {title}")
    print(f"     Body : {body_clean}")
    print("-" * 80)

print("\n=== COMPLETE INTENT BREAKDOWN ACROSS P1, P2, P3 ===")
c.execute("""
    SELECT priority_tier, intent, opportunity_type, action, COUNT(*)
    FROM opportunities
    WHERE priority_tier IN ('P1', 'P2', 'P3')
    GROUP BY priority_tier, intent, opportunity_type, action
    ORDER BY priority_tier, action, intent
""")
for r in c.fetchall():
    print(f"Tier: {r[0]} | Action: {r[3]:14} | Intent: {r[1]} | Type: {r[2]:22} | Count: {r[4]}")

conn.close()
