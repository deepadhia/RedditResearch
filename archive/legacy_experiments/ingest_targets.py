import logging
from src.pipeline.ingest import IngestionPipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

pipeline = IngestionPipeline()
for sub in ["automation", "freelance", "micro_saas"]:
    print(f"=== Starting Ingestion for r/{sub} (90 days) ===")
    res = pipeline.ingest_subreddit(sub, days=90)
    print(f"Result for r/{sub}: {res}")
