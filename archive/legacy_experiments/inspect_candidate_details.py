"""Inspect detailed samples from density analysis."""
import json

with open("scratch/density_details.json", "r", encoding="utf-8") as f:
    data = json.load(f)

for sub in ["remotejs", "jobbit", "freelance_forhire", "reactjs", "webdev"]:
    print(f"\n==================== r/{sub} ====================")
    posts = data.get(sub, [])
    print(f"Total posts: {len(posts)}")
    
    # Show first 5 general posts
    print("--- First 5 Post Titles ---")
    for p in posts[:5]:
        print(f"  [{p.get('link_flair_text') or 'NoFlair'}] {p['title']}")
        
    # Show paid relevant opportunities
    paid_rel = [p for p in posts if p.get("is_paid_relevant")]
    print(f"--- Paid Relevant ({len(paid_rel)}) ---")
    for p in paid_rel[:10]:
        print(f"  * {p['title']} (Fit: {p.get('tech_fit')}, Weekend: {p.get('weekend_suitable')}, Intent: {p.get('classifier_intent')})")
