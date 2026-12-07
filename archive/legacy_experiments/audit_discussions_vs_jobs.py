import sqlite3

conn = sqlite3.connect('data/reddit_intel.db')
c = conn.cursor()

print("=== AUDIT OF ALL 41 P3 POSTS ===")
c.execute("""
    SELECT o.id, p.subreddit, o.action, o.opportunity_type, o.intent, o.cv_match, o.commercial_signal, p.title, p.body
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.priority_tier = 'P3'
    ORDER BY o.action, o.id
""")
p3_rows = c.fetchall()

hiring_offers = []
discussions = []
other = []

for r in p3_rows:
    opp_id, sub, act, opp_type, intent, cv, comm, title, body = r
    # Analyze if it's a real hiring offer or discussion
    title_lower = title.lower()
    body_snippet = (body or '')[:200].replace('\n', ' ')
    
    # Check heuristic markers
    is_real_hire = False
    if any(h in title_lower for h in ['[hiring]', 'hiring', '[hire]']) and 'for hire' not in title_lower and '[for hire]' not in title_lower:
        is_real_hire = True
    elif intent in ('A', 'B') and comm in ('P1', 'P2') and opp_type in ('FULL_TIME', 'CONTRACT', 'FIXED_SCOPE_FREELANCE', 'SMALL_GIG'):
        is_real_hire = True

    status_tag = "HIRING_OFFER" if is_real_hire else "DISCUSSION_OR_NOISE"
    if is_real_hire:
        hiring_offers.append(r)
    else:
        discussions.append(r)

    print(f"[{status_tag}] {opp_id} | r/{sub:18} | Act: {act:14} | Type: {opp_type:20} | Intent: {intent} | {title[:55]}")

print(f"\nP3 Breakdown: {len(hiring_offers)} Hiring Offers vs {len(discussions)} Discussions/Questions/Noise out of {len(p3_rows)} total.")

print("\n=== AUDIT OF ALL 17 P1 POSTS ===")
c.execute("""
    SELECT o.id, p.subreddit, o.action, o.opportunity_type, o.intent, p.title
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.priority_tier = 'P1'
    ORDER BY o.action, o.id
""")
p1_rows = c.fetchall()
for r in p1_rows:
    print(f"  {r[0]} | r/{r[1]:20} | Act: {r[2]:10} | Type: {r[3]:22} | Intent: {r[4]} | {r[5][:50]}")

print("\n=== AUDIT OF ALL 8 DM_NOW POSTS ===")
c.execute("""
    SELECT o.id, p.subreddit, o.priority_tier, o.opportunity_type, o.intent, p.title
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.action = 'DM_NOW'
    ORDER BY o.priority_tier, o.id
""")
dm_rows = c.fetchall()
for r in dm_rows:
    print(f"  [{r[2]}] {r[0]} | r/{r[1]:20} | Type: {r[3]:22} | Intent: {r[4]} | {r[5][:50]}")

conn.close()
