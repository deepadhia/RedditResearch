"""Quant & Algorithmic Trading Intelligence Engine.

Filters out noise, sellers, scams (Telegram/Discord/PineScript/EA sales),
and extracts verifiable strategies, open-source repositories, and post-mortems
from r/algotrading and r/quant.
"""
import re
import json
import logging
from typing import Dict, Any, Tuple, List, Optional

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("QuantIntelEngine")

# 1. Scam, seller, and low-signal marketing patterns
QUANT_SELLER_PATTERNS = [
    # Telegram / Discord / WhatsApp signal groups
    r"\b(t\.me\/|telegram|whatsapp|discord\.gg\/|discord\.com\/invite)\b",
    r"\b(join\s+our\s+discord|join\s+our\s+telegram|dm\s+me\s+for\s+(?:the\s+)?link)\b",
    
    # Direct sales & commercial offerings
    r"\b(dm\s+me\s+for\s+(?:the\s+)?(?:bot|script|ea|code|indicator))\b",
    r"\b(pinescript\s+(?:for\s+sale|invite\s+only)|tradingview\s+invite\s+only)\b",
    r"\b(buy\s+(?:my|this)\s+(?:bot|algorithm|strategy|ea)|for\s+sale)\b",
    r"\b(pass\s+(?:your\s+)?prop\s*firm\s*(?:challenge|eval|evaluation)?)\b",
    r"\b(funded\s+next|ftmo|mff|funded\s+engineer)\b",
    
    # Unrealistic scam & marketing promises
    r"\b((?:9[0-9]|100)%\s*win\s*rate)\b",
    r"\b(guaranteed\s+(?:profit|returns?|income))\b",
    r"\b(holy\s*grail\s*strategy|no\s*loss\s*strategy|never\s*lose)\b",
    r"\b(passive\s+daily\s+(?:returns?|income))\b",
    r"\b(get\s+rich\s+(?:quick|with\s+crypto))\b",
    
    # Generic affiliate & YouTube marketing
    r"\b(check\s+out\s+my\s+youtube\s+channel|subscribe\s+to\s+my\s+channel)\b",
    r"\b(link\s+in\s+(?:bio|comments|description))\b",
    r"\b(affiliate\s+link|discount\s+code)\b"
]

# 2. High-signal technical keywords
QUANT_STRATEGY_KEYWORDS = {
    "trend_following": [
        r"\btrend\s*following\b", r"\btime\s*series\s*momentum\b", r"\bdonchian\b",
        r"\bmoving\s*average\s*crossover\b", r"\bbreakout\s*strategy\b", r"\bvolatility\s*targeting\b"
    ],
    "statistical_arbitrage": [
        r"\bstatistical\s*arbitrage\b", r"\bstatarb\b", r"\bpairs\s*trading\b",
        r"\bcointegrat(?:ed|ion)\b", r"\bengle\s*granger\b", r"\bjohansen\b",
        r"\bhalf[-\s]life\b", r"\borstein[-\s]uhlenbeck\b"
    ],
    "mean_reversion": [
        r"\bmean\s*reversion\b", r"\bovernight\s*(?:drift|anomaly|holding)\b",
        r"\bgap\s*(?:fill|fade)\b", r"\brsi\s*divergence\b", r"\bbollinger\s*bands?\b"
    ],
    "market_making_microstructure": [
        r"\bmarket\s*mak(?:ing|er)\b", r"\border\s*book\s*imbalance\b",
        r"\bavellaneda[-\s]stoikov\b", r"\bl2\s*data\b", r"\btick\s*data\b",
        r"\bqueue\s*position\b", r"\bbid[-\s]ask\s*spread\b"
    ],
    "factor_investing": [
        r"\bfactor\s*investing\b", r"\bfama[-\s]french\b", r"\bcross[-\s]sectional\s*momentum\b",
        r"\bvalue\s*factor\b", r"\bquality\s*factor\b", r"\blow\s*volatility\s*anomaly\b"
    ]
}

# 3. Post-mortem & failure keywords (valuable for avoiding mistakes)
POST_MORTEM_KEYWORDS = [
    r"\blook[-\s]ahead\s*bias\b",
    r"\bsurvivorship\s*bias\b",
    r"\boverfit(?:ting|ted)?\b",
    r"\bcurve[-\s]fit(?:ting|ted)?\b",
    r"\bslippage\b",
    r"\btransaction\s*costs?\b",
    r"\bcommission\s*(?:drag|fees?)\b",
    r"\bexecution\s*latency\b",
    r"\bstate\s*desync\b",
    r"\bapi\s*disconnect(?:ion)?\b",
    r"\bdrawdown\b",
    r"\blive\s*vs\s*backtest\b",
    r"\bfailed\s*in\s*live\b",
    r"\blessons?\s*learned\b",
    r"\bpost[-\s]mortem\b"
]

# 4. Verified framework & open source indicators
OPEN_SOURCE_PATTERNS = [
    r"https?:\/\/github\.com\/[a-zA-Z0-9_\-\.\/]+",
    r"https?:\/\/gitlab\.com\/[a-zA-Z0-9_\-\.\/]+",
    r"https?:\/\/(?:arxiv\.org|ssrn\.com)\/[a-zA-Z0-9_\-\.\/]+"
]

FRAMEWORK_PATTERNS = [
    r"\bvectorbt\b", r"\bbacktrader\b", r"\bquantconnect\b", r"\blean\b",
    r"\bnautilustrader\b", r"\bzipline\b", r"\bqtpylib\b", r"\binteractive\s*brokers\b",
    r"\bib_insync\b", r"\balpaca\b", r"\bpolygon\.io\b"
]


class QuantResearchFilter:
    """Classifies and audits algorithmic trading posts for signal and flaws."""

    def __init__(self):
        self.seller_regexes = [re.compile(p, re.IGNORECASE) for p in QUANT_SELLER_PATTERNS]
        self.post_mortem_regexes = [re.compile(p, re.IGNORECASE) for p in POST_MORTEM_KEYWORDS]
        self.open_source_regexes = [re.compile(p, re.IGNORECASE) for p in OPEN_SOURCE_PATTERNS]
        self.framework_regexes = [re.compile(p, re.IGNORECASE) for p in FRAMEWORK_PATTERNS]
        self.strategy_regexes = {
            cat: [re.compile(p, re.IGNORECASE) for p in patterns]
            for cat, patterns in QUANT_STRATEGY_KEYWORDS.items()
        }

    def is_seller_or_scam(self, text: str) -> Tuple[bool, Optional[str]]:
        """Returns True if the text contains seller or scam indicators."""
        for regex in self.seller_regexes:
            match = regex.search(text)
            if match:
                return True, match.group(0)
        return False, None

    def extract_github_links(self, text: str) -> List[str]:
        """Extracts open-source GitHub or paper links."""
        links = []
        for regex in self.open_source_regexes:
            for match in regex.finditer(text):
                links.append(match.group(0).rstrip(".,)'>\""))
        return list(dict.fromkeys(links))

    def audit_post(self, post: Dict[str, Any]) -> Dict[str, Any]:
        """Audits a Reddit post from r/algotrading or r/quant."""
        title = post.get("title", "")
        body = post.get("body", "") or post.get("selftext", "")
        combined = f"{title}\n\n{body}"

        # 1. Scam / Seller Check
        is_scam, scam_reason = self.is_seller_or_scam(combined)

        # 2. Open Source & Repos
        repos = self.extract_github_links(combined)

        # 3. Strategy Type Classification
        matched_strategies = []
        for cat, regex_list in self.strategy_regexes.items():
            if any(r.search(combined) for r in regex_list):
                matched_strategies.append(cat)

        # 4. Post-Mortem & Mistake Signals
        pitfalls_discussed = []
        for r in self.post_mortem_regexes:
            m = r.search(combined)
            if m:
                pitfalls_discussed.append(m.group(0))

        # 5. Frameworks detected
        frameworks = []
        for r in self.framework_regexes:
            m = r.search(combined)
            if m:
                frameworks.append(m.group(0))

        # Signal score calculation
        signal_score = 0
        if not is_scam:
            signal_score += 20
            if repos:
                signal_score += 40
            if pitfalls_discussed:
                signal_score += 20
            if frameworks:
                signal_score += 10
            if matched_strategies:
                signal_score += 10

        return {
            "post_id": post.get("reddit_post_id") or post.get("id"),
            "title": title,
            "author": post.get("author"),
            "subreddit": post.get("subreddit"),
            "score": post.get("score", 0),
            "num_comments": post.get("num_comments", 0),
            "is_scam_or_seller": is_scam,
            "scam_flag": scam_reason,
            "repos_and_papers": repos,
            "matched_strategies": matched_strategies,
            "pitfalls_discussed": list(set(pitfalls_discussed)),
            "frameworks_detected": list(set(frameworks)),
            "signal_score": signal_score,
            "is_high_signal": signal_score >= 60 and not is_scam
        }


if __name__ == "__main__":
    detector = QuantResearchFilter()

    # Demonstration test cases
    sample_scam = {
        "id": "t3_scam1",
        "title": "Unbeatable 95% win rate forex bot! Join my Telegram t.me/profitking",
        "body": "Selling my MT4 EA. Pass your prop firm evaluation easily. DM me for the discount code.",
        "author": "ForexGuru99"
    }

    sample_postmortem = {
        "id": "t3_pm1",
        "title": "Post-mortem: Why my 5-minute statistical arbitrage bot made $50k in backtest and lost $8k live",
        "body": "I ran a cointegration pairs trading model using VectorBT on Interactive Brokers. Backtest had a 2.4 Sharpe. Live execution failed due to bid-ask spread slippage and execution latency. Also found a look-ahead bias in the close calculation. Full code and Jupyter notebook on GitHub: https://github.com/quantdev/pairs-arbitrage-audit",
        "author": "DataScientistTrading"
    }

    print("--- Test Scam Detection ---")
    audit1 = detector.audit_post(sample_scam)
    print(f"Scam detected: {audit1['is_scam_or_seller']}, Flag: {audit1['scam_flag']}, Score: {audit1['signal_score']}")

    print("\n--- Test High-Signal Post-Mortem ---")
    audit2 = detector.audit_post(sample_postmortem)
    print(f"High signal: {audit2['is_high_signal']}, Score: {audit2['signal_score']}")
    print(f"Strategies: {audit2['matched_strategies']}")
    print(f"Pitfalls: {audit2['pitfalls_discussed']}")
    print(f"Repos: {audit2['repos_and_papers']}")
