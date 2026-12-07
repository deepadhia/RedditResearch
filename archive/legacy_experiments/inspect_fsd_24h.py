from src.adapters.arctic_shift import ArcticShiftAdapter
from src.pipeline.classifier import OpportunityClassifier

adapter = ArcticShiftAdapter()
classifier = OpportunityClassifier()
after_ts = 1790617260

print("=== FRESH POSTS IN r/FullStackDevelopers (LAST 24H) ===")
for p in adapter.fetch_posts(subreddit="FullStackDevelopers", after=after_ts, limit=50):
    opp = classifier.classify(p)
    print(f"[{opp.get('priority_tier')}] {opp.get('id')} | Action: {opp.get('action')} | Type: {opp.get('opportunity_type')}")
    print(f"   Title: {p.get('title')}")
    print(f"   Author: {p.get('author')}")
    print(f"   Body snippet: {p.get('selftext', '')[:120].strip()}...")
    print(f"   Why: {opp.get('why_matched')}")
    print(f"   Next step: {opp.get('recommended_next_step')}")
    print("-" * 60)
