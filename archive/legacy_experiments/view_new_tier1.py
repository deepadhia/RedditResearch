import json
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

with open('scratch/market_intelligence_18fields.json', encoding='utf-8') as f:
    data = json.load(f)

new_subs = [d for d in data if d['subreddit'] in ['automation', 'micro_saas', 'freelance', 'n8n'] and d['evidence_tier'] == 'TIER_1_REPLICABLE']
print(f"Total Tier 1 Replicable Cases in new subreddits: {len(new_subs)}\n")

for i, c in enumerate(new_subs[:10], 1):
    print(f"#{i} [Score: {c['replicability_score']}] r/{c['subreddit']} by u/{c['author']}")
    print(f"Title: {c['title']}")
    print(f"  • Channel : {c['acquisition_channel']} | Method: {c['first_client_method']}")
    print(f"  • Pricing : {c['pricing_structure']} | Recurring: {c['recurring_revenue_amount']}")
    print(f"  • Tech    : {', '.join(c['tech_stack_required'])}")
    print(f"  • Intent  : {c['buyer_intent']} | Geo: {c['geography']}")
    print(f"  • Preview : {c['body_preview'][:250]}...")
    print(f"  • Link    : https://reddit.com{c['permalink']}\n")
