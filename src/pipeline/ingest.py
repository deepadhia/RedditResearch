"""Ingestion runner: coordinates data source fetching and storage persistence."""
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from src.adapters.arctic_shift import ArcticShiftAdapter
from src.storage.repository import Repository

logger = logging.getLogger(__name__)

class IngestionPipeline:
    def __init__(self, repo: Optional[Repository] = None, adapter: Optional[ArcticShiftAdapter] = None):
        self.repo = repo or Repository()
        self.adapter = adapter or ArcticShiftAdapter()

    def ingest_subreddit(
        self,
        subreddit: str,
        days: int = 14,
        min_body_length: int = 40,
        fetch_comments: bool = False
    ) -> Dict[str, Any]:
        """Ingests a subreddit over a given day window, storing raw posts into SQLite."""
        now_ts = int(datetime.now(timezone.utc).timestamp())
        after_ts = now_ts - (days * 86400)

        run_id = self.repo.create_ingestion_run(subreddit=subreddit, window_days=days)
        logger.info(f"Starting ingestion run #{run_id} for r/{subreddit} (past {days} days)...")

        posts_fetched = 0
        posts_new = 0
        batch: List[Dict[str, Any]] = []
        oldest_ts: Optional[int] = None
        newest_ts: Optional[int] = None

        try:
            for post in self.adapter.fetch_posts(subreddit=subreddit, after=after_ts, limit=100, min_body_length=min_body_length):
                # Pre-storage gate: skip posts with removed or deleted content or ghost authors
                body = (post.get("body") or "").strip()
                author = (post.get("author") or "").strip().lower()
                title = (post.get("title") or "").strip().lower()
                if min_body_length > 0 and (not body or len(body) < min_body_length):
                    continue
                if body.lower() in ["[removed]", "[deleted]"]:
                    continue
                if author in ["[deleted]", "automoderator", "reddit", ""]:
                    continue
                if title in ["[deleted by user]", "[removed by reddit]", "[deleted]", "[removed]"]:
                    continue

                posts_fetched += 1
                batch.append(post)

                ts = post["created_utc"]
                if newest_ts is None or ts > newest_ts:
                    newest_ts = ts
                if oldest_ts is None or ts < oldest_ts:
                    oldest_ts = ts

                if len(batch) >= 100:
                    inserted = self.repo.insert_raw_posts_batch(batch)
                    posts_new += inserted
                    batch = []

            if batch:
                inserted = self.repo.insert_raw_posts_batch(batch)
                posts_new += inserted

            self.repo.update_ingestion_run(
                run_id=run_id,
                status="COMPLETED",
                posts_fetched=posts_fetched,
                posts_new=posts_new,
                oldest_ts=oldest_ts,
                newest_ts=newest_ts
            )
            logger.info(f"Completed run #{run_id} for r/{subreddit}: {posts_fetched} fetched, {posts_new} new.")

            comments_res = None
            if fetch_comments:
                comments_res = self.ingest_comments_for_subreddit(subreddit, days=days)

            return {
                "run_id": run_id,
                "status": "COMPLETED",
                "subreddit": subreddit,
                "posts_fetched": posts_fetched,
                "posts_new": posts_new,
                "comments": comments_res
            }
        except Exception as e:
            logger.error(f"Ingestion run #{run_id} failed for r/{subreddit}: {e}")
            self.repo.update_ingestion_run(
                run_id=run_id,
                status="FAILED",
                posts_fetched=posts_fetched,
                posts_new=posts_new,
                oldest_ts=oldest_ts,
                newest_ts=newest_ts,
                error_message=str(e)
            )
            return {
                "run_id": run_id,
                "status": "FAILED",
                "subreddit": subreddit,
                "error": str(e)
            }

    def select_pay_threads(
        self,
        subreddit: str,
        days: int = 180,
        min_comments: int = 8,
        max_threads: int = 300,
    ) -> List[Dict[str, Any]]:
        """Posts whose own text states a pay figure, busiest first, that have no stored comments yet."""
        from src.intelligence.extractors import NON_PAY_KINDS, extract_comp_mentions, is_promotional
        since = int(datetime.now(timezone.utc).timestamp()) - days * 86400
        with self.repo._conn() as conn:
            rows = conn.execute(
                """SELECT p.reddit_post_id, p.title, p.body, p.num_comments FROM raw_posts p
                   WHERE lower(p.subreddit) = lower(?) AND p.created_utc >= ? AND p.num_comments >= ?
                     AND NOT EXISTS (SELECT 1 FROM raw_comments c WHERE c.reddit_post_id = p.reddit_post_id)
                   ORDER BY p.num_comments DESC""",
                (subreddit, since, min_comments),
            ).fetchall()
        picked: List[Dict[str, Any]] = []
        for r in rows:
            text = f"{r['title'] or ''}\n{r['body'] or ''}"
            if is_promotional(text):
                continue
            if any(m["kind"] not in NON_PAY_KINDS for m in extract_comp_mentions(text)):
                picked.append({"id": r["reddit_post_id"], "num_comments": r["num_comments"], "title": r["title"]})
                if len(picked) >= max_threads:
                    break
        return picked

    def ingest_pay_thread_comments(
        self,
        subreddit: str,
        days: int = 180,
        min_comments: int = 8,
        max_threads: int = 300,
        max_pages: int = 5,
    ) -> Dict[str, Any]:
        """Fetch comment threads only for posts that discuss pay, committing after every thread.

        Comment-level pay statements ("I make 35 LPA at 4 YoE") are where most first-person figures live,
        but ingesting a whole subreddit's comments is slow. This resumes safely: threads that already
        have comments are skipped, so an interrupted run can simply be re-run.
        """
        threads = self.select_pay_threads(subreddit, days, min_comments, max_threads)
        logger.info(f"Fetching comments for {len(threads)} pay threads in r/{subreddit}...")
        fetched = new = failed = 0
        for i, t in enumerate(threads, 1):
            try:
                batch = list(self.adapter.fetch_comments(t["id"], max_pages=max_pages))
                fetched += len(batch)
                new += self.repo.insert_raw_comments_batch(batch)
            except Exception as e:  # one bad thread must not abort the run
                failed += 1
                logger.warning(f"Comments failed for post {t['id']}: {e}")
            if i % 25 == 0:
                logger.info(f"  {i}/{len(threads)} threads, {new} new comments")
        return {"status": "COMPLETED", "subreddit": subreddit, "threads": len(threads), "comments_fetched": fetched,
                "comments_new": new, "threads_failed": failed}

    def ingest_comments_for_subreddit(
        self,
        subreddit: str,
        days: int = 14
    ) -> Dict[str, Any]:
        """Ingests comments for a subreddit over the given window into raw_comments."""
        now_ts = int(datetime.now(timezone.utc).timestamp())
        after_ts = now_ts - (days * 86400)
        logger.info(f"Ingesting comments for r/{subreddit} (past {days} days)...")

        comments_fetched = 0
        comments_new = 0
        batch: List[Dict[str, Any]] = []

        try:
            for comment in self.adapter.fetch_comments_by_subreddit(subreddit=subreddit, after=after_ts, limit=100):
                comments_fetched += 1
                batch.append(comment)

                if len(batch) >= 100:
                    inserted = self.repo.insert_raw_comments_batch(batch)
                    comments_new += inserted
                    batch = []

            if batch:
                inserted = self.repo.insert_raw_comments_batch(batch)
                comments_new += inserted

            logger.info(f"Completed comment ingestion for r/{subreddit}: {comments_fetched} fetched, {comments_new} new.")
            return {
                "status": "COMPLETED",
                "subreddit": subreddit,
                "comments_fetched": comments_fetched,
                "comments_new": comments_new
            }
        except Exception as e:
            logger.error(f"Comment ingestion failed for r/{subreddit}: {e}")
            return {
                "status": "FAILED",
                "subreddit": subreddit,
                "error": str(e),
                "comments_fetched": comments_fetched,
                "comments_new": comments_new
            }
