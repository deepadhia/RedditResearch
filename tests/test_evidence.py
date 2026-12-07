"""Regression cases for the quality of monetization evidence."""
import sqlite3

from src.intelligence.model_evidence import enrich_models
from src.intelligence.prospecting_engine import assess_buyer_signal
from src.intelligence.prospecting_engine import ProspectingEngine
from src.intelligence.direct_requests import get_direct_requests
from src.storage.db import init_db


def test_buyer_signal_requires_the_author_to_have_the_problem():
    assert assess_buyer_signal(
        "This Week's Top E-commerce News Stories",
        "Our newsletter covers sellers who need help with lead routing and CRM integration.",
    ) is None
    assert assess_buyer_signal(
        "How do you handle messy supplier spreadsheets?",
        "Curious how other small business owners deal with this. Trying to understand the market.",
    ) is None
    assert assess_buyer_signal(
        "I built a booking app. Here's what I learned",
        "My app had errors and I need feedback on the post.",
    ) is None
    assert assess_buyer_signal(
        "[Hiring] Freelance Marketing Partners",
        "We need marketing people for a software company with an API.",
    ) is None
    assert assess_buyer_signal(
        "Automated Lead Follow-Up | Never Miss a Lead Again",
        "Case Study: Automated Multi-Stage Lead Follow-Up. The problem is manual CRM work. We built a workflow.",
    ) is None
    assert assess_buyer_signal(
        "Looking for a Custom Trading Bot Developer? I Can Build It for You!",
        "I am available for paid automation work.",
    ) is None

    owner = assess_buyer_signal(
        "Our inventory sync keeps failing",
        "We are struggling with a broken Shopify to Google Sheets integration. Any suggestions?",
    )
    assert owner["signal_type"] == "FIRST_PERSON_PAIN"
    assert "struggling" in owner["evidence_excerpt"]
    hiring = assess_buyer_signal(
        "[Hiring] Node.js developer for a broken Stripe webhook",
        "We need a developer for a paid fix.",
    )
    assert hiring["signal_type"] == "DIRECT_REQUEST"


def test_generic_backend_job_is_not_labeled_ai_app_rescue():
    result = ProspectingEngine().evaluate_post({
        "reddit_post_id": "job1", "subreddit": "PythonJobs", "author": "company",
        "title": "[Hiring] Senior Python and AI Backend Architect",
        "body": "Fixed milestone contract to build secure FastAPI microservices, use Playwright, and integrate LLM APIs. Remote India.",
        "created_utc": 1,
    })
    assert result is None or result["matched_playbook"] != "PLAYBOOK_7_AI_APP_RESCUE"


def test_direct_request_feed_keeps_jobs_without_playbook_and_excludes_sellers():
    import time
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE raw_posts (reddit_post_id TEXT, subreddit TEXT, author TEXT, title TEXT, body TEXT, created_utc INTEGER, is_ghost INTEGER)")
    now = int(time.time())
    conn.executemany("INSERT INTO raw_posts VALUES (?, ?, ?, ?, ?, ?, 0)", [
        ("buyer1", "PythonJobs", "company", "[Hiring] Python backend architect for a paid sprint", "We need a FastAPI developer for our service.", now),
        ("seller1", "developers_hire", "seller", "Looking for a Python developer? I Can Build It for You!", "I am available to take on projects.", now),
        ("buyer2", "remotejs", "company2", "[Hiring] Remote, US or Canada TypeScript developer", "We need a TypeScript engineer for our app.", now),
    ])
    rows = get_direct_requests(conn, days=30, limit=10)
    assert {r['reddit_post_id'] for r in rows} == {'buyer1', 'buyer2'}
    assert next(r for r in rows if r['reddit_post_id'] == 'buyer2')['location_flag'] == 'CHECK_LOCATION'


def test_model_audit_separates_relevant_request_from_unrelated_post():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE raw_posts (reddit_post_id TEXT, title TEXT, body TEXT, subreddit TEXT, permalink TEXT, created_utc INTEGER)")
    conn.executemany("INSERT INTO raw_posts VALUES (?, ?, ?, ?, ?, ?)", [
        ("1wqw44h", "[Hiring] local LLM engineer for a private knowledge base", "We need an Ollama developer.", "n8n", "/r/n8n/comments/1wqw44h", 1),
        ("1wqt4d3", "I built an ingredient scanner app", "My grocery trips were hard.", "micro_saas", "/r/micro_saas/comments/1wqt4d3", 2),
    ])
    model = {"model_id": "MODEL_5_PRIVATE_AI_OFFICE", "case_ref": "1wqw44h / 1wqt4d3 (r/n8n, r/micro_saas)"}
    audited = enrich_models([model], conn)[0]
    assert audited["direct_request_count"] == 1
    assert [s["evidence_type"] for s in audited["sources"]] == ["DIRECT_REQUEST", "UNRELATED"]


def test_prospect_review_counts_only_actual_paid_work(tmp_path, monkeypatch):
    import src.web.server as server

    path = tmp_path / "reviews.db"
    init_db(path)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink) "
                     "VALUES ('example1', 'n8n', 'buyer', 'Need a webhook fix', 'Our webhook is failing.', 1, '/r/n8n/comments/example1')")
    monkeypatch.setattr(server, "DB_PATH", path)
    client = server.app.test_client()

    assert client.post('/api/prospect-reviews/example1', json={"status": "PAID"}).status_code == 400
    assert client.post('/api/prospect-reviews/example1', json={"status": "CONTACTED", "paid_amount": 500}).status_code == 200
    assert client.get('/api/prospect-review-stats').get_json()["paid_revenue_by_currency"] == {}
    assert client.post('/api/prospect-reviews/example1', json={"status": "PAID", "paid_amount": 500, "paid_currency": "INR"}).status_code == 200
    stats = client.get('/api/prospect-review-stats').get_json()
    assert stats["statuses"]["PAID"] == 1
    assert stats["paid_revenue_by_currency"] == {"INR": 500.0}
    history = client.get('/api/prospect-reviews').get_json()['reviews']
    assert len(history) == 1
    assert history[0]['reddit_post_id'] == 'example1'
    assert history[0]['paid_amount'] == 500.0


def test_validation_lab_statuses_match_database_constraint(tmp_path, monkeypatch):
    import src.web.server as server

    path = tmp_path / "lab.db"
    init_db(path)
    monkeypatch.setattr(server, "DB_PATH", path)
    client = server.app.test_client()
    assert client.post('/api/buyer-validation/outcome', json={
        "candidate_id": "1wk9v1q", "status": "REPLIED", "notes": "Asked for a call"
    }).status_code == 200
    candidate = next(c for c in client.get('/api/buyer-validation/candidates').get_json()
                     if c['id'] == '1wk9v1q')
    assert candidate['outcome_status'] == 'REPLIED'
    assert candidate['outcome_notes'] == 'Asked for a call'
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM opportunities WHERE id LIKE 'val_%'").fetchone()[0] == 0
    assert client.post('/api/buyer-validation/outcome', json={
        "candidate_id": "1wk9v1q", "status": "PAID"
    }).status_code == 400
    assert client.post('/api/buyer-validation/outcome', json={
        "candidate_id": "1wk9v1q", "status": "INTERESTED"
    }).status_code == 400
    assert client.post('/api/buyer-validation/outcome', json={
        "candidate_id": "not-a-candidate", "status": "CONTACTED"
    }).status_code == 404


def test_research_health_flags_new_ingestion_without_scan(tmp_path, monkeypatch):
    import src.web.server as server
    from src.storage.repository import Repository

    path = tmp_path / "health.db"
    init_db(path)
    monkeypatch.setattr(server, "DB_PATH", path)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO ingestion_runs (subreddit, window_days, status, completed_at) "
                     "VALUES ('n8n', 7, 'COMPLETED', '2020-01-01 10:00:00')")
    health = server.app.test_client().get('/api/research-health').get_json()
    assert health['rescan_needed'] is True
    assert health['latest_prospect_scan'] is None
    ProspectingEngine(Repository(path)).scan_and_store_prospects(limit=10, max_age_days=30)
    health_after_empty_scan = server.app.test_client().get('/api/research-health').get_json()
    assert health_after_empty_scan['rescan_needed'] is False
    assert health_after_empty_scan['latest_prospect_scan'] is not None
