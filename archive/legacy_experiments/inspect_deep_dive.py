import json
import sqlite3
import sys

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

conn = sqlite3.connect('data/reddit_intel.db')
conn.row_factory = sqlite3.Row

# Target high-signal post IDs from our dataset
target_ids = [
    "1wmm1dt", # Jaded_Phone5688 - $12k DTC pet food automation
    "1wqw44h", # La_household_systems - $1k-$2k household CTO
    "1wnw89a", # Longjumping-Touch205 - $400/mo aquaculture farm software
    "1v0p807", # No_Evidence1611 - $1k Upwork n8n gig + saturation
    "1wq4n48", # Familiar_Hope_7271 - HVAC lead automation
    "1wksq8o", # Shoddy_Branch5364 - 95-node Intent Radar
    "1uy5lj6", # sibraan_ - AI B2B prospecting agent
    "1wu8a8q", # PapadJalebi - $1,400 SaaS CS student
    "1wo4k26", # Objective-Click8371 - First paying customer Stripe
    "1wv0nyj", # nazran7 - SEO distribution tool
    "1vukelc", # ApifyEnthusiast1 - Semrush replacement
    "1wixqmr", # Agreeable_Mud_8349 - $35-$50/hr fullstack dev
    "1wqhg0b", # Groundbreaking_Ad154 - 3 examples of first customers
    "1wpqetr", # aravindcl - First customer found on Google
    "1wpsut8", # Brute125 - Unit economics of AI wrappers
]

print(f"Extracting detailed profiles for {len(target_ids)} target cases...\n")

profiles = []
for pid in target_ids:
    r = conn.execute("SELECT reddit_post_id, subreddit, author, title, body, permalink FROM raw_posts WHERE reddit_post_id=?", (pid,)).fetchone()
    if r:
        profiles.append(dict(r))

with open("scratch/deep_dive_profiles.json", "w", encoding="utf-8") as f:
    json.dump(profiles, f, indent=2)

print(f"Saved {len(profiles)} full text profiles to scratch/deep_dive_profiles.json")
for p in profiles:
    print(f"- r/{p['subreddit']}: {p['title'][:65]} by u/{p['author']} ({len(p['body'])} chars)")

conn.close()
