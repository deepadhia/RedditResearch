from src.adapters.arctic_shift import ArcticShiftAdapter
from src.pipeline.classifier import OpportunityClassifier
import json

adapter = ArcticShiftAdapter()
classifier = OpportunityClassifier()

# Fetch specific posts
for pid in ["1wtb7c7", "1wt9tb6", "1wt66fc"]:
    # Query Arctic Shift
    posts = list(adapter.fetch_posts(subreddit="FullStackDevelopers" if pid != "1wt66fc" else "developers_hire", limit=100))
    target = next((p for p in posts if p.get("reddit_post_id") == pid or p.get("id") == pid), None)
    if target:
        opp = classifier.classify(target)
        print(f"=== POST: {pid} ===")
        print(f"Title: {target.get('title')}")
        print(f"Author: {target.get('author')}")
        print(f"Body: {target.get('body', target.get('selftext', ''))[:200]}...")
        print(f"Tier: {opp.get('priority_tier')}")
        print(f"Action: {opp.get('action')}")
        print(f"CV Match: {opp.get('cv_match')}")
        print(f"Tech Fit: {opp.get('technical_fit')}")
        print(f"Comm Signal: {opp.get('commercial_signal')}")
        print(f"Delivery: {opp.get('delivery_fit')}")
        print(f"Comp Level: {opp.get('competition_level')}")
        print(f"Why: {opp.get('why_matched')}")
        print(f"Next: {opp.get('recommended_next_step')}")
        print(f"Observed facts: {opp.get('observed_facts')}")
        print()
