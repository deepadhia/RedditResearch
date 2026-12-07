"""Abstract base interface for Reddit data sources."""
from abc import ABC, abstractmethod
from typing import Iterator, Dict, Any, Optional

class RedditDataSource(ABC):
    """Replaceable data source adapter for Reddit content."""

    @abstractmethod
    def fetch_posts(
        self,
        subreddit: str,
        after: Optional[int] = None,
        before: Optional[int] = None,
        limit: int = 100
    ) -> Iterator[Dict[str, Any]]:
        """Yield raw posts from the data source chronologically.
        
        Args:
            subreddit: Name of the subreddit (without 'r/')
            after: Epoch timestamp for the oldest post boundary
            before: Epoch timestamp for the newest post boundary
            limit: Page size (adapter-constrained, max 100 for Arctic Shift)
        """
        pass

    @abstractmethod
    def fetch_comments(
        self,
        post_id: str,
        limit: int = 100
    ) -> Iterator[Dict[str, Any]]:
        """Fetch comments for a specific post thread on-demand."""
        pass
