"""Arctic Shift unauthenticated REST API client."""
import json
import logging
import time
import urllib.parse
import urllib.request
import urllib.error
from typing import Iterator, Dict, Any, Optional
from src.adapters.base import RedditDataSource

logger = logging.getLogger(__name__)

class ArcticShiftAdapter(RedditDataSource):
    """Client for unauthenticated Reddit archival access via Arctic Shift."""

    BASE_URL = "https://arctic-shift.photon-reddit.com"
    MAX_PAGE_SIZE = 100  # Empirically verified hard upper cap
    DEFAULT_DELAY = 1.2  # Politeness pacing to prevent rate-limiting

    def __init__(self, user_agent: str = "RedditIntelCrawler/1.0", request_delay: float = DEFAULT_DELAY):
        self.user_agent = user_agent
        self.request_delay = request_delay

    def _make_request(self, endpoint: str, params: Dict[str, Any], max_retries: int = 4) -> Optional[Dict[str, Any]]:
        query_string = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        url = f"{self.BASE_URL}{endpoint}?{query_string}"
        headers = {"User-Agent": self.user_agent}

        backoff = 2.0
        for attempt in range(max_retries):
            try:
                time.sleep(self.request_delay)
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=15) as resp:
                    raw_data = resp.read().decode("utf-8", errors="replace")
                    return json.loads(raw_data)
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    logger.warning(f"Rate limited (429) on {url}. Backing off for {backoff:.1f}s (attempt {attempt+1}/{max_retries})")
                    time.sleep(backoff)
                    backoff *= 2.0
                elif e.code == 422:
                    error_body = ""
                    try:
                        error_body = e.read().decode("utf-8", errors="replace")
                    except Exception:
                        pass
                    if "slow down" in error_body.lower() or "timeout" in error_body.lower():
                        logger.warning(f"Rate limited (422: slow down) on {url}. Backing off for {backoff:.1f}s (attempt {attempt+1}/{max_retries})")
                        time.sleep(backoff)
                        backoff *= 2.0
                        continue
                    logger.info(f"Unprocessable Entity (422) on {url}: {error_body[:100]}")
                    return None
                elif e.code == 400:
                    logger.info(f"Bad Request (400) on {url}")
                    return None
                else:
                    logger.warning(f"HTTP Error {e.code} on {url}: {e}. Retrying in {backoff:.1f}s")
                    time.sleep(backoff)
                    backoff *= 1.5
            except Exception as e:
                logger.warning(f"Request failed for {url}: {e}. Retrying in {backoff:.1f}s")
                time.sleep(backoff)
                backoff *= 1.5

        logger.error(f"Failed to fetch {url} after {max_retries} attempts.")
        return None

    def fetch_posts(
        self,
        subreddit: str,
        after: Optional[int] = None,
        before: Optional[int] = None,
        limit: int = MAX_PAGE_SIZE,
        min_body_length: int = 40
    ) -> Iterator[Dict[str, Any]]:
        """Yield normalized posts descending by created_utc."""
        limit = min(limit, self.MAX_PAGE_SIZE)
        current_before = before

        while True:
            params = {
                "subreddit": subreddit,
                "limit": limit,
                "after": after,
                "before": current_before,
                "sort": "desc"
            }

            resp = self._make_request("/api/posts/search", params)
            if not resp or not resp.get("data"):
                break

            items = resp["data"]
            if not items:
                break

            for item in items:
                post_id = item.get("id")
                created_utc = item.get("created_utc")
                if not post_id or not created_utc:
                    continue
                if item.get("removed_by_category"):
                    continue

                author_str = str(item.get("author", "[deleted]") or "").strip()
                if author_str.lower() in ["[deleted]", "automoderator", "reddit", ""]:
                    continue

                title_str = str(item.get("title", "") or "").strip()
                if title_str.lower() in ["[deleted by user]", "[removed by reddit]", "[deleted]", "[removed]"]:
                    continue

                body_text = str(item.get("selftext", "") or "").strip()
                # Drop posts removed or deleted by moderators/author, or empty stubs if min_body_length is enforced
                if body_text.lower() in ["[removed]", "[deleted]"]:
                    continue
                if min_body_length > 0 and (not body_text or len(body_text) < min_body_length):
                    continue

                yield {
                    "reddit_post_id": str(post_id),
                    "subreddit": str(item.get("subreddit", subreddit)),
                    "author": author_str,
                    "title": title_str,
                    "body": body_text,
                    "created_utc": int(created_utc),
                    "permalink": str(item.get("permalink", f"/r/{subreddit}/comments/{post_id}")),
                    "score": int(item.get("score", 0) or 0),
                    "num_comments": int(item.get("num_comments", 0) or 0),
                    "link_flair_text": str(item.get("link_flair_text", "") or ""),
                    "crosspost_parent_id": str(item.get("crosspost_parent_id", "") or "") if item.get("crosspost_parent_id") else None,
                    "source": "arctic_shift"
                }

            # Update pagination cursor for next batch
            oldest_in_batch = items[-1].get("created_utc")
            if not oldest_in_batch or (current_before and oldest_in_batch >= current_before):
                break
            current_before = oldest_in_batch

            # If fewer than requested items returned, we have reached the end of the window
            if len(items) < limit:
                break

    def fetch_comments(
        self,
        post_id: str,
        limit: int = MAX_PAGE_SIZE,
        max_pages: int = 5
    ) -> Iterator[Dict[str, Any]]:
        """Fetch comments for a specific post thread on-demand.

        The API returns newest comments first, so older pages are reached by moving `before` to the
        oldest timestamp seen. Capped at `max_pages` pages so one huge thread cannot stall a run.
        """
        limit = min(limit, self.MAX_PAGE_SIZE)
        before: Optional[int] = None
        seen: set = set()

        for _ in range(max(1, max_pages)):
            params: Dict[str, Any] = {"link_id": post_id, "limit": limit}
            if before is not None:
                params["before"] = before
            resp = self._make_request("/api/comments/search", params)
            items = (resp or {}).get("data") or []
            if not items:
                return

            oldest = None
            for item in items:
                cid = item.get("id")
                created = int(item.get("created_utc", 0) or 0)
                if created and (oldest is None or created < oldest):
                    oldest = created
                if not cid or cid in seen:
                    continue
                seen.add(cid)
                yield {
                    "reddit_comment_id": str(cid),
                    "reddit_post_id": str(post_id),
                    "parent_id": str(item.get("parent_id", "") or "") if item.get("parent_id") else None,
                    "author": str(item.get("author", "[deleted]")),
                    "body": str(item.get("body", "") or ""),
                    "created_utc": created,
                    "score": int(item.get("score", 0) or 0)
                }

            if len(items) < limit or oldest is None or oldest == before:
                return
            before = oldest

    def fetch_comments_by_subreddit(
        self,
        subreddit: str,
        after: Optional[int] = None,
        before: Optional[int] = None,
        limit: int = MAX_PAGE_SIZE
    ) -> Iterator[Dict[str, Any]]:
        """Yield normalized comments for a subreddit descending by created_utc."""
        limit = min(limit, self.MAX_PAGE_SIZE)
        current_before = before

        while True:
            params = {
                "subreddit": subreddit,
                "limit": limit,
                "after": after,
                "before": current_before,
                "sort": "desc"
            }

            resp = self._make_request("/api/comments/search", params)
            if not resp or not resp.get("data"):
                break

            items = resp["data"]
            if not items:
                break

            for item in items:
                cid = item.get("id")
                link_id = str(item.get("link_id", "") or "")
                post_id = link_id.replace("t3_", "") if link_id else ""
                created_utc = item.get("created_utc")
                if not cid or not post_id or not created_utc:
                    continue

                body_text = str(item.get("body", "") or "").strip()
                if not body_text or body_text.lower() in ["[removed]", "[deleted]"]:
                    continue

                yield {
                    "reddit_comment_id": str(cid),
                    "reddit_post_id": str(post_id),
                    "parent_id": str(item.get("parent_id", "") or "") if item.get("parent_id") else None,
                    "author": str(item.get("author", "[deleted]")),
                    "body": body_text,
                    "created_utc": int(created_utc),
                    "score": int(item.get("score", 0) or 0)
                }

            oldest_in_batch = items[-1].get("created_utc")
            if not oldest_in_batch or (current_before and oldest_in_batch >= current_before):
                break
            current_before = oldest_in_batch

            if len(items) < limit:
                break
