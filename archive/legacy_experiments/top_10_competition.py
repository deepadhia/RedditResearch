import sqlite3
import sys
import codecs

if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())

conn = sqlite3.connect("data/reddit_intel.db")
conn.row_factory = sqlite3.Row

# 10 specific target opportunities covering both Small Weekend Gigs and High-Value Contracts
ids = [
    'opp_1wotlm7',  # $200 API concurrency (developers_hire)
    'opp_1wqkq88',  # $1000 AI Accounting (developers_hire)
    'opp_1wotk7r',  # $200 Backend Automation (hiredev)
    'opp_1whin4y',  # Developer App Collaboration (hiredev)
    'opp_1wr0hqf',  # $2500-3000 Remote SaaS Engineer (forhire)
    'opp_1wrivhh',  # $2000-3000 Remote Engineer Worldwide (FullStackDevelopers)
    'opp_1wp0945',  # $16/hr Full-Stack JS (forhire)
    'opp_1wphzrh',  # $3000 Full Stack Engineer (FullStackDevelopers)
    'opp_1wor0xs',  # SocialMate Scheduler & Stripe (developers_hire)
    'opp_1ws7ymd'   # Stripe Subscription Testing (SaaS)
]

print("=== TOP 10 TARGET OPPORTUNITIES BY COMPETITION PROFILE ===\n")
for opp_id in ids:
    r = conn.execute("""
        SELECT o.id, p.subreddit, p.author, p.title, p.permalink, o.technical_match, o.commercial_evidence, o.action
        FROM opportunities o
        JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
        WHERE o.id = ?
    """, (opp_id,)).fetchone()
    if r:
        sub = r['subreddit']
        title_lower = r['title'].lower()
        
        # Determine Competition Heuristic
        if sub in ['forhire'] or 'remote' in title_lower or '$2,000' in title_lower or '$2500' in title_lower:
            comp_level = "HIGH (Generic demand, fast response required)"
        elif sub in ['developers_hire', 'hiredev'] and any(w in title_lower for w in ['small', 'script', 'fix', '$200', 'poc', 'app']):
            comp_level = "LOW / NICHE (Specific task, weekend-feasible)"
        else:
            comp_level = "MEDIUM (Contract role, specific stack)"
            
        print(f"ID          : {r['id']} | r/{r['subreddit']}")
        print(f"Title       : {r['title']}")
        print(f"Author      : u/{r['author']}")
        print(f"Competition : {comp_level}")
        print(f"Comp/Budget : {r['commercial_evidence']}")
        print(f"URL         : https://reddit.com{r['permalink']}")
        print("-" * 65)

conn.close()
