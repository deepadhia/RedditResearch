"""Probe the 6 candidate subreddits using ArcticShiftAdapter."""
import sys
import os
import json
from datetime import datetime, timezone

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath("."))

from src.adapters.arctic_shift import ArcticShiftAdapter

def probe():
    adapter = ArcticShiftAdapter(request_delay=1.0)
    candidates = ["reactjs", "node", "webdev", "remotejs", "jobbit", "freelance_forhire"]
    
    results = {}
    for sub in candidates:
        print(f"Probing r/{sub}...")
        # Fetch up to 100 posts (1 page)
        posts = list(adapter.fetch_posts(subreddit=sub, limit=100))
        count = len(posts)
        if count > 0:
            oldest = datetime.fromtimestamp(posts[-1]["created_utc"], tz=timezone.utc).strftime("%Y-%m-%d")
            newest = datetime.fromtimestamp(posts[0]["created_utc"], tz=timezone.utc).strftime("%Y-%m-%d")
            results[sub] = {
                "sample_count": count,
                "newest": newest,
                "oldest": oldest,
                "sample_titles": [p["title"][:80] for p in posts[:5]]
            }
            print(f"  Found {count} posts ({newest} to {oldest})")
        else:
            results[sub] = {"sample_count": 0, "error": "No posts returned"}
            print(f"  No posts returned for r/{sub}")

    with open("scratch/probe_results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

if __name__ == "__main__":
    probe()
