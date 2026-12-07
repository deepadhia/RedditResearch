"""Quick test of 100 posts fetch."""
import sys
import os
from datetime import datetime, timezone
sys.path.insert(0, os.path.abspath("."))
from src.adapters.arctic_shift import ArcticShiftAdapter

adapter = ArcticShiftAdapter(request_delay=0.5)
posts = []
for p in adapter.fetch_posts("jobbit", limit=100):
    posts.append(p)
    if len(posts) >= 100:
        break

print(f"Fetched {len(posts)} posts from r/jobbit")
if posts:
    print(f"Latest: {posts[0]['title']} ({datetime.fromtimestamp(posts[0]['created_utc'], tz=timezone.utc)})")
    print(f"Oldest: {posts[-1]['title']} ({datetime.fromtimestamp(posts[-1]['created_utc'], tz=timezone.utc)})")
