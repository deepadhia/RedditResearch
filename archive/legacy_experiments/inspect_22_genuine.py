import json
import sqlite3
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

conn = sqlite3.connect('data/reddit_intel.db')
conn.row_factory = sqlite3.Row

with open('scratch/market_intelligence_18fields.json', encoding='utf-8') as f:
    data = json.load(f)

# Filter out [For Hire] seller ads to get the genuine commercial cases
genuine_cases = []
for d in data:
    title_lower = d['title'].lower()
    if title_lower.startswith("[for hire]") or "[for hire]" in title_lower:
        continue
    if "for hire" in title_lower and d['buyer_intent'] != 'EXPLICIT_HIRE':
        continue
    genuine_cases.append(d)

print(f"Total genuine commercial cases from 105: {len(genuine_cases)}")
tier1_genuine = [g for g in genuine_cases if g['evidence_tier'] == 'TIER_1_REPLICABLE']
print(f"Total genuine Tier-1 cases: {len(tier1_genuine)}\n")

for i, g in enumerate(tier1_genuine, 1):
    pid = g['reddit_post_id']
    sub = g['subreddit']
    auth = g['author']
    title = g['title'][:70]
    ch = g['acquisition_channel']
    pricing = g['pricing_structure']
    rec = g['recurring_revenue_amount']
    tech = ', '.join(g['tech_stack_required'][:4])
    print(f"#{i:2d}. r/{sub:15} u/{auth:18} | Ch: {ch:14} | Price: {pricing:20} | Rec: {rec:10} | Tech: {tech}")
    print(f"     Title: {title}")

conn.close()
