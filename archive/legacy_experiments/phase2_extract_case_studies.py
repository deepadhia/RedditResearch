"""Phase 2: 18-field empirical market intelligence extractor.
Strict rules:
1. Do NOT assume or invent acquisition channel. If not explicitly stated, acquisition_channel = 'UNKNOWN'.
2. Do NOT assume first client method. If not explicitly stated, first_client_method = 'UNKNOWN'.
3. Distinguish revenue_claim (top-line claim) from pricing_structure (unit economics / setup + retainer).
"""
import sqlite3
import re
import json
import sys
from pathlib import Path
from typing import Dict, Any, List, Optional

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

DB_PATH = Path("data/reddit_intel.db")

# Core CV vs Adjacent vs Out of Scope
CORE_CV_TECH = ["node", "nodejs", "node.js", "typescript", "react", "reactjs", "nextjs", "next.js", "express", "sql", "mysql", "postgres", "postgresql", "stripe", "jwt", "oauth", "api", "apis", "rest api", "backend"]
ADJACENT_TECH = ["n8n", "zapier", "make.com", "python", "webhook", "webhooks", "automation", "workflow", "crm", "hubspot", "salesforce", "supabase", "ollama", "claude", "notion", "google sheets", "docker", "redis"]
OUT_OF_SCOPE = ["flutter", "dart", "swift", "kotlin", "ios", "android", "blender", "unity", "graphic design"]

# Channel Regex - only trigger on explicit evidence
CHANNEL_PATTERNS = {
    "LINKEDIN": re.compile(r"\b(?:on\s+linkedin|via\s+linkedin|linkedin\s+(?:dm|post|message|outreach))\b", re.IGNORECASE),
    "REDDIT_COMMENT": re.compile(r"\b(?:replied\s+to\s+(?:their|a)\s+(?:reddit\s+)?post|commented\s+on\s+(?:their|a)\s+(?:reddit\s+)?post|reddit\s+thread|on\s+this\s+sub(?:reddit)?)\b", re.IGNORECASE),
    "REDDIT_DM": re.compile(r"\b(?:dm'?d\s+(?:me|them)\s+on\s+reddit|reddit\s+dm|client\s+on\s+reddit|found\s+(?:them|client)\s+on\s+reddit|reached\s+out\s+on\s+reddit)\b", re.IGNORECASE),
    "COLD_EMAIL": re.compile(r"\b(?:cold\s+email(?:ed|s|ing)?|sent\s+(?:cold\s+)?emails?)\b", re.IGNORECASE),
    "UPWORK_FIVERR": re.compile(r"\b(?:upwork|fiverr|freelancer\.com)\b", re.IGNORECASE),
    "TWITTER_X": re.compile(r"\b(?:on\s+twitter|via\s+twitter|on\s+x|tweeted|twitter\s+dm)\b", re.IGNORECASE),
    "INBOUND_ORGANIC": re.compile(r"\b(?:found\s+(?:us|me)\s+on\s+google|organic|searched\s+for|inbound\s+lead|website\s+signup)\b", re.IGNORECASE),
    "REFERRAL": re.compile(r"\b(?:referral|referred\s+by|word\s+of\s+mouth|past\s+coworker|friend)\b", re.IGNORECASE),
}

FIRST_CLIENT_PATTERNS = [
    (r"\b(?:venting|complaining|frustrated)\s+about\s+(.*?)\b(?:so\s+i|i\s+reached|i\s+messaged)\b", "Direct consultative DM to public pain/vent"),
    (r"\b(?:discovery\s+call|jumped\s+on\s+a\s+call|15\s+minute\s+call|zoom\s+call)\b", "Free audit / discovery call diagnostic"),
    (r"\b(?:free\s+audit|built\s+a\s+free|for\s+free\s+first|proof\s+of\s+concept)\b", "Free proof of concept / diagnostic audit"),
    (r"\b(?:loom\s+video|teardown|audit\s+video)\b", "Async video teardown / Loom audit"),
    (r"\b(?:answered|helped\s+them\s+with|fixed\s+their)\s+(.*?)\s+(?:and\s+then|then\s+offered|turned\s+into)\b", "Public troubleshooting assistance converted to paid scope")
]

PRICING_DETECTOR = re.compile(
    r"(\$\s*\d+[\d,]*(?:\.\d+)?(?:\s*/\s*hr|\s*/\s*hour|\s*k|\s*/\s*mo|\s*/\s*month)?)|"
    r"(\b\d+[\d,]*\s*(?:usd|eur|gbp|inr)\b)|"
    r"(\bretainer\b|\bsetup\s*fee\b|\bmonthly\s*fee\b|\bhourly\s*rate\b)",
    re.IGNORECASE
)

RECURRING_DETECTOR = re.compile(
    r"(\$\s*\d+[\d,]*(?:\s*/\s*mo|\s*/\s*month|\s*pm|\s*monthly))|"
    r"(\bretainer\s*(?:of\s*)?\$?\s*\d+[\d,]*\b)|"
    r"(\b\$\s*\d+[\d,]*\s*/\s*mo\s*retainer\b)",
    re.IGNORECASE
)

def extract_case_study(post: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    title = post.get("title", "")
    body = post.get("body", "")
    full_text = f"{title}\n{body}"
    text_lower = full_text.lower()
    sub = post.get("subreddit", "")

    # Quick skip if deleted / removed
    if body in ["[removed]", "[deleted]"] and len(title) < 50:
        return None

    # 1. Check for Acquisition Channel (Strict - No guessing!)
    detected_channel = "UNKNOWN"
    for ch_name, ch_regex in CHANNEL_PATTERNS.items():
        if ch_regex.search(full_text):
            detected_channel = ch_name
            break

    # 2. Check for First Client Method (Strict - No guessing!)
    detected_method = "UNKNOWN"
    for pat, label in FIRST_CLIENT_PATTERNS:
        if re.search(pat, text_lower):
            detected_method = label
            break

    # 3. Check for Pricing Evidence
    pricing_matches = [m[0] or m[1] or m[2] for m in PRICING_DETECTOR.findall(full_text) if any(m)]
    pricing_matches = [p.strip() for p in pricing_matches if p and not re.search(r"^\$\s*0", p.strip())]

    # 4. Check for Recurring Revenue
    recurring_matches = [m[0] or m[1] or m[2] for m in RECURRING_DETECTOR.findall(full_text) if any(m)]
    recurring_rev = recurring_matches[0].strip() if recurring_matches else "NONE" if pricing_matches else "UNKNOWN"

    # 5. Check Tech Stack & Skill Match
    matched_core = [t for t in CORE_CV_TECH if re.search(r"\b" + re.escape(t) + r"\b", text_lower)]
    matched_adj = [t for t in ADJACENT_TECH if re.search(r"\b" + re.escape(t) + r"\b", text_lower)]
    matched_out = [t for t in OUT_OF_SCOPE if re.search(r"\b" + re.escape(t) + r"\b", text_lower)]

    if matched_out and not matched_core:
        skill_match = "OUT_OF_SCOPE"
    elif matched_core:
        skill_match = "CORE_CV"
    elif matched_adj:
        skill_match = "ADJACENT"
    else:
        skill_match = "GENERAL_SOFTWARE"

    # 6. Intent classification
    is_buyer_hiring = bool(re.search(r"\[hiring\]|\bhiring\b|looking\s+to\s+hire|need\s+someone\s+to\s+build|pay\s+you\s+to", title.lower()))
    is_retrospective = bool(re.search(r"how\s+i\s+(?:got|landed|closed)|first\s+(?:paying\s+)?(?:client|customer)|my\s+first\s+\$|case\s+study|lessons\s+from", text_lower))
    is_pain = bool(re.search(r"struggl(?:e|ing)|headache|bottleneck|frustrat(?:ed|ing)|manual\s+work|bleed(?:ing)?", text_lower))

    if is_buyer_hiring:
        buyer_intent = "EXPLICIT_HIRE"
    elif is_retrospective:
        buyer_intent = "RETROSPECTIVE_SUCCESS"
    elif is_pain:
        buyer_intent = "VENTING_PAIN"
    else:
        buyer_intent = "DISCUSSION"

    # Only continue if it's an actionable post (has buyer intent or retrospective, AND has pricing or tech or channel)
    if buyer_intent == "DISCUSSION" and not pricing_matches:
        return None

    # 7. Proof Quality & Evidence Tier
    has_specific_numbers = len(pricing_matches) >= 1
    has_operational_details = len(body) > 400 and ("failed" in text_lower or "setup" in text_lower or "api" in text_lower or "workflow" in text_lower)
    has_channel_proof = detected_channel != "UNKNOWN"

    if has_specific_numbers and has_operational_details and has_channel_proof:
        proof_quality = "A_EXPLICIT_DETAILS"
        evidence_tier = "TIER_1_REPLICABLE"
    elif has_specific_numbers and has_operational_details:
        proof_quality = "B_PLAUSIBLE_NARRATIVE"
        evidence_tier = "TIER_2_PLAUSIBLE"
    elif has_specific_numbers:
        proof_quality = "B_PLAUSIBLE_NARRATIVE"
        evidence_tier = "TIER_2_PLAUSIBLE"
    else:
        proof_quality = "C_UNSUBSTANTIATED_CLAIM"
        evidence_tier = "TIER_3_UNVERIFIED"

    # 8. Replicability Score
    # Score = Proof Quality * Acquisition Clarity * Skill Match * Buyer Pain * Pricing Quality / Competition
    eq_val = 3.0 if evidence_tier == "TIER_1_REPLICABLE" else 2.0 if evidence_tier == "TIER_2_PLAUSIBLE" else 0.5
    acq_val = 2.5 if detected_channel != "UNKNOWN" else 1.0
    skill_val = 3.0 if skill_match == "CORE_CV" else 2.5 if skill_match == "ADJACENT" else 0.5
    pain_val = 2.0 if buyer_intent in ["EXPLICIT_HIRE", "VENTING_PAIN"] else 1.5 if is_retrospective else 1.0
    pricing_val = 2.0 if recurring_rev != "NONE" and recurring_rev != "UNKNOWN" else 1.5 if pricing_matches else 0.8
    comp_factor = 1.2 if sub in ["forhire", "freelance"] else 1.0

    replicability_score = round((eq_val * acq_val * skill_val * pain_val * pricing_val) / comp_factor, 1)

    # 9. Geography detection
    geo = "US" if any(w in text_lower for w in ["in us", "us brand", "los angeles", "nyc", "san francisco", "chicago", "texas", "california", "401k", "w2"]) else \
          "INDIA" if any(w in text_lower for w in ["india", "bangalore", "bengaluru", "mumbai", "delhi", "hyderabad", "lpa", "inr"]) else \
          "EUROPE" if any(w in text_lower for w in ["uk", "london", "germany", "berlin", "france", "paris", "eur", "gbp"]) else "GLOBAL / UNKNOWN"

    # 10. Revenue Claim vs Pricing Structure
    rev_claim = pricing_matches[0] if pricing_matches else "UNKNOWN"
    pricing_struct = ", ".join(pricing_matches[:3]) if pricing_matches else "UNKNOWN"

    return {
        "reddit_post_id": post["reddit_post_id"],
        "subreddit": sub,
        "author": post["author"],
        "title": title,
        "permalink": post["permalink"],
        "created_utc": post["created_utc"],
        # 18-Field Schema
        "problem": title[:120],
        "service": f"Technical build ({', '.join((matched_core + matched_adj)[:3])})" if (matched_core or matched_adj) else "Consulting / dev service",
        "client_type": "SMB / DTC Brand" if "brand" in text_lower or "business" in text_lower else "Startup / Founder" if "founder" in text_lower or "startup" in text_lower else "Individual / Family" if "family" in text_lower else "UNKNOWN",
        "acquisition_channel": detected_channel,
        "first_client_method": detected_method,
        "acquisition_effort": "Direct outbound" if "reached out" in text_lower else "Inbound request" if is_buyer_hiring else "UNKNOWN",
        "time_to_first_client": "UNKNOWN",
        "client_count": "1" if "first client" in text_lower or "first customer" in text_lower else "UNKNOWN",
        "revenue_claim": rev_claim,
        "pricing_structure": pricing_struct,
        "recurring_revenue_amount": recurring_rev,
        "geography": geo,
        "buyer_intent": buyer_intent,
        "tech_stack_required": list(set(matched_core + matched_adj)),
        "skill_match": skill_match,
        "proof_quality": proof_quality,
        "evidence_tier": evidence_tier,
        "replicability_score": replicability_score,
        "body_preview": body[:300].replace("\n", " ").strip()
    }

def main():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()

    c.execute("SELECT reddit_post_id, subreddit, author, title, body, score, num_comments, permalink, created_utc FROM raw_posts")
    posts = [dict(r) for r in c.fetchall()]
    print(f"Loaded {len(posts)} total posts from {DB_PATH}")

    extracted: List[Dict[str, Any]] = []
    for p in posts:
        res = extract_case_study(p)
        if res and res["replicability_score"] >= 15.0:
            extracted.append(res)

    extracted.sort(key=lambda x: x["replicability_score"], reverse=True)
    print(f"Extracted {len(extracted)} qualified case studies / buyer signals (Score >= 15.0)")

    out_file = Path("scratch/market_intelligence_18fields.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(extracted, f, indent=2)
    print(f"Saved full structured dataset to {out_file}")

    print("\n" + "="*90)
    print(f"{'TOP 10 REPLICABLE CASES (SORTED BY REPLICABILITY SCORE)':^90}")
    print("="*90)

    for i, item in enumerate(extracted[:10], 1):
        print(f"\n#{i} [Score: {item['replicability_score']}] Tier: {item['evidence_tier']} | Skill Match: {item['skill_match']}")
        print(f"Title: {item['title'][:100]}")
        print(f"  • Subreddit   : r/{item['subreddit']} by u/{item['author']}")
        print(f"  • Acquisition : Channel: {item['acquisition_channel']} | Method: {item['first_client_method']}")
        print(f"  • Pricing     : Structure: {item['pricing_structure']} | Recurring: {item['recurring_revenue_amount']}")
        print(f"  • Tech Stack  : {', '.join(item['tech_stack_required'])}")
        print(f"  • Geo / Intent: {item['geography']} | {item['buyer_intent']}")
        print(f"  • Link        : https://reddit.com{item['permalink']}")

if __name__ == "__main__":
    main()
