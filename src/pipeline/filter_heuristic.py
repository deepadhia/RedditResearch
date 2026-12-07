"""Stage 1: Fast heuristic & negative pattern pre-filter."""
import json
import re
from pathlib import Path
from typing import Dict, Any, Tuple, List

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"

class HeuristicFilter:
    def __init__(self):
        with open(CONFIG_DIR / "keywords.json", "r", encoding="utf-8") as f:
            self.keywords = json.load(f)
        with open(CONFIG_DIR / "vendor_patterns.json", "r", encoding="utf-8") as f:
            self.vendor_patterns = json.load(f)

        self._compile_patterns()

    def _compile_patterns(self):
        # Negative patterns
        self.negative_title_prefixes = tuple(p.lower() for p in self.vendor_patterns["title_negative_prefixes"])
        self.seller_regex = re.compile(
            r"\b(" + "|".join(re.escape(p) for p in self.vendor_patterns["seller_phrases"]) + r")\b",
            re.IGNORECASE
        )
        self.marketing_regex = re.compile(
            r"\b(" + "|".join(re.escape(p) for p in self.vendor_patterns["marketing_noise_phrases"]) + r")\b",
            re.IGNORECASE
        )
        self.bot_scam_regex = re.compile(
            r"\b(" + "|".join(re.escape(p) for p in self.vendor_patterns.get("bot_scam_phrases", [])) + r")\b|"
            r"(?:https?://)?(?:t\.me|wa\.me)/[a-zA-Z0-9_+]+",
            re.IGNORECASE
        )

        # Positive keyword regexes
        self.hiring_regex = re.compile(
            r"\b(" + "|".join(re.escape(k) for k in self.keywords["hiring"]) + r")\b",
            re.IGNORECASE
        )
        self.tech_regex = re.compile(
            r"\b(" + "|".join(re.escape(k) for k in self.keywords["tech"]) + r")\b",
            re.IGNORECASE
        )
        self.pain_regex = re.compile(
            r"\b(" + "|".join(re.escape(k) for k in self.keywords["business_pain"]) + r")\b",
            re.IGNORECASE
        )
        self.interview_regex = re.compile(
            r"\b(" + "|".join(re.escape(k) for k in self.keywords["job_interview"]) + r")\b",
            re.IGNORECASE
        )

    def is_vendor_noise(self, title: str, body: str) -> Tuple[bool, str]:
        """Detect freelancer advertising, agency pitches, or marketing noise."""
        title_lower = title.strip().lower()

        # Check for [for hire] variations (including missing brackets like "For Hire]", "(for hire)", etc.)
        if re.search(r"(\[|\(|\b)\s*(for\s*[-_]?\s*hire|freelancer\s*for\s*hire|developer\s*for\s*hire|available\s*for\s*hire)\s*(\]|\)|\b|[:|–-])", title_lower):
            return True, "Title contains [for hire] / freelancer self-promotion pattern"

        # Check prefix e.g. [For Hire]
        for prefix in self.negative_title_prefixes:
            if title_lower.startswith(prefix):
                return True, f"Negative title prefix: {prefix}"

        # Check for candidate job-seeker self-promotion patterns in title
        if re.search(r"\b(seeking\s+(?:an?\s+)?(?:entry[-\s]level|internship|role|job|position)|looking\s+to\s+join|looking\s+for\s+(?:an?\s+)?(?:remote\s+role|internship|entry[-\s]level\s+role)|hire\s+me\b|open\s+to\s+work)\b", title_lower):
            return True, "Job seeker / candidate self-promotion"

        # Check seller regex in title or first 500 chars of body
        sample_text = f"{title} {body[:500]}"
        m_seller = self.seller_regex.search(sample_text)
        if m_seller:
            return True, f"Seller phrase: {m_seller.group(0)}"

        m_market = self.marketing_regex.search(sample_text)
        if m_market:
            return True, f"Marketing noise: {m_market.group(0)}"

        m_scam = self.bot_scam_regex.search(sample_text)
        if m_scam:
            return True, f"Bot / Scam phrase: {m_scam.group(0)}"

        return False, ""

    def is_ghost_or_deleted(self, title: str, body: str, author: str = "") -> Tuple[bool, str]:
        """Detect deleted, removed, empty-stub posts or ghost/deleted authors."""
        clean_author = (author or "").strip().lower()
        if clean_author in ["[deleted]", "automoderator", "reddit", ""]:
            return True, f"Ghost or deleted author: '{author}'"

        clean_title = (title or "").strip().lower()
        if clean_title in ["[deleted by user]", "[removed by reddit]", "[deleted]", "[removed]"]:
            return True, f"Title indicates deleted post: '{title}'"

        clean_body = (body or "").strip()
        if not clean_body or clean_body.lower() in ["[removed]", "[deleted]"]:
            return True, "Body is removed or deleted"

        if len(clean_body) < 40:
            return True, f"Body is an uninformative stub ({len(clean_body)} chars < 40 minimum)"

        return False, ""

    def evaluate_keywords(self, title: str, body: str) -> Dict[str, Any]:
        """Extract matched keyword groups and hit counts."""
        full_text = f"{title} {body}"
        hiring_matches = list(set(self.hiring_regex.findall(full_text)))
        tech_matches = list(set(self.tech_regex.findall(full_text)))
        pain_matches = list(set(self.pain_regex.findall(full_text)))
        interview_matches = list(set(self.interview_regex.findall(full_text)))

        is_candidate = (
            (len(hiring_matches) > 0 and len(tech_matches) > 0) or
            (len(pain_matches) > 0 and (len(tech_matches) > 0 or len(pain_matches) >= 2)) or
            (len(interview_matches) > 0 and len(tech_matches) > 0)
        )

        return {
            "is_candidate": is_candidate,
            "hiring_matches": hiring_matches,
            "tech_matches": tech_matches,
            "pain_matches": pain_matches,
            "interview_matches": interview_matches,
            "total_matches": len(hiring_matches) + len(tech_matches) + len(pain_matches) + len(interview_matches)
        }
