"""Deduplication and cross-post clustering engine."""
import re
from typing import Dict, Any, List, Optional
try:
    from rapidfuzz import fuzz
except ImportError:
    fuzz = None

class Deduplicator:
    """Detects cross-posts, reposts, and semantic duplicates."""

    def __init__(self, title_threshold: float = 88.0):
        self.title_threshold = title_threshold

    @staticmethod
    def normalize_title(title: str) -> str:
        """Strip brackets, tags, flairs, non-alphanumeric chars and lowercase."""
        cleaned = re.sub(r"\[.*?\]|\(.*?\)", " ", title)
        cleaned = re.sub(r"[^\w\s]", " ", cleaned)
        return " ".join(cleaned.lower().split())

    def are_posts_duplicate(self, post1: Dict[str, Any], post2: Dict[str, Any]) -> bool:
        """Check if two posts represent the same underlying opportunity."""
        # 1. Exact ID
        if post1.get("reddit_post_id") == post2.get("reddit_post_id"):
            return True

        # 2. Same Author + identical normalized title
        author1 = post1.get("author", "").strip().lower()
        author2 = post2.get("author", "").strip().lower()
        norm1 = self.normalize_title(post1.get("title", ""))
        norm2 = self.normalize_title(post2.get("title", ""))

        if author1 and author2 and author1 != "[deleted]" and author1 == author2:
            if norm1 == norm2:
                return True
            if fuzz and fuzz.token_sort_ratio(norm1, norm2) >= self.title_threshold:
                return True

        # 3. High title similarity across different/anonymous authors if body is near-identical
        if fuzz and norm1 and norm2:
            ratio = fuzz.token_set_ratio(norm1, norm2)
            if ratio >= 92.0:
                body1 = post1.get("body", "")[:300].strip().lower()
                body2 = post2.get("body", "")[:300].strip().lower()
                if body1 and body2 and fuzz.ratio(body1, body2) >= 85.0:
                    return True

        return False
