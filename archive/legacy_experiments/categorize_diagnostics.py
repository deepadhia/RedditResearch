import json
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

with open('scratch/market_evidence_top100.json', encoding='utf-8') as f:
    data = json.load(f)

# Filter for posts that describe real customer acquisition stories or buyer pain
print(f"Total scored candidates in top 100: {len(data)}\n")

categories = {
    "agency_freelance_story": [],
    "direct_buyer_pain_or_hiring": [],
    "saas_first_customer": []
}

for c in data:
    title_lower = c["title"].lower()
    body_lower = c["body"].lower()
    full_text = f"{title_lower} {body_lower}"
    sub = c["subreddit"]
    
    if any(k in full_text for k in ["how i got", "first client", "landed my first", "closed my first", "reddit client", "client on reddit", "found clients", "first customer"]):
        if sub in ["SaaS", "micro_saas"]:
            categories["saas_first_customer"].append(c)
        else:
            categories["agency_freelance_story"].append(c)
    elif "[hiring]" in title_lower or "looking to hire" in full_text or "need someone to" in full_text:
        categories["direct_buyer_pain_or_hiring"].append(c)

print(f"Agency/Freelance Acquisition Stories: {len(categories['agency_freelance_story'])}")
print(f"SaaS First Customer Stories        : {len(categories['saas_first_customer'])}")
print(f"Direct Buyer Pain / Hiring          : {len(categories['direct_buyer_pain_or_hiring'])}")

print("\n" + "="*80)
print("SAMPLE AGENCY / FREELANCE ACQUISITION STORIES:")
print("="*80)
for i, c in enumerate(categories['agency_freelance_story'][:5], 1):
    print(f"{i}. r/{c['subreddit']} by u/{c['author']}: {c['title']}")
    print(f"   Pricing: {c['details']['pricing_matches']}")
    print(f"   Acq: {c['details']['outreach_matches']}")
    print(f"   Tech: {c['details']['tech_matches']}")
    print(f"   Snippet: {c['body'][:250].replace(chr(10), ' ')}...\n")

print("\n" + "="*80)
print("SAMPLE SAAS FIRST CUSTOMER STORIES:")
print("="*80)
for i, c in enumerate(categories['saas_first_customer'][:5], 1):
    print(f"{i}. r/{c['subreddit']} by u/{c['author']}: {c['title']}")
    print(f"   Pricing: {c['details']['pricing_matches']}")
    print(f"   Acq: {c['details']['outreach_matches']}")
    print(f"   Tech: {c['details']['tech_matches']}")
    print(f"   Snippet: {c['body'][:250].replace(chr(10), ' ')}...\n")
