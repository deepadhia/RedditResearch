import time
import json
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from src.adapters.arctic_shift import ArcticShiftAdapter
from src.pipeline.classifier import OpportunityClassifier

BASE_URL = "https://arctic-shift.photon-reddit.com"
adapter = ArcticShiftAdapter()
classifier = OpportunityClassifier()

subreddits = ["developers_hire", "FullStackDevelopers", "hiredev", "forhire"]
after_ts = 1790617260 # 2026-09-28 17:41:00 UTC

print(f"Fetching live posts from Arctic Shift published in the last 24h (since {datetime.fromtimestamp(after_ts, tz=timezone.utc)})...")

total_fetched = 0
results = []

for sub in subreddits:
    count = 0
    # Fetch posts using adapter
    for post in adapter.fetch_posts(subreddit=sub, after=after_ts, limit=100):
        total_fetched += 1
        count += 1
        # Classify in memory
        opp = classifier.classify(post)
        results.append((post, opp))
    print(f"r/{sub:22} -> {count} posts fetched & classified")

print(f"\nTotal live posts evaluated: {total_fetched}")

# Breakdown by priority and action
tier_counts = {}
action_counts = {}
for post, opp in results:
    tier = opp.get("priority_tier", "P4")
    act = opp.get("action", "IGNORE")
    tier_counts[tier] = tier_counts.get(tier, 0) + 1
    action_counts[act] = action_counts.get(act, 0) + 1

print(f"Tier Breakdown: {tier_counts}")
print(f"Action Breakdown: {action_counts}")

print("\n=== TOP ACTIONABLE CANDIDATES (DM_NOW, RESEARCH_FIRST, or P1/P2/P3) ===")
high_signal = [
    (p, o) for p, o in results 
    if o.get("action") in ("DM_NOW", "RESEARCH_FIRST") or o.get("priority_tier") in ("P1", "P2", "P3")
]

if not high_signal:
    print("No high-signal candidates found in the last 24 hours.")
else:
    for p, o in high_signal:
        created = datetime.fromtimestamp(p.get("created_utc", 0), tz=timezone.utc).strftime('%Y-%m-%d %H:%M')
        title = p.get('title', '')[:55].encode('ascii', errors='replace').decode('ascii')
        print(f"[{o.get('priority_tier')}] {o.get('id')} | Action: {o.get('action'):14} | Comp: {o.get('competition_level'):15} | Comm: {p.get('num_comments', 0):2} | r/{p.get('subreddit'):20} | {created} | {title}")
        print(f"   Why: {o.get('why_matched')}")
        print(f"   Next: {o.get('recommended_next_step')}")
        print(f"   Angle: {o.get('differentiation_angle')}")
        print("-" * 80)
