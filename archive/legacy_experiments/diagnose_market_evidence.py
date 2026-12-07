"""Diagnostic script: scan 12,126 posts for repeatable client acquisition evidence and causal chains."""
import sqlite3
import re
import json
import sys
from pathlib import Path
from src.pipeline.filter_heuristic import HeuristicFilter

# Ensure Windows terminal doesn't crash on emoji/unicode
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

DB_PATH = Path("data/reddit_intel.db")
heuristic_filter = HeuristicFilter()

# 1. Regex patterns for causal chain elements
# Retrospective / Acquisition journey markers
RETROSPECTIVE_PATTERNS = [
    r"\bhow\s+i\s+(?:got|landed|found|closed)\s+(?:my\s+)?(?:first\s+)?(?:clients?|customers?)\b",
    r"\b(?:landed|got|closed|signed)\s+(?:my|our)\s+(?:first|1st)\s+(?:paying\s+)?(?:client|customer)\b",
    r"\bfirst\s+(?:paying\s+)?(?:client|customer)\b",
    r"\bhow\s+(?:to\s+get|i\s+get)\s+(?:clients?|customers?)\b",
    r"\b(?:found|got|landed)\s+(?:a\s+)?client\s+on\s+reddit\b",
    r"\breddit\s+client\b",
    r"\bclient\s+from\s+reddit\b",
    r"\bpaid\s+me\b",
    r"\bcharged\s+(?:them|the\s+client|\$)\b",
    r"\bmonthly\s+retainer\b",
    r"\bretainer\s+client\b",
    r"\bcase\s+study\b",
    r"\blessons?\s+from\s+(?:getting|landing)\b",
    r"\bfirst\s+\$?\d+[\d,]*\s*(?:mrr|arr|month|revenue)\b",
    r"\bzero\s+to\s+\$?\d+\b"
]
RETROSPECTIVE_REGEX = re.compile("|".join(RETROSPECTIVE_PATTERNS), re.IGNORECASE)

# Outreach & Acquisition Channel markers
OUTREACH_PATTERNS = [
    r"\bcold\s+(?:dm|email|outreach|message)\b",
    r"\bdm(?:'d|ed)?\b",
    r"\bdirect\s+message\b",
    r"\binbound\b",
    r"\boutbound\b",
    r"\bcomment(?:ed)?\s+on\s+(?:a\s+)?(?:post|thread)\b",
    r"\breplied\s+to\s+(?:a\s+)?(?:post|problem)\b",
    r"\bsent\s+(?:a\s+)?proposal\b",
    r"\bupwork\b",
    r"\bfiverr\b",
    r"\blinkedin\b",
    r"\btwitter\b",
    r"\breferral\b"
]
OUTREACH_REGEX = re.compile("|".join(OUTREACH_PATTERNS), re.IGNORECASE)

PRICING_REGEX = re.compile(
    r"(\$\s*\d+[\d,]*(?:\.\d+)?(?:\s*/\s*hr|\s*/\s*hour|\s*k|\s*/\s*mo|\s*/\s*month)?)|"
    r"(\b\d+[\d,]*\s*(?:usd|eur|gbp|inr)\b)|"
    r"(\bretainer\b|\bsetup\s*fee\b|\bmonthly\s*fee\b)",
    re.IGNORECASE
)

TECH_PATTERNS = [
    "node", "nodejs", "node.js", "typescript", "react", "reactjs", "nextjs", "next.js",
    "javascript", "postgres", "postgresql", "mysql", "sql", "api", "apis", "rest api",
    "stripe", "webhook", "webhooks", "backend", "express", "automation", "n8n", "zapier",
    "make.com", "python", "crm", "workflow", "database", "dashboard", "hubspot", "salesforce"
]
TECH_REGEX = re.compile(r"\b(" + "|".join(re.escape(t) for t in TECH_PATTERNS) + r")\b", re.IGNORECASE)

PROBLEM_PATTERNS = [
    r"\bmanual(?:ly)?\b", r"\bbottleneck\b", r"\bheadache\b", r"\btime-consuming\b",
    r"\bstruggl(?:e|ing)\b", r"\bproblem\b", r"\bfrustrat(?:ed|ing)\b", r"\bbroken\b",
    r"\bsync(?:ing)?\b", r"\bintegrat(?:e|ing|ion)\b", r"\bworkflow\b", r"\bscrap(?:e|ing)\b",
    r"\bchurn\b", r"\bpricing\b"
]
PROBLEM_REGEX = re.compile("|".join(PROBLEM_PATTERNS), re.IGNORECASE)

# Penalty / Shilling patterns
SPAM_PATTERNS = [
    r"\bdiscord\.gg\b", r"\bgumroad\.com\b", r"\bskool\.com\b", r"\bmy\s+course\b",
    r"\bjoin\s+my\s+newsletter\b", r"\bsubscribe\s+to\b", r"\byoutube\.com\b",
    r"\bcheck\s+my\s+bio\b", r"\bdropshipping\b", r"\bcrypto\b", r"\bforex\b"
]
SPAM_REGEX = re.compile("|".join(SPAM_PATTERNS), re.IGNORECASE)

def score_post(title: str, body: str, subreddit: str):
    full_text = f"{title}\n{body}"
    text_lower = full_text.lower()
    
    # Check vendor noise: If it's a seller ad "[For Hire]", suppress it
    is_seller, seller_reason = heuristic_filter.is_vendor_noise(title, body)
    if is_seller and ("for hire" in title.lower() or title.lower().startswith("[for hire]")):
        return -100.0, {"reason": f"Seller ad: {seller_reason}"}
        
    is_spam = bool(SPAM_REGEX.search(text_lower))
    
    # 1. Retrospective & Case study markers
    retro_matches = list(set(RETROSPECTIVE_REGEX.findall(text_lower)))
    # 2. Outreach & Acquisition channel markers
    outreach_matches = list(set(OUTREACH_REGEX.findall(text_lower)))
    # 3. Pricing markers
    pricing_matches = [m[0] or m[1] or m[2] for m in PRICING_REGEX.findall(full_text) if any(m)]
    pricing_matches = [p for p in pricing_matches if p and not re.search(r"^\$\s*0", p.strip())]
    # 4. Tech markers
    tech_matches = list(set(TECH_REGEX.findall(text_lower)))
    # 5. Problem markers
    prob_matches = list(set(PROBLEM_REGEX.findall(text_lower)))
    
    # Score calculation
    score = 0.0
    signals = []
    
    # Retrospective case studies are the #1 gold standard
    if retro_matches:
        score += 40.0 + min(len(retro_matches) * 10, 30)
        signals.append(f"Retrospective / Journey: {', '.join(retro_matches[:3])}")
        
    if outreach_matches:
        score += 25.0 + min(len(outreach_matches) * 5, 15)
        signals.append(f"Outreach Channel: {', '.join(outreach_matches[:3])}")
        
    if pricing_matches:
        score += 20.0 + min(len(pricing_matches) * 5, 15)
        signals.append(f"Pricing: {', '.join(pricing_matches[:3])}")
        
    if tech_matches:
        score += 15.0 + min(len(tech_matches) * 3, 15)
        signals.append(f"Tech: {', '.join(tech_matches[:4])}")
        
    if prob_matches:
        score += 10.0
        signals.append(f"Problem: {', '.join(prob_matches[:3])}")
        
    # Bonus for full causal chain
    has_full_chain = bool(retro_matches and outreach_matches and pricing_matches and tech_matches)
    if has_full_chain:
        score += 35.0
        signals.append("FULL CAUSAL CHAIN (Retrospective + Outreach + Pricing + Tech)")
        
    # Subreddit relevance boost
    if subreddit in ["smallbusiness", "Entrepreneur", "sweatystartup"]:
        score += 10.0
    elif subreddit in ["n8n", "nocode", "zapier"]:
        score += 10.0
    elif subreddit in ["SaaS"]:
        score += 5.0
        
    if is_spam:
        score -= 40.0
        signals.append("SPAM / COURSE / PROMO PENALTY")
        
    return score, {
        "retro_matches": retro_matches,
        "outreach_matches": outreach_matches,
        "pricing_matches": pricing_matches[:5],
        "tech_matches": tech_matches,
        "prob_matches": prob_matches,
        "has_full_chain": has_full_chain,
        "is_spam": is_spam,
        "signals": signals
    }

def main():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    
    c.execute("SELECT reddit_post_id, subreddit, author, title, body, score, num_comments, permalink, created_utc FROM raw_posts")
    rows = c.fetchall()
    print(f"Scanning {len(rows)} raw posts from {DB_PATH} for causal acquisition evidence...")
    
    candidates = []
    for r in rows:
        title = r["title"] or ""
        body = r["body"] or ""
        sub = r["subreddit"] or ""
        
        if body in ["[removed]", "[deleted]"]:
            continue
            
        score, details = score_post(title, body, sub)
        # Only retain positive candidates with either a retrospective or both outreach + pricing
        if score >= 50.0 and (details.get("retro_matches") or (details.get("outreach_matches") and details.get("pricing_matches"))):
            candidates.append({
                "reddit_post_id": r["reddit_post_id"],
                "subreddit": sub,
                "author": r["author"],
                "title": title,
                "body": body,
                "score": score,
                "reddit_score": r["score"],
                "num_comments": r["num_comments"],
                "permalink": r["permalink"],
                "created_utc": r["created_utc"],
                "details": details
            })
            
    candidates.sort(key=lambda x: x["score"], reverse=True)
    print(f"Identified {len(candidates)} high-evidence acquisition candidates (Score >= 50.0)")
    
    # Save top 100 to scratch JSON
    out_path = Path("scratch/market_evidence_top100.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(candidates[:100], f, indent=2)
    print(f"Saved top 100 candidates to {out_path}\n")
    
    # Print the top 20 cases with structured fields
    print("="*90)
    print(f"{'TOP 20 VERIFIABLE ACQUISITION & MARKET CASE STUDIES IN CORPUS':^90}")
    print("="*90)
    
    for i, c_item in enumerate(candidates[:20], 1):
        d = c_item["details"]
        chain_tag = " ★ [FULL CAUSAL CHAIN]" if d["has_full_chain"] else ""
        print(f"\n#{i} [Score: {c_item['score']:.1f}]{chain_tag} r/{c_item['subreddit']} by u/{c_item['author']} (Upvotes: {c_item['reddit_score']}, Comments: {c_item['num_comments']})")
        print(f"Title: {c_item['title'][:100]}")
        print(f"  • Retrospective : {', '.join(d['retro_matches']) if d['retro_matches'] else 'None'}")
        print(f"  • Acquisition   : {', '.join(d['outreach_matches']) if d['outreach_matches'] else 'None'}")
        print(f"  • Pricing Proof : {', '.join(d['pricing_matches']) if d['pricing_matches'] else 'None'}")
        print(f"  • Tech Stack    : {', '.join(d['tech_matches']) if d['tech_matches'] else 'None'}")
        # Clean snippet for safe printing
        snippet = c_item['body'][:300].replace('\n', ' ').strip()
        print(f"  • Snippet       : {snippet}...")
        print(f"  • Link          : https://reddit.com{c_item['permalink']}")

if __name__ == "__main__":
    main()
