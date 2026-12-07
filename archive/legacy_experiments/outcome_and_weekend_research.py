"""Deep Research Script: Outcome Intelligence & Weekend Freelance Opportunities
Queries the 12,126-post local database for:
1. Real outcome reports (got hired, signed offer, got client, got paid, hired through reddit)
2. Small weekend-compatible freelance gigs (<20h, fixed scope, APIs, Stripe, dashboards, fixes)
3. Channel-by-channel comparison
"""
import sqlite3
import json
import re
import sys
import codecs
from pathlib import Path
from collections import defaultdict

# Ensure UTF-8 console output
if sys.platform == "win32":
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())

DB_PATH = Path("data/reddit_intel.db")
conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row

# ---------------------------------------------------------------------
# PART 1: OUTCOME INTELLIGENCE SEARCH
# ---------------------------------------------------------------------
OUTCOME_PATTERNS = [
    r"\b(got|landed|accepted|signed|received)\s+(an?\s+)?(offer|job|internship|contract)\b",
    r"\b(got\s+hired|was\s+hired|hired\s+me|hired\s+through\s+reddit|hired\s+from\s+reddit)\b",
    r"\b(found|got|landed)\s+(a\s+)?(client|clients|work|gig)\s+(through|on|via|from)\s+reddit\b",
    r"\b(got\s+paid|received\s+payment|client\s+paid|completed\s+the\s+project)\b",
    r"\b(got\s+an?\s+interview|got\s+a\s+callback|interview\s+experience|offer\s+letter)\b",
    r"\b(reddit\s+(success\s+story|helped\s+me\s+get|freelance\s+income))\b"
]
OUTCOME_REGEX = re.compile("|".join(OUTCOME_PATTERNS), re.IGNORECASE)

print("=" * 70)
print("PART 1: SCANNING 12,126 POSTS FOR OUTCOME INTELLIGENCE")
print("=" * 70)

cur = conn.cursor()
cur.execute("SELECT id, reddit_post_id, subreddit, author, title, body, permalink, created_utc FROM raw_posts")
raw_posts = cur.fetchall()
print(f"Total raw posts loaded: {len(raw_posts)}")

outcome_candidates = []
for p in raw_posts:
    title = p["title"] or ""
    body = p["body"] or ""
    full_text = f"{title}\n{body}"
    
    matches = OUTCOME_REGEX.findall(full_text)
    if matches:
        outcome_candidates.append({
            "id": p["reddit_post_id"],
            "subreddit": p["subreddit"],
            "author": p["author"],
            "title": title,
            "body": body,
            "permalink": p["permalink"],
            "created_utc": p["created_utc"],
            "match_count": len(matches)
        })

print(f"Total raw posts matching outcome patterns: {len(outcome_candidates)}")

# Write outcome candidates to JSON for deep analysis
with open("scratch/outcome_candidates.json", "w", encoding="utf-8") as f:
    json.dump([{k: v for k, v in c.items() if k != "body"} for c in outcome_candidates], f, indent=2)

print("\nSample top outcome candidates:")
for idx, oc in enumerate(outcome_candidates[:15], 1):
    print(f"[{idx:02d}] r/{oc['subreddit']} | u/{oc['author']} | {oc['title'][:70]}")
    print(f"     URL: https://reddit.com{oc['permalink']}")

# ---------------------------------------------------------------------
# PART 2: WEEKEND FREELANCE GIGS SEARCH
# ---------------------------------------------------------------------
print("\n" + "=" * 70)
print("PART 2: SCANNING FOR WEEKEND / SMALL FREELANCE GIGS")
print("=" * 70)

WEEKEND_KEYWORDS = [
    r"\b(small\s+(project|gig|task|fix|job|script))\b",
    r"\b(quick\s+(project|task|fix|script|job))\b",
    r"\b(weekend\s+(project|work|gig))\b",
    r"\b(simple\s+(script|automation|api|integration|dashboard|scraper))\b",
    r"\b(bug\s+fix|fix\s+(a\s+)?bug|fix\s+issue|troubleshoot)\b",
    r"\b(stripe\s+(integration|issue|checkout|webhook|fix))\b",
    r"\b(api\s+(integration|script|connection|endpoint|wrapper))\b",
    r"\b(custom\s+script|automation\s+script|python\s+script|node\s+script)\b",
    r"\b(hours?\s+of\s+work|deliver\s+within\s+(24|48|72)\s*h|few\s+days|1-2\s+days)\b",
    r"\b(\$50|\$100|\$150|\$200|\$250|\$300|\$400|\$500|\$600|\$700|\$800|\$1000)\b"
]
WEEKEND_REGEX = re.compile("|".join(WEEKEND_KEYWORDS), re.IGNORECASE)

# Negative patterns for weekend work: full-time, 40h/week, months, uncompensated
EXCLUDE_WEEKEND_REGEX = re.compile(
    r"\b(full-time|full\s+time|40\s*hours?\s*/\s*week|40\s*hrs?\s*/\s*week|3\s+months|6\s+months|year\s+contract|equity\s+only|unpaid)\b",
    re.IGNORECASE
)

weekend_candidates = []
for p in raw_posts:
    title = p["title"] or ""
    body = p["body"] or ""
    full_text = f"{title}\n{body}"
    sub = p["subreddit"]
    
    # Exclude non-work subreddits or obvious full-time commitments
    if sub in ["developersIndia"]: # developersIndia has career discussions, not small freelance gigs
        continue
        
    if EXCLUDE_WEEKEND_REGEX.search(full_text):
        continue
        
    matches = WEEKEND_REGEX.findall(full_text)
    if len(matches) >= 2 or (len(matches) >= 1 and sub in ["forhire", "hiredev", "developers_hire", "FullStackDevelopers"]):
        # Check tech alignment
        has_core = any(t in full_text.lower() for t in ["node", "express", "typescript", "javascript", "react", "next.js", "nextjs", "stripe", "api", "apis", "sql", "dashboard", "database", "backend"])
        has_adj = any(t in full_text.lower() for t in ["python", "automation", "webhook", "postgres", "redis", "docker", "script"])
        
        if has_core or has_adj:
            weekend_candidates.append({
                "id": p["reddit_post_id"],
                "subreddit": sub,
                "author": p["author"],
                "title": title,
                "body": body,
                "permalink": p["permalink"],
                "created_utc": p["created_utc"],
                "has_core": has_core,
                "has_adj": has_adj,
                "match_count": len(matches)
            })

print(f"Total weekend freelance candidates found: {len(weekend_candidates)}")

# Write to JSON for inspection
with open("scratch/weekend_candidates.json", "w", encoding="utf-8") as f:
    json.dump([{k: v for k, v in c.items() if k != "body"} for c in weekend_candidates], f, indent=2)

print("\nSample top weekend freelance candidates:")
for idx, wc in enumerate(weekend_candidates[:15], 1):
    tier = "CORE" if wc["has_core"] else "ADJACENT"
    print(f"[{idx:02d}] [{tier}] r/{wc['subreddit']} | u/{wc['author']} | {wc['title'][:70]}")
    print(f"     URL: https://reddit.com{wc['permalink']}")

# ---------------------------------------------------------------------
# PART 3: SUBREDDIT CHANNEL COMPARISON
# ---------------------------------------------------------------------
print("\n" + "=" * 70)
print("PART 3: SUBREDDIT CHANNEL DISTRIBUTION")
print("=" * 70)

sub_stats = defaultdict(lambda: {"total": 0, "outcomes": 0, "weekend": 0})
for p in raw_posts:
    sub_stats[p["subreddit"]]["total"] += 1

for oc in outcome_candidates:
    sub_stats[oc["subreddit"]]["outcomes"] += 1

for wc in weekend_candidates:
    sub_stats[wc["subreddit"]]["weekend"] += 1

for sub, stats in sorted(sub_stats.items(), key=lambda x: x[1]["total"], reverse=True):
    print(f"r/{sub:22} | Total: {stats['total']:5d} | Outcome Stories: {stats['outcomes']:3d} | Weekend Gigs: {stats['weekend']:3d}")

conn.close()
