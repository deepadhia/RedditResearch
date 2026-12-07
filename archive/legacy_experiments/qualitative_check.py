"""Inspect authors and content of r/remotejs and r/jobbit."""
import json
import os
import sys

sys.path.insert(0, os.path.abspath("."))
from src.adapters.arctic_shift import ArcticShiftAdapter

adapter = ArcticShiftAdapter(request_delay=0.5)

print("Fetching 15 posts from r/remotejs for qualitative deep dive...")
remotejs_posts = []
for p in adapter.fetch_posts("remotejs", limit=15):
    remotejs_posts.append(p)
    if len(remotejs_posts) >= 15:
        break

print("\n--- r/remotejs Samples ---")
for p in remotejs_posts[:8]:
    print(f"Title: {p['title']}")
    print(f"Author: {p['author']} | UTC: {p['created_utc']}")
    print(f"Body: {p['body'][:200]}...")
    print("-" * 50)

print("\nFetching 15 posts from r/jobbit for qualitative deep dive...")
jobbit_posts = []
for p in adapter.fetch_posts("jobbit", limit=15):
    jobbit_posts.append(p)
    if len(jobbit_posts) >= 15:
        break

print("\n--- r/jobbit Samples ---")
for p in jobbit_posts[:8]:
    print(f"Title: {p['title']}")
    print(f"Author: {p['author']} | UTC: {p['created_utc']}")
    print(f"Body: {p['body'][:200]}...")
    print("-" * 50)
