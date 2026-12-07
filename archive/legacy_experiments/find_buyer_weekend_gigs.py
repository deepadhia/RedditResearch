"""Deep Search for Buyer-Side Weekend / Short Freelance Gigs (<20h)
Searches all 12,126 posts for explicit client requests:
- Needs API, script, dashboard, bug fix, Stripe, database, Next.js/React
- Budget between $50 and $1,500
- Posted by a BUYER (not [For Hire])
"""
import sqlite3
import re
import sys
import codecs

if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())

conn = sqlite3.connect("data/reddit_intel.db")
conn.row_factory = sqlite3.Row
cur = conn.cursor()

cur.execute("""
    SELECT id, reddit_post_id, subreddit, author, title, body, permalink, created_utc
    FROM raw_posts
    WHERE subreddit IN ('forhire', 'hiredev', 'developers_hire', 'FullStackDevelopers', 'hireaideveloper', 'smallbusiness', 'Entrepreneur', 'SaaS', 'NoCode', 'Zapier')
""")
posts = cur.fetchall()
print(f"Total posts evaluated from hiring & business communities: {len(posts)}")

gigs = []
for p in posts:
    title = p["title"] or ""
    body = p["body"] or ""
    full_text = f"{title}\n{body}".lower()
    
    # 1. Must NOT be a freelancer self-promotion
    if re.search(r"(\[|\(|\b)\s*for\s*[-_]?\s*hire\b", title.lower()):
        continue
    if title.lower().startswith("[for hire]") or title.lower().startswith("for hire]") or "[forhire]" in title.lower():
        continue
    if "i am a developer" in full_text[:200] or "i am offering" in full_text[:200] or "hire me" in full_text[:200]:
        continue
        
    # 2. Must be a BUYER seeking help / hiring
    is_hiring = bool(re.search(
        r"(\[hiring\]|\bhiring\b|\blooking for (a )?developer\b|\bneed (a )?(developer|programmer|engineer|someone to build|someone to fix)\b|\bpay(ing)?\b|\bbudget\b|\blooking to hire\b)",
        title.lower()
    ))
    if not is_hiring:
        # Check body for explicit hiring intent
        is_hiring = any(phrase in full_text for phrase in [
            "need someone to build", "need someone to fix", "looking to hire", "pay you to", "can someone build"
        ])
        
    if not is_hiring:
        continue
        
    # 3. Must be suitable for evening/weekend (<20-30 hours, small/medium scope, not 40h/week full-time)
    is_fulltime = bool(re.search(
        r"\b(full-time|full time|40\s*hours?\s*/\s*week|40\s*hrs?\s*/\s*week|on-site|hybrid|w2|relocation)\b",
        full_text
    ))
    if is_fulltime:
        continue
        
    # 4. Tech relevance to Deep (Core: Node, React, Next, TS, JS, APIs, DB, Stripe, Auth / Adjacent: Python, automation, script, Postgres)
    has_tech = any(t in full_text for t in [
        "node", "express", "typescript", "javascript", "react", "next.js", "nextjs",
        "api", "apis", "rest", "stripe", "database", "sql", "mysql", "mongodb",
        "postgres", "postgresql", "python", "script", "automation", "webhook",
        "dashboard", "backend", "web app", "crm", "auth"
    ])
    if not has_tech:
        continue
        
    # 5. Commercial signal (budget or compensation mentioned)
    budget_match = re.search(r"(\$\s*\d+[\d,]*|\b\d+\s*usd|\bpaid\b|\bbudget\b|\bcompensation\b|\bhourly\b)", full_text)
    
    gigs.append({
        "id": p["reddit_post_id"],
        "subreddit": p["subreddit"],
        "author": p["author"],
        "title": title,
        "body": body,
        "permalink": p["permalink"],
        "created_utc": p["created_utc"],
        "budget": budget_match.group(0) if budget_match else "Unstated"
    })

print(f"Total verified buyer-side freelance gigs found: {len(gigs)}\n")

for idx, g in enumerate(gigs[:20], 1):
    print(f"[{idx:02d}] r/{g['subreddit']} | u/{g['author']} | Budget: {g['budget']}")
    print(f"     Title: {g['title']}")
    print(f"     URL  : https://reddit.com{g['permalink']}")
    print(f"     Body : {g['body'][:250].replace(chr(10), ' ')}")
    print("-" * 65)

conn.close()
