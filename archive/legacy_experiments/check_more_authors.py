import urllib.request
import urllib.parse
import json
import re

def check_author(author: str):
    url = f"https://arctic-shift.photon-reddit.com/api/posts/search?author={urllib.parse.quote(author)}&limit=25"
    req = urllib.request.Request(url, headers={'User-Agent': 'RedditIntel/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            posts = data.get('data', [])
    except Exception as e:
        print(f"Error for {author}: {e}")
        return

    hiring_subs = {"forhire", "hiredev", "developers_hire", "devjobs", "FullStackDevelopers", "DevsForHire", "DeveloperJobs"}
    hiring_posts = [p for p in posts if p.get('subreddit') in hiring_subs or '[hiring]' in p.get('title', '').lower()]
    organic_posts = [p for p in posts if p not in hiring_posts]
    hiring_sub_count = len(set(p.get('subreddit') for p in hiring_posts))
    
    print(f"Author: u/{author:20} | Total: {len(posts):2} | Hiring: {len(hiring_posts):2} ({hiring_sub_count} subs) | Organic: {len(organic_posts):2}")
    if hiring_posts:
        print(f"   Latest hiring: {hiring_posts[0].get('title')[:70]}")

for a in ["overjoyed_renewal9", "FonziAI", "Time_Plum_8202", "abudotdev"]:
    check_author(a)
