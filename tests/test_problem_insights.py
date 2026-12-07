"""The problem view must show traceable, independent evidence."""
import sqlite3
import time

from src.intelligence.problem_insights import extract_problem_insights
from src.storage.db import init_db
from src.web import server


def _sample_db(tmp_path):
    path = tmp_path / "insights.db"
    init_db(path)
    now = int(time.time())
    rows = [
        ("a1", "smallbusiness", "owner1", "Tracking orders manually",
         "We still use Google Sheets to manually track our orders and errors happen every week.", now),
        ("a1copy", "ecommerce", "owner1", "Tracking orders manually",
         "We still use Google Sheets to manually track our orders and errors happen every week.", now - 1),
        ("a2", "shopify", "owner2", "Our messy order tracking",
         "Our team keeps an Excel spreadsheet and manual tracking causes duplicate entries.", now - 2),
        ("seller", "smallbusiness", "vendor", "My new tracking app",
         "I built a spreadsheet app because manual tracking causes errors. Try my product.", now - 3),
        ("old", "smallbusiness", "owner3", "Old tracking issue",
         "We use a spreadsheet and manual tracking causes errors every day.", now - 400 * 86400),
    ]
    with sqlite3.connect(path) as conn:
        conn.executemany("""INSERT INTO raw_posts
            (reddit_post_id, subreddit, author, title, body, created_utc, permalink)
            VALUES (?, ?, ?, ?, ?, ?, '/test/')""", rows)
    return path


def test_problem_extraction_excludes_duplicates_sellers_and_old_posts(tmp_path):
    path = _sample_db(tmp_path)
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        result = extract_problem_insights(conn, 90)
    manual = next(item for item in result["insights"] if item["id"] == "manual_tracking")
    assert manual["candidate_posts"] == 2
    assert manual["independent_authors"] == 2
    assert manual["business_posts"] == 2
    assert manual["self_reported_spend_posts"] == 0
    assert manual["posts_with_comments_ingested"] == 0
    assert {source["id"] for source in manual["sources"]} == {"a1", "a2"}
    assert all(source["url"].startswith("https://www.reddit.com/") for source in manual["sources"])


def test_review_requires_real_theme_source_and_two_independent_authors(tmp_path, monkeypatch):
    path = _sample_db(tmp_path)
    monkeypatch.setattr(server, "DB_PATH", path)
    client = server.app.test_client()
    assert client.get("/problem-insights").status_code == 200
    endpoint = "/api/problem-insights/manual_tracking"
    assert client.post(f"{endpoint}/seller/review", json={"verdict": "RELEVANT"}).status_code == 400
    assert client.post(f"{endpoint}/a1/review", json={"verdict": "RELEVANT"}).status_code == 200
    assert client.post(f"{endpoint}/a2/review", json={"verdict": "RELEVANT"}).status_code == 200
    data = client.get("/api/problem-insights?days=90").get_json()
    manual = next(item for item in data["insights"] if item["id"] == "manual_tracking")
    assert manual["evidence_level"] == "HUMAN_REVIEWED_REPETITION"
    assert manual["reviewed_relevant_authors"] == 2


def test_generic_quickbooks_subscription_error_is_not_payment_failure(tmp_path):
    path = tmp_path / "insights.db"
    init_db(path)
    with sqlite3.connect(path) as conn:
        conn.execute("""INSERT INTO raw_posts
            (reddit_post_id, subreddit, author, title, body, created_utc, permalink)
            VALUES ('subscription', 'QuickBooks', 'owner', 'Mobile app plan error', ?, ?, '/test/')""",
            ("I have used QuickBooks for years but got an error that my plan no longer supports the mobile app.", int(time.time())))
        conn.row_factory = sqlite3.Row
        result = extract_problem_insights(conn, 90)
    payment = next(item for item in result["insights"] if item["id"] == "payment_breakage")
    assert payment["candidate_posts"] == 0
