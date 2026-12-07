"""Equity & Growth Stocks Intelligence Engine.
Analyzes discussions, business models, financial metrics, capital allocation frameworks,
and community sentiment from equity-focused communities (e.g. r/indiagrowthstocks).
"""
import re
import json
import logging
from typing import Dict, Any, List, Optional, Tuple
from collections import defaultdict

from src.storage.repository import Repository

logger = logging.getLogger(__name__)

# Key growth companies frequently analyzed in Indian equity communities
TRACKED_COMPANIES = {
    "Caplin Point Laboratories": {
        "ticker": "CAPLIPOINT",
        "sector": "Pharma / Injectables & Formulations",
        "aliases": ["caplin point", "caplin", "caplipoint"],
        "known_themes": ["Form 483", "USFDA", "Dragon Phase 3", "Latin America", "Injectables", "Zero Debt", "ROCE > 25%"]
    },
    "ESDS Software Solution": {
        "ticker": "ESDS",
        "sector": "Cloud Infrastructure & Data Centers",
        "aliases": ["esds software", "esds", "esds solution", "esds ltd"],
        "known_themes": ["Patented Vertical Auto Scaling", "Govt Cloud", "Data Centers", "BFSI Cloud"]
    },
    "CDSL": {
        "ticker": "CDSL",
        "sector": "Capital Markets Infrastructure",
        "aliases": ["cdsl", "central depository"],
        "known_themes": ["Duopoly", "Demat Account Growth", "Operating Leverage", "High Margin"]
    },
    "CAMS": {
        "ticker": "CAMS",
        "sector": "Mutual Fund Asset Servicing",
        "aliases": ["cams", "computer age management"],
        "known_themes": ["MF RTA Duopoly", "Account Aggregator", "PFRDA Servicing", "Asset Light"]
    },
    "Trent": {
        "ticker": "TRENT",
        "sector": "Consumer / Fast Fashion",
        "aliases": ["trent", "zudio", "westside", "star bazaar"],
        "known_themes": ["Zudio Store Expansion", "Ultra Fast Fashion", "Inventory Turns", "Private Label Margins"]
    },
    "Dixon Technologies": {
        "ticker": "DIXON",
        "sector": "Electronic Manufacturing Services (EMS)",
        "aliases": ["dixon", "dixon tech"],
        "known_themes": ["PLI Scheme", "Mobile Manufacturing", "Backward Integration", "Display Modules"]
    },
    "Kaynes Technology": {
        "ticker": "KAYNES",
        "sector": "High-Spec Electronics / EMS",
        "aliases": ["kaynes", "kaynes tech"],
        "known_themes": ["Aerospace & Defense EMS", "OSAT Semiconductor", "Order Book Growth"]
    },
    "Polycab India": {
        "ticker": "POLYCAB",
        "sector": "Cables, Wires & FMEG",
        "aliases": ["polycab"],
        "known_themes": ["Infra Capex", "B2B & B2C Cable Leadership", "Institutional Buying"]
    },
    "Groww / Nextbillion": {
        "ticker": "GROWW",
        "sector": "Fintech / Discount Brokerage",
        "aliases": ["groww"],
        "known_themes": ["Active Client Leadership", "App Experience", "Depository Volumes"]
    },
    "Kalyan Jewellers": {
        "ticker": "KALYANKJIL",
        "sector": "Consumer / Jewellery Retail",
        "aliases": ["kalyan", "kalyankjil", "candere"],
        "known_themes": ["Kalyan vs Titan", "FOCO Franchise Model", "SSSG > 25%", "Candere", "Unorganized to Organized Shift"]
    },
    "Kovai Medical Center (KMCH)": {
        "ticker": "KOVAI",
        "sector": "Healthcare / Super-Specialty Hospitals",
        "aliases": ["kovai", "kmch", "kovai medical"],
        "known_themes": ["Clean Hospital Compounder", "50% Discount to Peers", "Medical College Operating Leverage", "Coimbatore Expansion"]
    },
    "Tips Music": {
        "ticker": "TIPSMUSIC",
        "sector": "Digital Media & Music Royalty IP",
        "aliases": ["tips music", "tips industries", "tips"],
        "known_themes": ["Music IP Playbook", "Warner Music Deal", "Asset Light Royalty", "100% Incremental EBITDA"]
    }
}

THEMATIC_PILLARS = {
    "HIGH_CONVICTION_STOCK_THESIS": {
        "title": "Fundamental Stock Thesis & Company Breakdown",
        "keywords": [r"\bcaplin\b", r"\bkalyan\b", r"\bkovai\b", r"\btips\b", r"\btrent\b", r"\besds\b", r"\bpe\b", r"\broce\b", r"\broe\b", r"\bebitda\b", r"\bpat\b", r"\bmoat\b", r"\bcapex\b", r"\bconcall\b", r"\bannual\s+report\b", r"\bscreener\b"]
    },
    "MACRO_ASSET_ALLOCATION": {
        "title": "Macro Allocation & Cycle Timing (Gold/Silver/Equities)",
        "keywords": [r"\bgold\b", r"\bsilver\b", r"\bratio\b", r"\bcycle\b", r"\bcurrency\b", r"\bdebasement\b", r"\binflation\b", r"\bsmart\s+money\b", r"\bretail\s+trap\b", r"\bcentral\s+bank\b"]
    },
    "CAPITAL_ALLOCATION_PHILOSOPHY": {
        "title": "Capital Allocation & Mental Models",
        "keywords": [r"\bjensen\b", r"\bhuang\b", r"\ballocator\b", r"\bcapital\s+allocation\b", r"\bcagr\b", r"\bdrawdown\b", r"\bposition\s+sizing\b", r"\bmistake\b", r"\bpower\b", r"\brisk\b"]
    },
    "REGULATORY_&_CRISIS_MANAGEMENT": {
        "title": "Regulatory Arbitrage & Crisis Analysis",
        "keywords": [r"\bform\s+483\b", r"\busfda\b", r"\bfda\b", r"\binspection\b", r"\bwarning\s+letter\b", r"\baudit\b", r"\bviolation\b", r"\bcompliance\b"]
    }
}

class EquityIntelligenceEngine:
    """Extracts fundamental investment theses, stock candidates, and macro frameworks."""

    def __init__(self, repo: Optional[Repository] = None):
        self.repo = repo or Repository()

    def identify_company(self, text: str) -> Optional[str]:
        """Matches text against known growth companies or returns None."""
        text_lower = text.lower()
        for company_name, meta in TRACKED_COMPANIES.items():
            for alias in meta["aliases"]:
                if re.search(r"\b" + re.escape(alias) + r"\b", text_lower):
                    return company_name
        return None

    def classify_thematic_pillar(self, title: str, body: str) -> str:
        """Categorizes thread into one of the core strategic pillars."""
        full_text = f"{title} {body}".lower()
        scores = {}
        for pillar_key, pillar_data in THEMATIC_PILLARS.items():
            score = 0
            for kw_pattern in pillar_data["keywords"]:
                if re.search(kw_pattern, full_text):
                    score += 1
            scores[pillar_key] = score

        best_pillar = max(scores, key=scores.get)
        if scores[best_pillar] > 0:
            return best_pillar
        return "HIGH_CONVICTION_STOCK_THESIS"

    def extract_financial_metrics(self, text: str) -> Dict[str, Any]:
        """Extracts mentioned financial numbers (ROCE, P/E, Margins, Growth Rates)."""
        metrics = {}
        # ROCE
        roce_match = re.search(r"\bROCE(?:\s*(?:is|of|around|:)?\s*(\d+(?:\.\d+)?%?))", text, re.IGNORECASE)
        if roce_match:
            metrics["roce"] = roce_match.group(1)

        # P/E ratio
        pe_match = re.search(r"\b(?:P/E|PE\s+ratio|PE)(?:\s*(?:is|of|around|:)?\s*(\d+(?:\.\d+)?x?))", text, re.IGNORECASE)
        if pe_match:
            metrics["pe_ratio"] = pe_match.group(1)

        # Growth / CAGR
        cagr_match = re.search(r"\b(\d+(?:\.\d+)?%)\s*(?:CAGR|growth|margin)", text, re.IGNORECASE)
        if cagr_match:
            metrics["growth_rate"] = cagr_match.group(1)

        return metrics

    def generate_equity_dossier(self, subreddit: str = "indiagrowthstocks") -> Dict[str, Any]:
        """Compiles a complete structured investment intelligence dossier."""
        posts = self.repo.get_raw_posts_for_subreddits(
            subreddits=[subreddit],
            exclude_ghosts=False,
            min_body_length=0,
            limit=2000
        )
        comments = self.repo.get_raw_comments_for_subreddit(
            subreddit=subreddit,
            limit=10000
        )

        logger.info(f"Analyzing {len(posts)} posts and {len(comments)} comments for r/{subreddit}...")

        # 1. Company Deep Dives aggregation
        company_theses: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
            "posts": [],
            "comments": [],
            "total_score": 0,
            "comment_count": 0,
            "themes": set(),
            "extracted_metrics": {}
        })

        # Group comments by post_id
        comments_by_post = defaultdict(list)
        for c in comments:
            comments_by_post[c["reddit_post_id"]].append(c)

        # 2. Macro and Thematic Analysis
        thematic_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

        for p in posts:
            title = p.get("title", "")
            body = p.get("body", "")
            post_id = p.get("reddit_post_id")
            score = p.get("score", 0)
            num_comms = p.get("num_comments", 0)

            pillar = self.classify_thematic_pillar(title, body)
            post_comments = comments_by_post.get(post_id, [])

            post_record = {
                "id": post_id,
                "title": title,
                "author": p.get("author"),
                "score": score,
                "num_comments": num_comms,
                "created_utc": p.get("created_utc"),
                "permalink": p.get("permalink"),
                "body_snippet": body[:500] if body else "",
                "pillar": pillar,
                "pillar_title": THEMATIC_PILLARS[pillar]["title"],
                "top_comments": [
                    {"author": c["author"], "score": c["score"], "body": c["body"][:300]}
                    for c in sorted(post_comments, key=lambda x: x["score"], reverse=True)[:3]
                ]
            }
            thematic_groups[pillar].append(post_record)

            # Check if post specifically matches a company
            matched_company = self.identify_company(f"{title} {body}")
            if matched_company:
                entry = company_theses[matched_company]
                entry["posts"].append(post_record)
                entry["total_score"] += score
                entry["comment_count"] += num_comms
                metrics = self.extract_financial_metrics(f"{title} {body}")
                entry["extracted_metrics"].update(metrics)

                # Add matched themes
                for theme in TRACKED_COMPANIES[matched_company]["known_themes"]:
                    if theme.lower() in f"{title} {body}".lower():
                        entry["themes"].add(theme)

        # Convert themes set to list for JSON serialization
        formatted_companies = {}
        for comp_name, data in company_theses.items():
            meta = TRACKED_COMPANIES[comp_name]
            formatted_companies[comp_name] = {
                "ticker": meta["ticker"],
                "sector": meta["sector"],
                "total_score": data["total_score"],
                "comment_count": data["comment_count"],
                "identified_themes": list(data["themes"]),
                "financial_metrics": data["extracted_metrics"],
                "threads_count": len(data["posts"]),
                "threads": sorted(data["posts"], key=lambda x: (x["score"] + x["num_comments"]), reverse=True)
            }

        # Rank thematic posts
        ranked_thematic_groups = {}
        for pillar, p_list in thematic_groups.items():
            ranked_thematic_groups[pillar] = sorted(
                p_list,
                key=lambda x: (x["score"] + x["num_comments"]),
                reverse=True
            )

        return {
            "subreddit": subreddit,
            "total_posts_analyzed": len(posts),
            "total_comments_analyzed": len(comments),
            "companies": formatted_companies,
            "thematic_pillars": ranked_thematic_groups
        }
