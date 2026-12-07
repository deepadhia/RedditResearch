"""Targeted comment ingestion should fetch only pay threads and be safe to re-run."""
import sqlite3
import time

from src.pipeline.ingest import IngestionPipeline
from src.storage.db import init_db
from src.storage.repository import Repository


class FakeAdapter:
    def __init__(self):
        self.calls = []

    def fetch_comments(self, post_id, limit=100, max_pages=5):
        self.calls.append((post_id, max_pages))
        for i in range(3):
            yield {"reddit_comment_id": f"{post_id}_c{i}", "reddit_post_id": post_id, "parent_id": None,
                   "author": f"u{i}", "body": f"I make {20 + i} LPA with 3 YOE", "created_utc": int(time.time()), "score": 1}


def _setup(tmp_path):
    path = tmp_path / "ingest.db"
    init_db(path)
    now = int(time.time())
    rows = [
        ("pay1", "Is 15 LPA fair?", "I have 3 YOE and an offer of 15 LPA, current CTC 12 LPA.", 40),
        ("nopay", "Which laptop?", "Looking for a laptop recommendation for coding under budget.", 50),
        ("few", "Offer 18 LPA", "Got an offer of 18 LPA from a startup, current CTC 10 LPA.", 2),
        ("ad", "Course", "Assured placement with 12 LPA package, enroll now for our bootcamp program.", 90),
    ]
    with sqlite3.connect(path) as conn:
        conn.executemany(
            "INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, num_comments) "
            "VALUES (?, 'developersIndia', 'a', ?, ?, ?, '/x/', ?)", [(r[0], r[1], r[2], now, r[3]) for r in rows])
    return path


def test_only_busy_pay_threads_are_fetched_and_reruns_skip_done_threads(tmp_path):
    path = _setup(tmp_path)
    adapter = FakeAdapter()
    pipeline = IngestionPipeline(repo=Repository(str(path)), adapter=adapter)

    first = pipeline.ingest_pay_thread_comments("developersIndia", days=30, min_comments=8, max_threads=10, max_pages=3)
    assert first["threads"] == 1 and first["comments_new"] == 3
    assert adapter.calls == [("pay1", 3)]  # no-pay, too-quiet and promotional threads are skipped

    second = pipeline.ingest_pay_thread_comments("developersIndia", days=30, min_comments=8, max_threads=10)
    assert second["threads"] == 0 and len(adapter.calls) == 1  # resumable: nothing left to fetch
