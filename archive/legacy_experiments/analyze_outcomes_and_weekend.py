"""Deep extraction and classification of:
1. Firsthand Outcome Stories (Class A, B, C, D, E, F)
2. Buyer-side Weekend Freelance Gigs (<20h, fixed scope, compensation)
"""
import sqlite3
import json
import re
import sys
import codecs
from pathlib import Path

if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())

conn = sqlite3.connect("data/reddit_intel.db")
conn.row_factory = sqlite3.Row

# ---------------------------------------------------------------------
# 1. OUTCOME STORIES CLASSIFICATION
# ---------------------------------------------------------------------
print("=" * 70)
print("ANALYZING FIRSTHAND OUTCOME STORIES")
print("=" * 70)

cur = conn.cursor()
cur.execute("""
    SELECT id, reddit_post_id, subreddit, author, title, body, permalink, created_utc
    FROM raw_posts
    WHERE (
        title LIKE '%offer%' OR title LIKE '%hired%' OR title LIKE '%got the job%' 
        OR title LIKE '%got paid%' OR title LIKE '%landed%' OR title LIKE '%client%'
        OR body LIKE '%got hired%' OR body LIKE '%received an offer%' OR body LIKE '%signed an offer%'
        OR body LIKE '%accepted an offer%' OR body LIKE '%finally got paid%' OR body LIKE '%found a client%'
    )
""")
rows = cur.fetchall()
print(f"Total potential outcome posts to evaluate: {len(rows)}")

outcomes_analyzed = []
for r in rows:
    title = r["title"] or ""
    body = r["body"] or ""
    full_text = f"{title}\n{body}".lower()
    
    # Check for actual outcome indicators
    got_hired = bool(re.search(r"\b(got hired|was hired|accepted (the|an) offer|signed (the|an) offer|landed a job|got the job|received an offer)\b", full_text))
    got_interview = bool(re.search(r"\b(got an interview|interview call|shortlisted for interview|cleared round)\b", full_text))
    got_paid_client = bool(re.search(r"\b(got paid|client paid|landed a client|found a client|first client)\b", full_text))
    
    if not (got_hired or got_interview or got_paid_client):
        continue
        
    # Classify evidence
    # A = Strong Firsthand Job Outcome (hired/offer)
    # B = Firsthand Interview/Callback
    # C = Firsthand Paid Freelance Outcome (client/paid)
    # D = Secondhand community claim ("my friend got", "people say")
    # E = Promotional / Suspicious (course sellers, referral spam, brand new throwaway with agency pitch)
    # F = Not an outcome (asking for advice, "how to get hired")
    
    is_asking_advice = bool(re.search(r"\b(how to get|how do i get|help me get|tips to get|chance of getting|will i get)\b", title.lower()))
    if is_asking_advice:
        cat = "F"
    elif "my friend" in full_text or "someone told me" in full_text or "people are getting" in full_text:
        cat = "D"
    elif any(promo in full_text for promo in ["join my", "check out my", "use my referral", "dm me for course", "our platform helps"]):
        cat = "E"
    elif got_paid_client:
        cat = "C"
    elif got_hired:
        cat = "A"
    elif got_interview:
        cat = "B"
    else:
        cat = "F"
        
    outcomes_analyzed.append({
        "id": r["reddit_post_id"],
        "subreddit": r["subreddit"],
        "author": r["author"],
        "title": title,
        "body": body,
        "permalink": r["permalink"],
        "created_utc": r["created_utc"],
        "category": cat
    })

cat_counts = {}
for o in outcomes_analyzed:
    cat_counts[o["category"]] = cat_counts.get(o["category"], 0) + 1

print("\nOutcome Classification Breakdown:")
for k in ["A", "B", "C", "D", "E", "F"]:
    print(f"  Class {k}: {cat_counts.get(k, 0)}")

print("\n--- TOP CLASS A (Strong Firsthand Job Outcome) ---")
for o in [x for x in outcomes_analyzed if x["category"] == "A"][:8]:
    print(f"r/{o['subreddit']} | u/{o['author']} | {o['title']}")
    print(f"  URL: https://reddit.com{o['permalink']}")
    print(f"  Body Excerpt: {o['body'][:250].replace(chr(10), ' ')}")
    print()

print("\n--- TOP CLASS C (Firsthand Paid Freelance Outcome) ---")
for o in [x for x in outcomes_analyzed if x["category"] == "C"][:8]:
    print(f"r/{o['subreddit']} | u/{o['author']} | {o['title']}")
    print(f"  URL: https://reddit.com{o['permalink']}")
    print(f"  Body Excerpt: {o['body'][:250].replace(chr(10), ' ')}")
    print()

print("\n--- TOP CLASS B (Firsthand Interview / Callback) ---")
for o in [x for x in outcomes_analyzed if x["category"] == "B"][:5]:
    print(f"r/{o['subreddit']} | u/{o['author']} | {o['title']}")
    print(f"  URL: https://reddit.com{o['permalink']}")
    print(f"  Body Excerpt: {o['body'][:250].replace(chr(10), ' ')}")
    print()

# ---------------------------------------------------------------------
# 2. BUYER-SIDE WEEKEND FREELANCE GIGS (<20H, STRICT HIRING INTENT)
# ---------------------------------------------------------------------
print("=" * 70)
print("EXTRACTING BUYER-SIDE WEEKEND FREELANCE GIGS")
print("=" * 70)

# Filter for posts where the POSTER IS HIRING (Intent A/B)
cur.execute("""
    SELECT o.id, o.canonical_post_id, p.subreddit, p.author, p.title, p.body, p.permalink,
           o.technical_match, o.commercial_evidence, o.overall_confidence, o.action, o.cv_match, o.category_bucket
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.intent IN ('A', 'B')
      AND o.action IN ('DM_NOW', 'RESEARCH_FIRST')
      AND p.subreddit IN ('forhire', 'hiredev', 'developers_hire', 'FullStackDevelopers', 'smallbusiness', 'Entrepreneur', 'SaaS', 'NoCode')
""")
buyer_opps = cur.fetchall()
print(f"Total qualified buyer opportunities in candidate subreddits: {len(buyer_opps)}")

weekend_gigs = []
for bo in buyer_opps:
    title = bo["title"] or ""
    body = bo["body"] or ""
    full_text = f"{title}\n{body}".lower()
    
    # Exclude freelancer self-promotions
    if re.search(r"(\[|\(|\b)for\s*hire(\]|\)|\b)", title.lower()):
        continue
        
    # Check if scope is weekend / short gig (<20 hours, fixed scope, script, bug, integration)
    is_small_scope = bool(re.search(
        r"\b(small|quick|fix|bug|script|automation|webhook|endpoint|hours?|weekend|1-2 days|few days|72 hours|integration|\$50|\$100|\$150|\$200|\$250|\$300|\$400|\$500|\$1000)\b",
        full_text
    ))
    
    # Exclude long-term / full-time
    is_long_term = bool(re.search(
        r"\b(full-time|full time|40\s*hours?|40\s*hrs?|long-term full|monthly salary|year contract|equity only|unpaid)\b",
        full_text
    ))
    
    if is_small_scope and not is_long_term:
        weekend_gigs.append(dict(bo))

print(f"Total potential weekend/small freelance gigs: {len(weekend_gigs)}")

for idx, wg in enumerate(weekend_gigs[:15], 1):
    print(f"[{idx:02d}] {wg['id']} | r/{wg['subreddit']} | u/{wg['author']} | {wg['title'][:70]}")
    print(f"     Match: {wg['technical_match']} | Comm: {wg['commercial_evidence']}")
    print(f"     URL  : https://reddit.com{wg['permalink']}")
    print(f"     Body : {wg['body'][:200].replace(chr(10), ' ')}")
    print()

conn.close()
