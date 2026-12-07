"""Empirical Opportunity Density Analysis for Candidate Subreddits.

Samples 100 posts from each candidate subreddit (+ control) via Arctic Shift,
evaluating:
1. Hiring posts (client seeking dev vs freelancer [For Hire] vs tech discussion)
2. Paid freelance (contract/gig vs full-time career vs unpaid/equity)
3. Node/React/TS tech stack relevance
4. Recency & posting velocity
5. Weekend suitability
6. Density: Paid Relevant Node/React Opportunities / Total Posts
"""
import sys
import os
import re
import json
from datetime import datetime, timezone
from typing import Dict, Any, List

sys.path.insert(0, os.path.abspath("."))
from src.adapters.arctic_shift import ArcticShiftAdapter
from src.pipeline.classifier import OpportunityClassifier
from src.pipeline.filter_heuristic import HeuristicFilter

# Regex for hiring detection
HIRING_TAG_REGEX = re.compile(r"\[hiring\]|\bhiring\b|\blooking to hire\b|\bneed a developer\b|\blooking for a developer\b|\bwe are hiring\b|\bseeking a developer\b|\bjob opening\b", re.IGNORECASE)
FOR_HIRE_TAG_REGEX = re.compile(r"\[for hire\]|\[forhire\]|\bfor hire\b|\bi am a developer\b|\bavailable for hire\b|\bhire me\b|\bportfolio\b", re.IGNORECASE)

# Tech terms
NODE_REACT_TERMS = [
    "react", "reactjs", "react.js", "nextjs", "next.js", "node", "nodejs", "node.js",
    "express", "expressjs", "typescript", "javascript", "fullstack", "full stack",
    "frontend", "front end", "backend", "back end", "rest api", "api", "apis"
]

OUT_OF_SCOPE_TERMS = [
    "flutter", "dart", "swift", "kotlin", "ios", "android", "wordpress", "shopify",
    "php", "laravel", "c#", ".net", "java", "spring", "c++", "rust", "embedded",
    "video editor", "graphic design", "appointment setter", "cold call", "virtual assistant"
]

# Weekend terms
WEEKEND_TERMS = [
    "quick", "small task", "small project", "bug fix", "script", "integration",
    "few hours", "weekend", "1-2 days", "2-3 days", "simple api", "webhook"
]

LONG_TERM_TERMS = [
    "full-time", "full time", "w2", "annual salary", "40 hours/week", "40 hrs/week",
    "long term", "long-term", "6+ months", "12+ months", "permanent"
]

def analyze_post(post: Dict[str, Any], classifier: OpportunityClassifier, heuristic: HeuristicFilter) -> Dict[str, Any]:
    title = post.get("title", "")
    body = post.get("body", "")
    full_text = f"{title}\n{body}".lower()
    flair = (post.get("link_flair_text") or "").lower()

    # 1. Determine if Hiring Post
    # Is it [For Hire] / freelancer promo?
    is_for_hire = bool(FOR_HIRE_TAG_REGEX.search(title)) or "for hire" in flair
    # Is it vendor/promotional noise?
    is_vendor, vendor_reason = heuristic.is_vendor_noise(title, body)
    
    is_hiring = False
    hiring_reason = ""
    if not is_for_hire and not is_vendor:
        if bool(HIRING_TAG_REGEX.search(title)) or "hiring" in flair or "job" in flair:
            is_hiring = True
            hiring_reason = "Explicit hiring tag or flair"
        elif any(phrase in full_text for phrase in ["looking to hire", "need a developer", "we are looking for a", "seeking a react", "seeking a node", "job opportunity"]):
            is_hiring = True
            hiring_reason = "Hiring phrasing in text"

    # 2. Check Compensation / Paid signal
    has_budget = bool(classifier.BUDGET_REGEX.search(full_text))
    is_unpaid = any(w in full_text for w in ["unpaid", "revshare", "rev-share", "revenue share", "equity only", "equity-only", "volunteer"])

    # 3. Check Employment Type: Freelance vs Full-time
    is_long_term = any(term in full_text for term in LONG_TERM_TERMS)
    is_freelance = any(term in full_text for term in ["freelance", "contract", "contractor", "gig", "project-based", "bounty", "task", "hourly", "$/hr"]) or not is_long_term

    # 4. Tech stack fit
    has_node_react = any(term in full_text for term in NODE_REACT_TERMS)
    has_out_of_scope = any(term in full_text for term in OUT_OF_SCOPE_TERMS)
    
    # Precise tech assessment
    tech_fit = "NONE"
    if has_node_react:
        if "react" in full_text or "next" in full_text or "node" in full_text or "typescript" in full_text:
            tech_fit = "CORE_NODE_REACT"
        else:
            tech_fit = "GENERAL_WEB"

    # 5. Weekend suitability
    weekend_suitable = False
    if is_hiring and not is_long_term and not is_unpaid:
        if any(term in full_text for term in WEEKEND_TERMS):
            weekend_suitable = True
        elif has_budget and any(w in full_text for w in ["$50", "$100", "$150", "$200", "$250", "$300", "$400", "$500"]):
            # Small dollar budget typically implies small scope
            weekend_suitable = True

    # 6. Overall classifier run
    classified = classifier.classify(post)
    intent = classified.get("intent")
    cv_match = classified.get("cv_match")
    opp_type = classified.get("opportunity_type")
    weekend_fit = classified.get("weekend_fit")

    is_paid_relevant = (is_hiring and not is_unpaid and tech_fit in ["CORE_NODE_REACT", "GENERAL_WEB"] and (is_freelance or opp_type in ["FIXED_SCOPE_FREELANCE", "SMALL_GIG", "CONTRACT"]))

    return {
        "reddit_post_id": post["reddit_post_id"],
        "title": title,
        "author": post.get("author"),
        "created_utc": post.get("created_utc"),
        "link_flair_text": post.get("link_flair_text"),
        "is_hiring": is_hiring,
        "hiring_reason": hiring_reason,
        "is_for_hire": is_for_hire,
        "is_vendor": is_vendor,
        "has_budget": has_budget,
        "is_unpaid": is_unpaid,
        "is_freelance": is_freelance,
        "is_long_term": is_long_term,
        "tech_fit": tech_fit,
        "weekend_suitable": weekend_suitable,
        "is_paid_relevant": is_paid_relevant,
        "classifier_intent": intent,
        "classifier_cv_match": cv_match,
        "classifier_opp_type": opp_type,
        "classifier_weekend_fit": weekend_fit
    }

def main():
    adapter = ArcticShiftAdapter(request_delay=0.6)
    classifier = OpportunityClassifier()
    heuristic = HeuristicFilter()

    targets = [
        "reactjs",
        "node",
        "webdev",
        "remotejs",
        "jobbit",
        "freelance_forhire",
        "developers_hire" # Baseline control
    ]

    summary_table = []
    detailed_results = {}

    for sub in targets:
        print(f"\n=======================================================")
        print(f"Sampling 100 posts from r/{sub}...")
        posts = []
        try:
            for p in adapter.fetch_posts(subreddit=sub, limit=100):
                posts.append(p)
                if len(posts) >= 100:
                    break
        except Exception as e:
            print(f"Error fetching from r/{sub}: {e}")

        total_posts = len(posts)
        if total_posts == 0:
            print(f"  WARNING: 0 posts returned for r/{sub}!")
            summary_table.append({
                "subreddit": sub,
                "total": 0,
                "hiring_posts": 0,
                "paid_freelance": 0,
                "node_react_hiring": 0,
                "recency_span_days": 0,
                "weekend_suitable": 0,
                "paid_relevant": 0,
                "target_density_pct": 0.0
            })
            continue

        newest_ts = posts[0]["created_utc"]
        oldest_ts = posts[-1]["created_utc"]
        span_days = max(round((newest_ts - oldest_ts) / 86400, 1), 0.1)
        newest_date = datetime.fromtimestamp(newest_ts, tz=timezone.utc).strftime("%Y-%m-%d")
        oldest_date = datetime.fromtimestamp(oldest_ts, tz=timezone.utc).strftime("%Y-%m-%d")

        evaluated = [analyze_post(p, classifier, heuristic) for p in posts]
        detailed_results[sub] = evaluated

        hiring_count = sum(1 for e in evaluated if e["is_hiring"])
        paid_freelance_count = sum(1 for e in evaluated if e["is_hiring"] and not e["is_unpaid"] and e["is_freelance"])
        node_react_hiring_count = sum(1 for e in evaluated if e["is_hiring"] and e["tech_fit"] == "CORE_NODE_REACT")
        weekend_count = sum(1 for e in evaluated if e["weekend_suitable"])
        paid_relevant_count = sum(1 for e in evaluated if e["is_paid_relevant"])
        
        density_pct = round((paid_relevant_count / total_posts) * 100, 1)

        print(f"  Total Sampled: {total_posts} posts")
        print(f"  Recency: {oldest_date} to {newest_date} ({span_days} days)")
        print(f"  Hiring Posts: {hiring_count} ({hiring_count/total_posts*100:.1f}%)")
        print(f"  Paid Freelance: {paid_freelance_count} ({paid_freelance_count/total_posts*100:.1f}%)")
        print(f"  Node/React Hiring: {node_react_hiring_count} ({node_react_hiring_count/total_posts*100:.1f}%)")
        print(f"  Weekend-Suitable: {weekend_count} ({weekend_count/total_posts*100:.1f}%)")
        print(f"  Paid Relevant Opportunities: {paid_relevant_count} ({density_pct}%)")

        summary_table.append({
            "subreddit": sub,
            "total": total_posts,
            "hiring_posts": hiring_count,
            "paid_freelance": paid_freelance_count,
            "node_react_hiring": node_react_hiring_count,
            "recency_span_days": span_days,
            "newest_date": newest_date,
            "oldest_date": oldest_date,
            "weekend_suitable": weekend_count,
            "paid_relevant": paid_relevant_count,
            "target_density_pct": density_pct
        })

    with open("scratch/density_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary_table, f, indent=2)

    with open("scratch/density_details.json", "w", encoding="utf-8") as f:
        json.dump(detailed_results, f, indent=2)

    print("\n\n================ FINAL COMPARATIVE MATRIX ================")
    print(f"{'Subreddit':<20} | {'Total':<6} | {'Hiring':<7} | {'Paid Freelance':<15} | {'Node/React':<11} | {'Span (Days)':<12} | {'Weekend':<8} | {'Paid Relevant':<14} | {'Density %':<9}")
    print("-" * 115)
    for row in summary_table:
        print(f"r/{row['subreddit']:<18} | {row['total']:<6} | {row['hiring_posts']:<7} | {row['paid_freelance']:<15} | {row['node_react_hiring']:<11} | {row['recency_span_days']:<12} | {row['weekend_suitable']:<8} | {row['paid_relevant']:<14} | {row['target_density_pct']:<8}%")

if __name__ == "__main__":
    main()
