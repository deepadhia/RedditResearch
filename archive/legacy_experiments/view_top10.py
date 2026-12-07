import json
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

with open('scratch/market_evidence_top100.json', encoding='utf-8') as f:
    data = json.load(f)

for i, c in enumerate(data[:10], 1):
    d = c["details"]
    print(f"#{i} [Score: {c['score']}] r/{c['subreddit']} by u/{c['author']}")
    print(f"Title: {c['title']}")
    print(f"  • Retro   : {d.get('retro_matches')}")
    print(f"  • Acq     : {d.get('outreach_matches')}")
    print(f"  • Pricing : {d.get('pricing_matches')}")
    print(f"  • Tech    : {d.get('tech_matches')}")
    snippet = c['body'][:250].replace('\n', ' ').strip()
    print(f"  • Snippet : {snippet}...")
    print(f"  • Link    : https://reddit.com{c['permalink']}\n")
