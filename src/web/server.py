"""Flask backend server for Reddit Intelligence Opportunity Radar."""
import json
import logging
import math
import sqlite3
from contextlib import closing
from pathlib import Path
from flask import Flask, jsonify, request, send_from_directory
from src.storage.repository import Repository
from src.intelligence.prospecting_engine import ProspectingEngine
from src.intelligence.model_evidence import enrich_models
from src.intelligence.direct_requests import get_direct_requests
from src.intelligence.problem_insights import THEMES, extract_problem_insights
from src.storage.prospect_reviews import ensure_table as ensure_prospect_reviews, save_review
from src.storage.seed_reviews import ensure_table as ensure_seed_reviews, save_review as save_seed_review
from src.storage.insight_reviews import ensure_table as ensure_insight_reviews, save_review as save_insight_review

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DB_PATH = BASE_DIR.parent.parent / "data" / "reddit_intel.db"
SEEDS_DIR = BASE_DIR.parent.parent / "data" / "seeds"

app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")


def get_db_connection():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


@app.route("/")
def serve_index():
    return send_from_directory(str(STATIC_DIR), "index.html")


@app.route("/buyer-validation")
@app.route("/lead-dispatch")
def serve_buyer_validation():
    return send_from_directory(str(STATIC_DIR), "buyer_validation.html")


@app.route("/career-intel")
def serve_career_intel():
    return send_from_directory(str(STATIC_DIR), "career_intel.html")


@app.route("/problem-insights")
def serve_problem_insights():
    return send_from_directory(str(STATIC_DIR), "problem_insights.html")


@app.route("/api/problem-insights", methods=["GET"])
def get_problem_insights_api():
    days = max(7, min(request.args.get("days", default=90, type=int), 365))
    with closing(get_db_connection()) as conn:
        result = extract_problem_insights(conn, days)
        ensure_insight_reviews(conn)
        reviews = {(row["theme_id"], row["reddit_post_id"]): dict(row) for row in conn.execute(
            "SELECT theme_id, reddit_post_id, verdict, notes FROM insight_source_reviews"
        )}
    for insight in result["insights"]:
        relevant_authors = set()
        dismissed = 0
        for source in insight["sources"]:
            review = reviews.get((insight["id"], source["id"]))
            source["review"] = {"verdict": review["verdict"], "notes": review["notes"]} if review else None
            if review and review["verdict"] == "RELEVANT":
                relevant_authors.add(source["author"].casefold())
            if review and review["verdict"] == "NOT_RELEVANT":
                dismissed += 1
        insight["reviewed_relevant_authors"] = len(relevant_authors)
        insight["dismissed_posts"] = dismissed
        insight["evidence_level"] = (
            "HUMAN_REVIEWED_REPETITION" if len(relevant_authors) >= 2 else
            "DISMISSED" if insight["candidate_posts"] and dismissed == insight["candidate_posts"] else
            "PARTIALLY_REVIEWED" if relevant_authors or dismissed else
            "UNREVIEWED_REPETITION" if insight["independent_authors"] >= 2 else
            "SINGLE_OR_NO_SIGNAL"
        )
    return jsonify(result)


@app.route("/api/problem-insights/<theme_id>/<post_id>/review", methods=["POST"])
def update_problem_insight_review(theme_id, post_id):
    if theme_id not in THEMES:
        return jsonify({"error": "Unknown theme"}), 404
    payload = request.get_json(silent=True) or {}
    try:
        with closing(get_db_connection()) as conn:
            sources = next((item["sources"] for item in extract_problem_insights(conn, 365)["insights"]
                            if item["id"] == theme_id), [])
            if post_id not in {source["id"] for source in sources}:
                return jsonify({"error": "Post is not a current source for this theme"}), 400
            save_insight_review(conn, theme_id, post_id,
                                payload.get("verdict", ""), payload.get("notes", ""))
            conn.commit()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"status": "SAVED"})


@app.route("/api/buyer-validation/candidates", methods=["GET"])
def get_buyer_validation_candidates():
    """Retrieve 20 audited lead-dispatch candidates with diagnostics, WTP, and disruption risk."""
    enriched_path = SEEDS_DIR / "lead_candidates_enriched.json"
    if not enriched_path.exists():
        enriched_path = BASE_DIR.parent.parent / "scratch" / "lead_candidates_enriched.json"
    if enriched_path.exists():
        with open(enriched_path, "r", encoding="utf-8") as f:
            candidates = json.load(f)
    else:
        candidates = []

    with closing(get_db_connection()) as conn:
        ensure_seed_reviews(conn)
        for cand in candidates:
            row = conn.execute(
                "SELECT status, notes, amount, currency FROM seed_candidate_reviews WHERE candidate_id=?",
                (cand["id"],),
            ).fetchone()
            if row:
                cand["outcome_status"] = row["status"]
                cand["outcome_notes"] = row["notes"] or ""
                cand["outcome_amount"] = row["amount"]
                cand["outcome_currency"] = row["currency"]
        conn.commit()

    return jsonify(candidates)


@app.route("/api/buyer-validation/clusters", methods=["GET"])
def get_buyer_validation_clusters():
    """Retrieve 5 business problem clusters discovered across full corpus."""
    clusters_path = SEEDS_DIR / "business_problem_clusters.json"
    if not clusters_path.exists():
        clusters_path = BASE_DIR.parent.parent / "scratch" / "business_problem_clusters.json"
    if clusters_path.exists():
        with open(clusters_path, "r", encoding="utf-8") as f:
            clusters = json.load(f)
    else:
        clusters = []
    return jsonify(clusters)


@app.route("/api/buyer-validation/outcome", methods=["POST"])
def update_buyer_validation_outcome():
    """Save outreach outcome, feedback, and offer counter directly to SQLite."""
    payload = request.get_json() or {}
    cid = payload.get("candidate_id")
    status = payload.get("status")
    notes = payload.get("notes", "")
    amount = payload.get("amount")
    currency = payload.get("currency", "USD")

    if not isinstance(cid, str) or not cid or not status:
        return jsonify({"error": "candidate_id and status are required"}), 400
    allowed_statuses = {"DISCOVERED", "CONTACTED", "REPLIED", "OFFER_RECEIVED", "NOT_RELEVANT", "PAID", "REJECTED"}
    if status not in allowed_statuses:
        return jsonify({"error": "Unsupported outcome status"}), 400
    try:
        parsed_amount = float(amount) if amount not in (None, "") else None
    except (TypeError, ValueError):
        return jsonify({"error": "Amount must be numeric"}), 400
    if parsed_amount is not None and (not math.isfinite(parsed_amount) or parsed_amount <= 0):
        return jsonify({"error": "Amount must be positive and finite"}), 400
    if status == "PAID" and parsed_amount is None:
        return jsonify({"error": "A positive received amount is required for PAID"}), 400
    if not isinstance(notes, str) or len(notes) > 2000:
        return jsonify({"error": "Notes must be at most 2,000 characters"}), 400
    if currency not in {"USD", "INR", "EUR", "GBP"}:
        return jsonify({"error": "Unsupported currency"}), 400
    seed_path = SEEDS_DIR / "lead_candidates_enriched.json"
    if not seed_path.exists():
        return jsonify({"error": "Candidate set unavailable"}), 404
    with open(seed_path, "r", encoding="utf-8") as file:
        valid_ids = {candidate["id"] for candidate in json.load(file)}
    if cid not in valid_ids:
        return jsonify({"error": "Candidate not found"}), 404
    with closing(get_db_connection()) as conn:
        save_seed_review(conn, cid, status, notes, parsed_amount, currency)
        conn.commit()

    return jsonify({"status": "SUCCESS", "candidate_id": cid, "recorded_status": status})


@app.route("/api/stats", methods=["GET"])
def get_stats():
    """Retrieve high-level KPI metrics across tiers, competition, and conversion."""
    conn = get_db_connection()
    c = conn.cursor()

    # Tier counts
    c.execute("SELECT priority_tier, COUNT(*) FROM opportunities GROUP BY priority_tier")
    tier_counts = {row[0]: row[1] for row in c.fetchall()}

    # Action counts
    c.execute("SELECT action, COUNT(*) FROM opportunities GROUP BY action")
    action_counts = {row[0]: row[1] for row in c.fetchall()}

    # Competition counts
    c.execute("SELECT competition_level, COUNT(*) FROM opportunities GROUP BY competition_level")
    comp_counts = {row[0]: row[1] for row in c.fetchall()}

    # Total counts
    c.execute("SELECT COUNT(*) FROM opportunities")
    total_opps = c.fetchone()[0]

    c.execute("SELECT COUNT(*) FROM raw_posts")
    total_posts = c.fetchone()[0]

    # Career Intelligence stats
    c.execute("""
        SELECT COUNT(*) 
        FROM opportunities o 
        JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id 
        WHERE o.opportunity_type = 'CAREER_INTELLIGENCE' OR p.subreddit = 'developersIndia'
    """)
    career_intel_total = c.fetchone()[0]

    c.execute("""
        SELECT COUNT(*) 
        FROM opportunities o 
        JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id 
        WHERE (o.opportunity_type = 'CAREER_INTELLIGENCE' OR p.subreddit = 'developersIndia')
          AND o.action = 'OBSERVE'
    """)
    career_intel_observed = c.fetchone()[0]

    # Subreddits list with opportunity count
    c.execute("""
        SELECT p.subreddit, COUNT(o.id) as count 
        FROM opportunities o 
        JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id 
        GROUP BY p.subreddit 
        ORDER BY count DESC
    """)
    subreddits = [{"name": r[0], "count": r[1]} for r in c.fetchall()]

    conn.close()

    repo = Repository()
    funnel = repo.get_funnel_stats()

    return jsonify({
        "total_opportunities": total_opps,
        "total_posts": total_posts,
        "tiers": {
            "P1": tier_counts.get("P1", 0),
            "P2": tier_counts.get("P2", 0),
            "P3": tier_counts.get("P3", 0),
            "P4": tier_counts.get("P4", 0)
        },
        "actions": {
            "DM_NOW": action_counts.get("DM_NOW", 0),
            "RESEARCH_FIRST": action_counts.get("RESEARCH_FIRST", 0),
            "OBSERVE": action_counts.get("OBSERVE", 0),
            "IGNORE": action_counts.get("IGNORE", 0)
        },
        "competition": {
            "LOW_APPARENT": comp_counts.get("LOW_APPARENT", 0),
            "MEDIUM_APPARENT": comp_counts.get("MEDIUM_APPARENT", 0),
            "HIGH_APPARENT": comp_counts.get("HIGH_APPARENT", 0),
            "UNKNOWN": comp_counts.get("UNKNOWN", 0)
        },
        "career_intelligence": {
            "total": career_intel_total,
            "observed": career_intel_observed
        },
        "funnel": funnel,
        "subreddits": subreddits
    })


@app.route("/api/opportunities", methods=["GET"])
def get_opportunities():
    """Retrieve filtered and paginated opportunities."""
    tier = request.args.get("tier")
    action = request.args.get("action")
    comp_level = request.args.get("comp_level")
    subreddit = request.args.get("subreddit")
    track = request.args.get("track")
    search = request.args.get("search")
    page = int(request.args.get("page", 1))
    limit = int(request.args.get("limit", 24))

    conn = get_db_connection()
    c = conn.cursor()

    conditions = ["1=1"]
    params = []

    # Exclude ghost posts, deleted authors, and removed/empty stubs
    conditions.append("o.opportunity_type != 'GHOST_POST'")
    conditions.append("p.is_ghost = 0")
    conditions.append("p.author NOT IN ('[deleted]', 'AutoModerator', 'reddit')")
    conditions.append("p.body NOT IN ('[removed]', '[deleted]', '')")
    conditions.append("length(trim(p.body)) >= 40")

    days_str = request.args.get("days")
    if days_str and days_str.isdigit() and int(days_str) > 0:
        import time as _time
        conditions.append("p.created_utc >= ?")
        params.append(int(_time.time()) - (int(days_str) * 86400))

    if tier and tier.upper() != "ALL":
        conditions.append("o.priority_tier = ?")
        params.append(tier.upper())

    if action and action.upper() != "ALL":
        conditions.append("o.action = ?")
        params.append(action.upper())
        if action.upper() != "IGNORE":
            conditions.append("o.opportunity_type != 'IGNORE'")

    if comp_level and comp_level.upper() != "ALL":
        conditions.append("o.competition_level = ?")
        params.append(comp_level.upper())

    if subreddit and subreddit.lower() != "all":
        conditions.append("p.subreddit = ?")
        params.append(subreddit)

    if track:
        if track == "SIDE_GIG":
            conditions.append("(o.opportunity_type IN ('SMALL_GIG', 'FIXED_SCOPE_FREELANCE') OR o.weekend_fit IN ('WEEKEND_NOW', 'WEEKEND_POSSIBLE', 'PART_TIME'))")
        elif track == "CAREER_CONTRACT":
            conditions.append("(o.opportunity_type IN ('CONTRACT', 'FULL_TIME') OR o.weekend_fit = 'LONG_TERM')")
        elif track == "BUYER_PAIN":
            conditions.append("(o.opportunity_type = 'CLIENT_PAIN' OR o.category_bucket = 'BUSINESS_PAIN')")
        elif track == "CAREER_INTELLIGENCE":
            conditions.append("(o.opportunity_type = 'CAREER_INTELLIGENCE' OR p.subreddit = 'developersIndia')")

    if search and search.strip():
        search_term = f"%{search.strip().lower()}%"
        conditions.append("(LOWER(p.title) LIKE ? OR LOWER(p.body) LIKE ? OR LOWER(o.technical_match) LIKE ? OR LOWER(o.why_matched) LIKE ? OR LOWER(o.differentiation_angle) LIKE ?)")
        params.extend([search_term, search_term, search_term, search_term, search_term])

    where_clause = " AND ".join(conditions)

    # Count total matching
    count_sql = f"""
        SELECT COUNT(*) 
        FROM opportunities o
        JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
        WHERE {where_clause}
    """
    c.execute(count_sql, params)
    total_matching = c.fetchone()[0]

    # Query items
    offset = (page - 1) * limit
    query_sql = f"""
        SELECT o.id, o.canonical_post_id, o.intent, o.intent_confidence,
               o.technical_fit, o.commercial_signal, o.currentness, o.action,
               o.cv_match, o.category_bucket, o.overall_confidence, o.problem_summary,
               o.technical_match, o.commercial_evidence, o.weekend_fit,
               o.verification_status, o.verification_signals,
               o.competition_level, o.competition_confidence, o.applicant_count,
               o.engagement_velocity, o.competition_evidence, o.priority_tier,
               o.differentiation_angle, o.delivery_fit, o.opportunity_type,
               o.why_matched, o.recommended_next_step,
               p.title, p.subreddit, p.author, p.permalink, p.created_utc, p.score, p.num_comments,
               out.status as outcome_status, out.notes as outcome_notes, out.amount as outcome_amount
        FROM opportunities o
        JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
        LEFT JOIN outcomes out ON o.id = out.opportunity_id
        WHERE {where_clause}
        ORDER BY 
            CASE o.action WHEN 'DM_NOW' THEN 0 WHEN 'RESEARCH_FIRST' THEN 1 WHEN 'OBSERVE' THEN 2 ELSE 3 END,
            CASE o.priority_tier WHEN 'P1' THEN 0 WHEN 'P2' THEN 1 WHEN 'P3' THEN 2 ELSE 3 END,
            p.created_utc DESC
        LIMIT ? OFFSET ?
    """
    c.execute(query_sql, params + [limit, offset])
    rows = c.fetchall()

    items = []
    for r in rows:
        item = dict(r)
        # Parse JSON fields safely
        try:
            item["verification_signals"] = json.loads(item["verification_signals"]) if item.get("verification_signals") else []
        except Exception:
            item["verification_signals"] = []
        try:
            item["competition_evidence"] = json.loads(item["competition_evidence"]) if item.get("competition_evidence") else []
        except Exception:
            item["competition_evidence"] = []

        items.append(item)

    conn.close()

    return jsonify({
        "total": total_matching,
        "page": page,
        "limit": limit,
        "pages": (total_matching + limit - 1) // limit if limit else 1,
        "items": items
    })


@app.route("/api/opportunity/<opp_id>", methods=["GET"])
def get_opportunity_detail(opp_id):
    """Retrieve full opportunity profile with post body, facts, inferences, and evidence."""
    conn = get_db_connection()
    c = conn.cursor()

    c.execute("""
        SELECT o.*, 
               p.title, p.subreddit, p.author, p.permalink, p.created_utc, p.score, p.num_comments, p.body,
               out.status as outcome_status, out.notes as outcome_notes, out.amount as outcome_amount, out.currency as outcome_currency
        FROM opportunities o
        JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
        LEFT JOIN outcomes out ON o.id = out.opportunity_id
        WHERE o.id = ?
    """, (opp_id,))

    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "Opportunity not found"}), 404

    data = dict(row)

    # Parse JSON fields
    for field in ["observed_facts", "inferences", "verification_signals", "competition_evidence", "risk_flags"]:
        try:
            data[field] = json.loads(data[field]) if data.get(field) else []
        except Exception:
            data[field] = []

    # Get crosspost sources
    c.execute("SELECT subreddit, reddit_post_id FROM opportunity_sources WHERE opportunity_id = ?", (opp_id,))
    data["sources"] = [dict(s) for s in c.fetchall()]

    # Get outcome history
    c.execute("SELECT new_status, previous_status, notes, created_at FROM outcome_history WHERE opportunity_id = ? ORDER BY id DESC", (opp_id,))
    data["history"] = [dict(h) for h in c.fetchall()]

    conn.close()
    return jsonify(data)


@app.route("/api/outcome", methods=["POST"])
def update_outcome():
    """Log an outreach attempt or status update directly into SQLite."""
    payload = request.get_json() or {}
    opp_id = payload.get("opportunity_id")
    status = payload.get("status")
    notes = payload.get("notes")
    amount = payload.get("amount")
    currency = payload.get("currency", "USD")

    if not opp_id or not status:
        return jsonify({"error": "opportunity_id and status are required"}), 400

    repo = Repository()
    repo.record_outcome(
        opportunity_id=opp_id,
        status=status,
        notes=notes,
        amount=float(amount) if amount is not None and amount != "" else None,
        currency=currency
    )
    return jsonify({"status": "SUCCESS", "opportunity_id": opp_id, "current_status": status})


@app.route("/api/career/interviews", methods=["GET"])
def get_career_interviews():
    """Retrieve verified candidate interview experiences and technical question debriefs."""
    company = request.args.get("company")
    topic = request.args.get("topic")
    round_type = request.args.get("round_type")
    limit = int(request.args.get("limit", 30))

    repo = Repository()
    items = repo.get_interview_intelligence(
        company=company if company and company.lower() != "all" else None,
        topic=topic,
        round_type=round_type if round_type and round_type.lower() != "all" else None,
        limit=limit
    )
    # Filter out removed posts
    clean_items = [
        item for item in items
        if item.get("question_or_problem") not in ["[removed]", "[deleted]"]
    ]
    return jsonify({"total": len(clean_items), "interviews": clean_items})


@app.route("/api/career/referrals", methods=["GET"])
def get_career_referrals_api():
    """Retrieve employee internal referral leads."""
    company = request.args.get("company")
    skill = request.args.get("skill")
    limit = int(request.args.get("limit", 25))

    repo = Repository()
    items = repo.get_career_referrals(
        company=company if company and company.lower() != "all" else None,
        skill=skill if skill and skill.lower() != "all" else None,
        limit=limit
    )
    return jsonify({"total": len(items), "referrals": items})


@app.route("/api/career/jobs", methods=["GET"])
def get_career_jobs_api():
    """Retrieve direct hiring engineering and contract roles."""
    skill = request.args.get("skill")
    remote_only = request.args.get("remote", "").lower() in ["true", "1", "yes"]
    limit = int(request.args.get("limit", 25))

    repo = Repository()
    items = repo.get_career_opportunities(
        skill=skill if skill and skill.lower() != "all" else None,
        remote_only=remote_only,
        limit=limit
    )
    return jsonify({"total": len(items), "jobs": items})


@app.route("/api/side-hustle-models", methods=["GET"])
def get_side_hustle_models():
    """Retrieve idea hypotheses with their source posts and evidence labels."""
    models_path = SEEDS_DIR / "ranked_side_hustle_models.json"
    if not models_path.exists():
        models_path = BASE_DIR.parent.parent / "scratch" / "ranked_side_hustle_models.json"
    if models_path.exists():
        with open(models_path, "r", encoding="utf-8") as f:
            models = json.load(f)
    else:
        models = []
    with closing(get_db_connection()) as conn:
        post_count = conn.execute("SELECT COUNT(*) FROM raw_posts").fetchone()[0]
        audited = enrich_models(models, conn)
    return jsonify({"total": len(audited), "corpus_posts": post_count,
                    "method": "Source classification is heuristic; price and time fields are unvalidated scenarios.",
                    "models": audited})


@app.route("/api/alerts", methods=["GET"])
def get_speed_to_lead_alerts():
    """Retrieve live Speed-to-Lead hot deal alerts."""
    alerts_path = BASE_DIR.parent.parent / "data" / "speed_to_lead_alerts.json"
    if alerts_path.exists():
        try:
            with open(alerts_path, "r", encoding="utf-8") as f:
                alerts = json.load(f)
        except Exception:
            alerts = []
    else:
        alerts = []
    limit = int(request.args.get("limit", 20))
    return jsonify({"total": len(alerts), "alerts": alerts[:limit]})


@app.route("/api/prospects", methods=["GET"])
def get_top_prospects_api():
    """Retrieve top consultative prospects evaluated by the ProspectingEngine."""
    playbook = request.args.get("playbook")
    max_burden = request.args.get("max_burden")
    days_str = request.args.get("days")
    max_age_days = int(days_str) if days_str and days_str.isdigit() else 45
    limit = int(request.args.get("limit", 20))

    engine = ProspectingEngine()
    prospects = engine.get_top_prospects(
        limit=limit,
        playbook=playbook if playbook and playbook.upper() != "ALL" else None,
        max_burden=max_burden if max_burden and max_burden.upper() != "ALL" else None,
        max_age_days=max_age_days if max_age_days > 0 else None
    )
    with closing(get_db_connection()) as conn:
        ensure_prospect_reviews(conn)
        for item in prospects:
            review = conn.execute(
                "SELECT status, notes, paid_amount, paid_currency FROM prospect_reviews WHERE reddit_post_id=?",
                (item["reddit_post_id"],),
            ).fetchone()
            item["review"] = dict(review) if review else {"status": "NEW", "notes": ""}
    return jsonify({"total": len(prospects), "prospects": prospects})


@app.route("/api/direct-requests", methods=["GET"])
def get_direct_requests_api():
    days = request.args.get('days', type=int) or 30
    limit = request.args.get('limit', type=int) or 20
    days = max(1, min(days, 90))
    limit = max(1, min(limit, 100))
    with closing(get_db_connection()) as conn:
        items = get_direct_requests(conn, days=days, limit=limit)
        ensure_prospect_reviews(conn)
        for item in items:
            review = conn.execute(
                "SELECT status, notes, paid_amount, paid_currency FROM prospect_reviews WHERE reddit_post_id=?",
                (item['reddit_post_id'],),
            ).fetchone()
            item['review'] = dict(review) if review else {'status': 'NEW', 'notes': ''}
    return jsonify({'total': len(items), 'requests': items})


@app.route("/api/prospect-reviews/<post_id>", methods=["POST"])
def update_prospect_review(post_id):
    payload = request.get_json(silent=True) or {}
    try:
        with closing(get_db_connection()) as conn:
            save_review(conn, post_id, payload.get("status", ""),
                        payload.get("notes", ""), payload.get("paid_amount"),
                        payload.get("paid_currency", "USD"))
            conn.commit()
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"status": "SAVED", "reddit_post_id": post_id})


@app.route("/api/prospect-review-stats", methods=["GET"])
def get_prospect_review_stats():
    with closing(get_db_connection()) as conn:
        ensure_prospect_reviews(conn)
        counts = {row["status"]: row["n"] for row in conn.execute(
            "SELECT status, COUNT(*) AS n FROM prospect_reviews GROUP BY status"
        )}
        paid = {row["paid_currency"]: row["total"] for row in conn.execute(
            "SELECT paid_currency, SUM(paid_amount) AS total FROM prospect_reviews "
            "WHERE status='PAID' GROUP BY paid_currency"
        )}
    return jsonify({"statuses": counts, "paid_revenue_by_currency": paid})


@app.route("/api/research-health", methods=["GET"])
def get_research_health():
    with closing(get_db_connection()) as conn:
        latest_ingestion = conn.execute(
            "SELECT MAX(completed_at) FROM ingestion_runs WHERE status='COMPLETED'"
        ).fetchone()[0]
        has_scan_runs = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='prospect_scan_runs'"
        ).fetchone()
        latest_scan = (conn.execute("SELECT MAX(completed_at) FROM prospect_scan_runs").fetchone()[0]
                       if has_scan_runs else conn.execute("SELECT MAX(evaluated_at) FROM prospects").fetchone()[0])
        post_count = conn.execute("SELECT COUNT(*) FROM raw_posts").fetchone()[0]
        prospect_count = conn.execute("SELECT COUNT(*) FROM prospects").fetchone()[0]
    return jsonify({"latest_ingestion": latest_ingestion, "latest_prospect_scan": latest_scan,
                    "post_count": post_count, "prospect_count": prospect_count,
                    "rescan_needed": bool(latest_ingestion and (not latest_scan or str(latest_ingestion) > str(latest_scan)))})


@app.route("/api/prospect-reviews", methods=["GET"])
def get_prospect_reviews():
    """Keep contacted leads visible even after a fresh scan prunes prospects."""
    with closing(get_db_connection()) as conn:
        ensure_prospect_reviews(conn)
        rows = conn.execute("""
            SELECT v.reddit_post_id, v.status, v.notes, v.paid_amount,
                   v.paid_currency, v.updated_at, p.title, p.subreddit
            FROM prospect_reviews v
            JOIN raw_posts p ON p.reddit_post_id = v.reddit_post_id
            WHERE v.status != 'NEW'
            ORDER BY v.updated_at DESC
            LIMIT 100
        """).fetchall()
    return jsonify({"reviews": [dict(row) for row in rows]})


@app.route("/api/generate-pitch", methods=["POST"])
def generate_pitch_endpoint():
    """Generate a tailored, 1-click copy outreach proposal for any opportunity or post."""
    payload = request.get_json() or {}
    opp_id = payload.get("opportunity_id")
    post_id = payload.get("post_id")

    item = dict(payload)

    if opp_id or post_id:
        conn = get_db_connection()
        c = conn.cursor()
        target_id = opp_id or post_id

        # If ID starts with ext_, check external_jobs first
        if target_id.startswith("ext_"):
            c.execute("SELECT * FROM external_jobs WHERE id = ?", (target_id,))
            ext_row = c.fetchone()
            if ext_row:
                item.update(dict(ext_row))
                item["is_external"] = True

        if not item.get("title"):
            c.execute("""
                SELECT o.*, p.title, p.body, p.author, p.subreddit, p.permalink
                FROM opportunities o
                JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
                WHERE o.id = ? OR p.reddit_post_id = ?
            """, (target_id, target_id))
            row = c.fetchone()
            if not row:
                # Check raw_posts directly
                c.execute("SELECT * FROM raw_posts WHERE reddit_post_id = ?", (target_id,))
                raw_row = c.fetchone()
                if raw_row:
                    item.update(dict(raw_row))
                else:
                    # Final check on external_jobs
                    c.execute("SELECT * FROM external_jobs WHERE id = ?", (target_id,))
                    ext_fallback = c.fetchone()
                    if ext_fallback:
                        item.update(dict(ext_fallback))
                        item["is_external"] = True
            else:
                item.update(dict(row))
        conn.close()

    if not item.get("title"):
        return jsonify({"error": "Unable to find opportunity, external job, or title to generate pitch"}), 400

    engine = ProspectingEngine()
    pitch_result = engine.generate_pitch(item)
    return jsonify({"status": "SUCCESS", "pitch": pitch_result})


@app.route("/api/external-jobs", methods=["GET"])
def get_external_jobs_endpoint():
    """Retrieve filtered external funded jobs from JobSpy (Indeed, LinkedIn, etc.)."""
    site = request.args.get("site")
    rate_tier = request.args.get("rate_tier")
    min_hourly_str = request.args.get("min_hourly")
    query = request.args.get("query")
    limit = int(request.args.get("limit", 25))

    min_hourly = float(min_hourly_str) if min_hourly_str else None
    repo = Repository()
    jobs = repo.get_external_jobs(
        site=site,
        rate_tier=rate_tier,
        min_hourly=min_hourly,
        query=query,
        limit=limit
    )
    return jsonify({"total": len(jobs), "jobs": jobs})


def start_server(host: str = "127.0.0.1", port: int = 8765):
    """Start web dashboard server."""
    print(f"\n==================================================")
    print(f"🚀 Reddit Intelligence Opportunity Radar Web View")
    print(f"   URL: http://{host}:{port}")
    print(f"==================================================\n")
    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    start_server()
