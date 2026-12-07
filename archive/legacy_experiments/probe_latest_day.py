import time
import json
import urllib.request
import urllib.parse
from datetime import datetime, timezone

BASE_URL = "https://arctic-shift.photon-reddit.com"

# Check the frozen subreddits for posts created after 2026-09-28 17:41 UTC (timestamp 1790617260 approx)
subreddits = ["developers_hire", "FullStackDevelopers", "hiredev", "forhire"]
after_ts = 1790617260 # 2026-09-28 17:41 UTC approx

print(f"Querying Arctic Shift for posts after {datetime.fromtimestamp(after_ts, tz=timezone.utc)}...")

for sub in subreddits:
    url = f"{BASE_URL}/api/posts/search?subreddit={sub}&after={after_ts}&limit=25"
    req = urllib.request.Request(url, headers={"User-Agent": "RedditIntelCrawler/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            posts = data.get("data", [])
            print(f"r/{sub:20} -> {len(posts)} new posts found")
            for p in posts[:3]:
                created = datetime.fromtimestamp(p.get("created_utc", 0), tz=timezone.utc)
                print(f"   [{created}] {p.get('id')} | {p.get('title')[:60]}")
    except Exception as e:
        print(f"r/{sub:20} -> Error: {e}")
    time.sleep(1.0)
