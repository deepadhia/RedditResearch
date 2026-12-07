"""Dedicated ingestion script to scrape and persist 1-year posts and comments for r/indiagrowthstocks."""
import sys
import logging
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.storage.db import init_db
from src.storage.repository import Repository
from src.pipeline.ingest import IngestionPipeline

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

def main():
    print("="*75)
    print("🚀 EQUITIES INGESTION RUNNER: r/indiagrowthstocks (Past 365 Days)")
    print("="*75)

    init_db()
    repo = Repository()
    pipeline = IngestionPipeline(repo=repo)

    # 1. Ingest all posts (allowing link posts / short body so discussions aren't dropped)
    print("\n--- Phase 1: Ingesting Posts (365 Days) ---")
    post_res = pipeline.ingest_subreddit(
        subreddit="indiagrowthstocks",
        days=365,
        min_body_length=0,
        fetch_comments=False
    )
    print(f"Posts Ingestion Result: {post_res}")

    # 2. Ingest all comments
    print("\n--- Phase 2: Ingesting Comments (365 Days) ---")
    comm_res = pipeline.ingest_comments_for_subreddit(
        subreddit="indiagrowthstocks",
        days=365
    )
    print(f"Comments Ingestion Result: {comm_res}")

    # 3. Verify counts in SQLite database
    posts_in_db = repo.get_raw_posts_for_subreddits(subreddits=["indiagrowthstocks"], exclude_ghosts=False, min_body_length=0, limit=5000)
    comments_in_db = repo.get_raw_comments_for_subreddit(subreddit="indiagrowthstocks", limit=20000)

    print("\n" + "="*75)
    print("📊 INGESTION VERIFICATION SUMMARY")
    print("="*75)
    print(f"Subreddit                : r/indiagrowthstocks")
    print(f"Total Posts in SQLite    : {len(posts_in_db)}")
    print(f"Total Comments in SQLite : {len(comments_in_db)}")
    print("="*75 + "\n")

if __name__ == "__main__":
    main()
