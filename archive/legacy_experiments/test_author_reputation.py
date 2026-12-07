import urllib.request
import urllib.parse
import json
import re
from datetime import datetime, timezone

def analyze_author_reputation(author: str):
    print(f"\n==========================================")
    print(f"ANALYZING AUTHOR: u/{author}")
    print(f"==========================================")
    
    url = f"https://arctic-shift.photon-reddit.com/api/posts/search?author={urllib.parse.quote(author)}&limit=25"
    req = urllib.request.Request(url, headers={'User-Agent': 'RedditIntel/1.0'})
    
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            posts = data.get('data', [])
    except Exception as e:
        print(f"Error fetching author posts: {e}")
        return

    print(f"Total historical posts found: {len(posts)}")
    if not posts:
        return {"trust_tier": "UNKNOWN", "score": 0.5}

    hiring_subs = {"forhire", "hiredev", "developers_hire", "devjobs", "FullStackDevelopers", "DevsForHire", "DeveloperJobs", "freelance_forhire"}
    
    hiring_posts = []
    organic_posts = []
    subreddits_seen = set()
    hiring_subreddits = set()
    
    affiliate_scam_pattern = re.compile(
        r"\b(micro1|outlier\.ai|remotasks|dataannotation|alignerr|openings:\s*(\d{2,}|\b100\b)|"
        r"rent your account|extra laptop|upwork account|whatsapp|telegram|\bt\.me/|\bwa\.me/)\b",
        re.IGNORECASE
    )
    
    has_affiliate_bait = False
    
    for p in posts:
        title = p.get('title', '')
        body = p.get('selftext', '')
        sub = p.get('subreddit', '')
        subreddits_seen.add(sub)
        
        if affiliate_scam_pattern.search(f"{title}\n{body}"):
            has_affiliate_bait = True
            
        if sub in hiring_subs or re.search(r"\[hiring\]|\bhiring\b", title, re.IGNORECASE):
            hiring_posts.append(p)
            hiring_subreddits.add(sub)
        else:
            organic_posts.append(p)

    print(f"  Hiring posts count   : {len(hiring_posts)} across {len(hiring_subreddits)} subreddits")
    print(f"  Organic posts count  : {len(organic_posts)} across {len(subreddits_seen - hiring_subreddits)} subreddits")
    print(f"  Affiliate/Bait flag  : {has_affiliate_bait}")
    
    # Sybil / Cross-Subreddit Blast check:
    # If author posted 3+ hiring posts within 48h across different subreddits
    is_multi_sub_blast = len(hiring_subreddits) >= 3
    
    # Check if author was seeking money/gigs before posting hiring
    student_seeker_pattern = re.compile(r"\b(earn (?:10|15|20)k|looking for internship|need money|college student|fresher)\b", re.I)
    has_contradictory_history = any(student_seeker_pattern.search(p.get('title', '')) for p in organic_posts)
    print(f"  Contradictory seeker : {has_contradictory_history}")
    print(f"  Multi-sub blast      : {is_multi_sub_blast}")
    
    # Determine Trust Tier
    if has_affiliate_bait or (is_multi_sub_blast and has_contradictory_history):
        trust_tier = "AFFILIATE_SPAMMER"
        trust_score = 0.05
    elif is_multi_sub_blast:
        trust_tier = "RECRUITER_BLAST_BOT"
        trust_score = 0.20
    elif len(organic_posts) >= 3 and len(hiring_posts) <= 2:
        trust_tier = "VERIFIED_FOUNDER"
        trust_score = 0.95
    elif len(organic_posts) >= 1:
        trust_tier = "ORGANIC_USER"
        trust_score = 0.75
    else:
        trust_tier = "BURNOUT_OR_NEW"
        trust_score = 0.40
        
    print(f"  >> RESULT TRUST TIER : {trust_tier} (Score: {trust_score})")

analyze_author_reputation("aalooo_ka_parantha")
analyze_author_reputation("jeannen")
