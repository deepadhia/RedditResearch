"""Unit tests for Reddit Intel core components and Validation Experiment additions."""
import tempfile
from pathlib import Path
from datetime import datetime, timezone
from src.storage.db import init_db, get_db_connection
from src.storage.repository import Repository
from src.pipeline.filter_heuristic import HeuristicFilter
from src.pipeline.deduplicator import Deduplicator
from src.pipeline.classifier import OpportunityClassifier
from src.cli.main import rank_opportunities

def test_heuristic_vendor_detection():
    hf = HeuristicFilter()
    # Test [For Hire] prefix
    is_noise, reason = hf.is_vendor_noise("[For Hire] Full Stack Developer available for React/Node projects", "Portfolio: https://...")
    assert is_noise is True
    assert "[for hire]" in reason.lower() or "negative" in reason.lower()

    # Test seller phrase in body
    is_noise, reason = hf.is_vendor_noise("Web development services", "Hello, I am a freelancer with 5 years experience...")
    assert is_noise is True
    assert "Seller phrase" in reason

    # Test clean hiring post
    is_noise, _ = hf.is_vendor_noise("[Hiring] Seeking Senior Node.js backend developer for payment API", "We are a small business looking to hire...")
    assert is_noise is False

def test_deduplicator():
    dedup = Deduplicator()
    post1 = {
        "reddit_post_id": "abc1",
        "author": "tech_recruiter_99",
        "title": "[Hiring] Senior React and Node.js Developer (Remote)",
        "body": "We need a full-time backend engineer to maintain our PostgreSQL and AWS microservices."
    }
    post2 = {
        "reddit_post_id": "abc2",
        "author": "tech_recruiter_99",
        "title": "Senior React and Node.js Developer [Remote]",
        "body": "We need a full-time backend engineer to maintain our PostgreSQL and AWS microservices."
    }
    assert dedup.are_posts_duplicate(post1, post2) is True

def test_classifier_intent_and_fit():
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())
    post = {
        "reddit_post_id": "job_123",
        "subreddit": "hiredev",
        "author": "tech_lead_john",
        "title": "[Hiring] Looking for Fullstack Engineer (React, Node, PostgreSQL) - $60/hr",
        "body": "We need someone to build an internal dashboard connecting our REST APIs. Budget is $60/hr. Our company website is https://example.com",
        "created_utc": now_ts - 86400  # 1 day ago (C1)
    }
    opp = clf.classify(post, semantic_score=0.85)

    assert opp["intent"] == "A"
    assert opp["technical_fit"] == "S1"
    assert opp["commercial_signal"] == "P1"
    assert opp["currentness"] == "C1"
    assert opp["action"] in ["DM_NOW", "RESEARCH_FIRST"]
    assert len(opp["observed_facts"]) > 0
    assert opp["cv_match"] == "CV_MATCH_STRONG"
    assert opp["delivery_fit"] == "CAN_DELIVER"

# =========================================================================
# REQUIRED VALIDATION EXPERIMENT TEST CASES A THROUGH H
# =========================================================================

def test_case_a_small_gig_weekend_task():
    """Case A: $200 API concurrency task -> SMALL_GIG -> WEEKEND_NOW -> CORE -> CAN_DELIVER"""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())
    post = {
        "reddit_post_id": "case_a_post",
        "subreddit": "hiredev",
        "author": "api_founder",
        "title": "[Hiring] $200 for Node.js API concurrency & rate-limiting fix",
        "body": "Need a backend developer to debug our Express and Node.js API rate-limiting within 48h. Fixed budget is $200.",
        "created_utc": now_ts - 3600
    }
    opp = clf.classify(post)

    assert opp["opportunity_type"] == "SMALL_GIG"
    assert opp["weekend_fit"] == "WEEKEND_NOW"
    assert opp["cv_match"] == "CV_MATCH_STRONG"
    assert opp["delivery_fit"] == "CAN_DELIVER"
    assert opp["action"] == "DM_NOW"
    assert opp["competition_signal"] == "LOWER_APPARENT"

def test_case_b_fixed_scope_freelance_mvp():
    """Case B: $1,000 React/Next.js MVP -> FIXED_SCOPE_FREELANCE -> WEEKEND_POSSIBLE"""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())
    post = {
        "reddit_post_id": "case_b_post",
        "subreddit": "forhire",
        "author": "startup_guy_22",
        "title": "[Hiring] $1,000 React/Next.js MVP with Stripe billing",
        "body": "Looking for a full stack engineer to build our v1 MVP using Next.js, Node.js, and Stripe payments. Estimated 25-30 hours work.",
        "created_utc": now_ts - 7200
    }
    opp = clf.classify(post)

    assert opp["opportunity_type"] == "FIXED_SCOPE_FREELANCE"
    assert opp["weekend_fit"] == "WEEKEND_POSSIBLE"
    assert opp["cv_match"] == "CV_MATCH_STRONG"
    assert opp["delivery_fit"] == "CAN_DELIVER"
    assert opp["action"] == "DM_NOW"

def test_case_c_contract_role():
    """Case C: $2,500/month Node/React contract -> CONTRACT -> not weekend (LONG_TERM)"""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())
    post = {
        "reddit_post_id": "case_c_post",
        "subreddit": "forhire",
        "author": "agency_partner",
        "title": "[Hiring] Node.js and React Developer - $2,500/month dedicated contract",
        "body": "We are seeking a full-time 40 hours per week developer for an ongoing remote contract.",
        "created_utc": now_ts - 10000
    }
    opp = clf.classify(post)

    assert opp["opportunity_type"] == "CONTRACT"
    assert opp["weekend_fit"] == "LONG_TERM"  # 40 hours/week, ongoing remote contract is LONG_TERM
    assert opp["cv_match"] == "CV_MATCH_STRONG"
    assert opp["delivery_fit"] == "CAN_DELIVER"

def test_long_term_hourly_contract_disqualified_from_weekend():
    """Verify that a $35-50/hr contract requiring 6+ months / long term is classified as LONG_TERM, not WEEKEND_NOW."""
    clf = OpportunityClassifier()
    post = {
        "reddit_post_id": "opp_1wixqmr",
        "subreddit": "forhire",
        "author": "agency_lead",
        "title": "[Hiring] Remote Full-Stack Developer — React / Node.js / Python — $35–$50/hr",
        "body": "Looking for a seasoned developer. Duration: 6+ months / long-term. 7+ years preferred. 20-30 hours per week.",
        "created_utc": 1727500000
    }
    opp = clf.classify(post)
    assert opp["weekend_fit"] == "LONG_TERM"
    assert opp["weekend_fit"] != "WEEKEND_NOW"

def test_case_d_equity_only():
    """Case D: equity-only founder role -> low commercial priority (P3, risk_flag: equity_only)"""
    clf = OpportunityClassifier()
    post = {
        "reddit_post_id": "case_d_post",
        "subreddit": "SaaS",
        "author": "visionary_founder",
        "title": "[Hiring] Technical Co-founder for SaaS (Equity only, unpaid until seed round)",
        "body": "Offering 20% sweat equity. No salary initially. Build our backend in Node.",
        "created_utc": 1727500000
    }
    opp = clf.classify(post)

    assert opp["commercial_signal"] == "P3"
    assert "equity_only" in opp["risk_flags"]
    assert opp["action"] != "DM_NOW"

def test_case_e_developers_india_career_intelligence():
    """Case E: developersIndia salary discussion -> CAREER_INTELLIGENCE"""
    clf = OpportunityClassifier()
    post = {
        "reddit_post_id": "case_e_post",
        "subreddit": "developersIndia",
        "author": "curious_dev_delhi",
        "title": "What is the typical salary for 3 YOE Node.js/Express developer in Bangalore?",
        "body": "I currently make 12 LPA. With 2 months notice period, is 20 LPA realistic for a switch?",
        "created_utc": 1727500000
    }
    opp = clf.classify(post)

    assert opp["opportunity_type"] == "CAREER_INTELLIGENCE"
    assert opp["action"] == "OBSERVE"

def test_case_f_unrealistic_scope_scam_filter():
    """Case F: 'build Uber clone for $100' -> suspicious / unrealistic scope risk flag"""
    clf = OpportunityClassifier()
    post = {
        "reddit_post_id": "case_f_post",
        "subreddit": "forhire",
        "author": "shady_client",
        "title": "[Hiring] Build an Uber clone mobile and web app for $100",
        "body": "Need full Uber clone with real-time tracking, driver/rider app, backend, and Stripe. Budget is $100 fixed.",
        "created_utc": 1727500000
    }
    opp = clf.classify(post)

    assert opp["verification_status"] == "SUSPICIOUS"
    assert "unrealistic_scope_for_budget" in opp["risk_flags"]
    assert opp["action"] == "IGNORE"

def test_case_g_zero_budget():
    """Case G: '$0 budget' -> NOT paid opportunity (P3)"""
    clf = OpportunityClassifier()
    post = {
        "reddit_post_id": "case_g_post",
        "subreddit": "forhire",
        "author": "student_lead",
        "title": "[Hiring] Need Node developer for project, budget $0",
        "body": "This is volunteer work for your portfolio.",
        "created_utc": 1727500000
    }
    opp = clf.classify(post)

    assert opp["commercial_signal"] == "P3"
    assert opp["action"] == "IGNORE"

def test_case_h_malformed_for_hire_vendor_noise():
    """Case H: 'for hire]' malformed vendor post -> NOT hiring opportunity (vendor noise)"""
    clf = OpportunityClassifier()
    post = {
        "reddit_post_id": "case_h_post",
        "subreddit": "forhire",
        "author": "freelance_coder_raj",
        "title": "for hire] Full-stack Node and React Developer ready for hire",
        "body": "Hire me for web development. My rate is $30/hr.",
        "created_utc": 1727500000
    }
    opp = clf.classify(post)

    assert opp["intent"] == "E"
    assert opp["action"] == "IGNORE"
    assert opp["category_bucket"] == "NOISE"

# =========================================================================
# OUTCOME TRANSITIONS & RANKING TESTS
# =========================================================================

def test_outcome_transitions_and_history():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = Path(tmp.name)

    try:
        init_db(db_path)
        repo = Repository(str(db_path))

        opp = {
            "id": "opp_test_outcome",
            "canonical_post_id": "p_test",
            "intent": "A",
            "intent_confidence": 0.9,
            "technical_fit": "S1",
            "technical_confidence": 0.9,
            "commercial_signal": "P1",
            "commercial_confidence": 0.9,
            "currentness": "C1",
            "action": "DM_NOW",
            "cv_match": "CV_MATCH_STRONG",
            "overall_confidence": 0.9,
            "problem_summary": "Test gig",
            "recommended_next_step": "Reach out"
        }
        # First save raw post then opportunity
        raw = [{
            "reddit_post_id": "p_test",
            "subreddit": "hiredev",
            "author": "tester",
            "title": "API task",
            "body": "$200",
            "created_utc": 1727500000,
            "permalink": "/r/hiredev/p_test"
        }]
        repo.insert_raw_posts_batch(raw)
        repo.save_opportunity(opp)

        # 1. DISCOVERED -> CONTACTED
        repo.record_outcome("opp_test_outcome", "CONTACTED", notes="Sent DM via Reddit")
        # 2. CONTACTED -> REPLIED
        repo.record_outcome("opp_test_outcome", "REPLIED", notes="Client responded positively")
        # 3. REPLIED -> CALL_SCHEDULED
        repo.record_outcome("opp_test_outcome", "CALL_SCHEDULED", notes="Call set for Sunday 2 PM")
        # 4. CALL_SCHEDULED -> PAID
        repo.record_outcome("opp_test_outcome", "PAID", amount=200.0, currency="USD", notes="Project paid in full")

        # Verify outcomes table current state
        with repo._conn() as conn:
            cur = conn.execute("SELECT status, previous_status, amount, currency FROM outcomes WHERE opportunity_id = 'opp_test_outcome'")
            row = cur.fetchone()
            assert row["status"] == "PAID"
            assert row["previous_status"] == "CALL_SCHEDULED"
            assert row["amount"] == 200.0

            # Verify history log contains 4 entries
            hist = conn.execute("SELECT previous_status, new_status, notes FROM outcome_history WHERE opportunity_id = 'opp_test_outcome' ORDER BY id ASC").fetchall()
            assert len(hist) == 4
            assert hist[0]["new_status"] == "CONTACTED"
            assert hist[1]["previous_status"] == "CONTACTED"
            assert hist[1]["new_status"] == "REPLIED"
            assert hist[2]["new_status"] == "CALL_SCHEDULED"
            assert hist[3]["new_status"] == "PAID"
    finally:
        try:
            if db_path.exists():
                db_path.unlink()
        except PermissionError:
            pass

def test_personal_action_ranking_prevents_ml_bias():
    """Verify that a $5,000 ML project ranks below a $500 deliverable API task."""
    api_gig = {
        "id": "opp_api",
        "cv_match": "CV_MATCH_STRONG",
        "delivery_fit": "CAN_DELIVER",
        "commercial_signal": "P1",
        "weekend_fit": "WEEKEND_NOW",
        "verification_status": "VERIFIED",
        "competition_signal": "LOWER_APPARENT",
        "created_utc": 100
    }
    ml_project = {
        "id": "opp_ml",
        "cv_match": "CV_MATCH_OUTSIDE",
        "delivery_fit": "OUTSIDE_SCOPE",
        "commercial_signal": "P1",
        "weekend_fit": "NOT_FEASIBLE",
        "verification_status": "VERIFIED",
        "competition_signal": "HIGH_APPARENT",
        "created_utc": 200
    }

    ranked = rank_opportunities([ml_project, api_gig])
    assert ranked[0]["id"] == "opp_api"
    assert ranked[1]["id"] == "opp_ml"

def test_referral_offering_vs_seeking():
    """Verify that insider offering a referral is REFERRAL, while candidate asking for one is CAREER_INTELLIGENCE."""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())

    # 1. Insider offering referral
    post_offer = {
        "reddit_post_id": "ref_offer_1",
        "subreddit": "developersIndia",
        "author": "tech_lead_google",
        "title": "Openings at my company for Backend Engineers (Node.js/React). DM for referral!",
        "body": "We have openings for SDE2 and Senior SDE. If you have 3+ YOE in Node.js, Express, and PostgreSQL, send your resume.",
        "created_utc": now_ts - 3600
    }
    opp_offer = clf.classify(post_offer)
    assert opp_offer["opportunity_type"] == "REFERRAL"
    assert opp_offer["action"] == "DM_NOW"

    # 1b. Insider offering referral for adjacent/specialized tech (outside narrow Node/React CV)
    post_offer_ai = {
        "reddit_post_id": "ref_offer_ai",
        "subreddit": "developersIndia",
        "author": "wissen_lead",
        "title": "[Referrals open] Top Tech — AI/ML and Cloud roles (Bengaluru)",
        "body": "I work at Wissen and can refer candidates for AI Implementation Engineer (₹16–26 LPA) and Cloud Head.",
        "created_utc": now_ts - 3600
    }
    opp_offer_ai = clf.classify(post_offer_ai)
    assert opp_offer_ai["opportunity_type"] == "REFERRAL"
    assert opp_offer_ai["action"] in ["DM_NOW", "RESEARCH_FIRST"]
    assert opp_offer_ai["priority_tier"] in ["P1", "P2"]

    # 2. Candidate seeking referral
    post_seeking = {
        "reddit_post_id": "ref_seek_1",
        "subreddit": "developersIndia",
        "author": "job_hunter_42",
        "title": "Seeking a Referral for Nike Software Engineer II Role | Node.js Backend",
        "body": "Can anyone please refer me for the SDE2 role at Nike? Job ID is 12345. My resume matches Node and AWS.",
        "created_utc": now_ts - 3600
    }
    opp_seeking = clf.classify(post_seeking)
    assert opp_seeking["opportunity_type"] == "CAREER_INTELLIGENCE"
    assert opp_seeking["action"] == "OBSERVE"

def test_annual_salary_routed_to_full_time_and_long_term():
    """Verify that annual salaries (/yr, k/yr) are routed to FULL_TIME and LONG_TERM."""
    clf = OpportunityClassifier()
    post = {
        "reddit_post_id": "annual_post_1",
        "subreddit": "forhire",
        "author": "talent_sourcer",
        "title": "[HIRING] Remote Software Engineer, New Grad – $180K - $250K/yr",
        "body": "Role: Full-stack engineer. Tech: Node.js, React. Compensation: $180k-$250k per year.",
        "created_utc": 1727500000
    }
    opp = clf.classify(post)
    assert opp["opportunity_type"] == "FULL_TIME"
    assert opp["weekend_fit"] == "LONG_TERM"

def test_weekend_possible_bounded_vs_recurring_part_time():
    """Verify that bounded deliverables get WEEKEND_POSSIBLE while recurring hours get PART_TIME."""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())

    # Bounded deliverable: $800 MVP, 20 hours, 10 days
    post_bounded = {
        "reddit_post_id": "bounded_mvp_1",
        "subreddit": "forhire",
        "author": "founder_tom",
        "title": "[Hiring] Build API integration & dashboard MVP for $800 (10 days)",
        "body": "Need a developer to build an integration with Stripe and Node.js. Fixed scope MVP, estimated 20 hours of work, deliver within 10 days.",
        "created_utc": now_ts - 7200
    }
    opp_bounded = clf.classify(post_bounded)
    assert opp_bounded["weekend_fit"] == "WEEKEND_POSSIBLE"

    # Recurring weekly engagement: 20 hours/week, $800/month
    post_recurring = {
        "reddit_post_id": "recurring_1",
        "subreddit": "forhire",
        "author": "agency_lead",
        "title": "[Hiring] Looking for Node developer for 20 hours/week, $800/month",
        "body": "Need ongoing developer support for 20 hours/week every week.",
        "created_utc": now_ts - 7200
    }
    opp_recurring = clf.classify(post_recurring)
    assert opp_recurring["weekend_fit"] == "PART_TIME"

def test_weekend_review_for_bounded_freelance_without_timeline():
    """Verify that fixed-scope freelance with stack match but unspecified timeline receives REVIEW."""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())
    post = {
        "reddit_post_id": "review_gig_1",
        "subreddit": "forhire",
        "author": "client_dan",
        "title": "[Hiring] Build custom Node.js webhook handler for our app",
        "body": "Looking for a backend dev with Node and Express to build our webhook listener. Scope is fixed, paid per deliverable.",
        "created_utc": now_ts - 3600
    }
    opp = clf.classify(post)
    assert opp["opportunity_type"] == "FIXED_SCOPE_FREELANCE"
    assert opp["weekend_fit"] == "REVIEW"
    assert opp["action"] == "RESEARCH_FIRST"

# =========================================================================
# COMPETITION INTELLIGENCE v2 & PRIORITY TIER TEST CASES
# =========================================================================

def test_applicant_signal_independent_of_comments():
    """Verify that comments != applicants. 25 comments does not manufacture 25 applicants."""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())

    # Post with 25 comments but no applicant statement in body
    post_high_comments = {
        "reddit_post_id": "comm_post_1",
        "subreddit": "developers_hire",
        "author": "dev_lead",
        "title": "[Hiring] Node.js backend developer for $500 project",
        "body": "We need a Node.js engineer to build our payment API.",
        "num_comments": 25,
        "created_utc": now_ts - 7200
    }
    opp1 = clf.classify(post_high_comments)
    assert opp1["applicant_count"] is None
    assert any("25 comments in" in ev for ev in opp1["competition_evidence"])

    # Post with 2 comments but explicit text: '150 applicants already'
    post_explicit_appl = {
        "reddit_post_id": "appl_post_1",
        "subreddit": "developers_hire",
        "author": "recruiter_rob",
        "title": "[Hiring] Senior React and TypeScript developer ($1,000)",
        "body": "Update: we have received 150 applicants already, reviewing submissions now.",
        "num_comments": 2,
        "created_utc": now_ts - 7200
    }
    opp2 = clf.classify(post_explicit_appl)
    assert opp2["applicant_count"] == 150
    assert opp2["competition_level"] == "HIGH_APPARENT"
    assert opp2["competition_confidence"] == "HIGH"

def test_competition_phrase_detection_and_staleness():
    """Verify phrase detection for 'tons of DMs' (flood) and 'position filled' (stale)."""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())

    # High competition phrase
    post_flood = {
        "reddit_post_id": "flood_post_1",
        "subreddit": "hiredev",
        "author": "founder_amy",
        "title": "[Hiring] Need someone to fix our Postgres queries ($300)",
        "body": "EDIT: Got flooded with messages, please only apply if you have 5+ years experience.",
        "num_comments": 3,
        "created_utc": now_ts - 3600
    }
    opp_flood = clf.classify(post_flood)
    assert opp_flood["competition_level"] == "HIGH_APPARENT"
    assert opp_flood["competition_confidence"] == "HIGH"
    assert any("flooded" in ev.lower() for ev in opp_flood["competition_evidence"])

    # Closed / Stale phrase
    post_closed = {
        "reddit_post_id": "closed_post_1",
        "subreddit": "developers_hire",
        "author": "founder_bob",
        "title": "[Hiring] [Closed] React frontend fix ($150)",
        "body": "Thank you all, position filled! Found someone.",
        "num_comments": 5,
        "created_utc": now_ts - 3600
    }
    opp_closed = clf.classify(post_closed)
    assert opp_closed["priority_tier"] == "P4"
    assert opp_closed["action"] == "IGNORE"
    assert "closed" in opp_closed["recommended_next_step"].lower() or "filled" in opp_closed["recommended_next_step"].lower()

def test_historical_age_reproducibility():
    """Verify that post age and velocity are computed relative to reference/snapshot timestamp."""
    clf = OpportunityClassifier()
    base_ts = 1700000000  # fixed historical timestamp

    post = {
        "reddit_post_id": "hist_post_1",
        "subreddit": "developers_hire",
        "author": "client_hist",
        "title": "[Hiring] $200 for Node.js API concurrency fix",
        "body": "Need an expert to fix rate-limiting and concurrency.",
        "created_utc": base_ts,
        "num_comments": 4,
        "last_seen_at": base_ts + 7200  # Exactly 2.0 hours after creation
    }

    # Should compute post_age = 2.0h, velocity = 2.0/hr
    opp = clf.classify(post)
    assert opp["engagement_velocity"] == 2.0
    assert any("4 comments in 2.0h (velocity: 2.0/hr)" in ev for ev in opp["competition_evidence"])

def test_p1_to_p4_priority_tier_assignment():
    """Verify that priority tiers P1 through P4 correctly map fit, competition, and differentiation."""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())

    # P1: Strong fit + Low competition on niche board
    post_p1 = {
        "reddit_post_id": "p1_post",
        "subreddit": "developers_hire",
        "author": "tech_client",
        "title": "[Hiring] $400 for Node.js API integration",
        "body": "Looking for a Node and Express developer. Fixed budget $400.",
        "num_comments": 1,
        "created_utc": now_ts - 10800  # 3h old
    }
    opp_p1 = clf.classify(post_p1)
    assert opp_p1["competition_level"] == "LOW_APPARENT"
    assert opp_p1["priority_tier"] == "P1"
    assert opp_p1["action"] == "DM_NOW"

    # P2: Strong fit + Unknown/fresh competition
    post_p2 = {
        "reddit_post_id": "p2_post",
        "subreddit": "devjobs",
        "author": "recruiter_dan",
        "title": "[Hiring] React and TypeScript Engineer for remote contract ($60/hr)",
        "body": "Looking for a full-stack engineer with React and TypeScript for an ongoing remote contract.",
        "num_comments": 0,
        "created_utc": now_ts - 600  # 10 minutes old
    }
    opp_p2 = clf.classify(post_p2)
    assert opp_p2["competition_level"] == "UNKNOWN"
    assert opp_p2["priority_tier"] == "P2"
    assert opp_p2["action"] == "DM_NOW"

    # P3: Strong fit + High competition BUT clear differentiation angle (Stripe webhooks)
    post_p3 = {
        "reddit_post_id": "p3_post",
        "subreddit": "forhire",
        "author": "busy_founder",
        "title": "[Hiring] $1,000 for Stripe webhook architecture & Node billing MVP (10 days)",
        "body": "Looking for an expert to architect our Stripe webhook idempotency, billing subscriptions, and Node backend MVP within 10 days. Estimated 20 hours.",
        "num_comments": 20,
        "created_utc": now_ts - 7200
    }
    opp_p3 = clf.classify(post_p3)
    assert opp_p3["competition_level"] == "HIGH_APPARENT"
    assert opp_p3["differentiation_angle"] is not None
    assert opp_p3["priority_tier"] == "P3"
    assert opp_p3["action"] == "DM_NOW"  # Differentiated P3 remains eligible for DM_NOW!

    # P4: High competition WITHOUT differentiation
    post_p4 = {
        "reddit_post_id": "p4_post",
        "subreddit": "forhire",
        "author": "generic_client",
        "title": "[Hiring] Full stack developer wanted ($2,000)",
        "body": "Need a general full stack developer for our website.",
        "num_comments": 35,
        "created_utc": now_ts - 7200
    }
    opp_p4 = clf.classify(post_p4)
    assert opp_p4["competition_level"] == "HIGH_APPARENT"
    assert opp_p4["differentiation_angle"] is None
    assert opp_p4["priority_tier"] == "P4"
    assert opp_p4["action"] != "DM_NOW"


def test_discussions_and_pain_points_never_assigned_p1_p2_p3():
    """Verify that discussions (intent D), tutorials, and pain points (intent C) default to P4 regardless of CV match."""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())

    # Technical discussion in developersIndia with Python, Node, Fastify keywords
    post_discussion = {
        "reddit_post_id": "disc_post_1",
        "subreddit": "developersIndia",
        "author": "curious_dev",
        "title": "Why Fastify and Redis are better than Express for high scale microservices",
        "body": "Here is an architectural breakdown of Node, Fastify, Redis caching, and webhook idempotency at scale.",
        "num_comments": 4,
        "created_utc": now_ts - 3600
    }
    opp_disc = clf.classify(post_discussion)
    assert opp_disc["intent"] in ["D", "C"]
    assert opp_disc["priority_tier"] == "P4"
    assert opp_disc["action"] != "DM_NOW"

    # Business pain post in SaaS
    post_pain = {
        "reddit_post_id": "pain_post_1",
        "subreddit": "SaaS",
        "author": "struggling_founder",
        "title": "Struggling with billing reconciliation and manual invoices",
        "body": "We spend 10 hours every week manually checking invoices and Stripe sync errors.",
        "num_comments": 2,
        "created_utc": now_ts - 7200
    }
    opp_pain = clf.classify(post_pain)
    assert opp_pain["intent"] == "C"
    assert opp_pain["priority_tier"] == "P4"
    assert opp_pain["action"] != "DM_NOW"


def test_prospecting_engine_decision_and_effort_metrics():
    """Verify ProspectingEngine identifies operational bottlenecks, matches playbooks, and computes effort/hourly rate."""
    from src.intelligence.prospecting_engine import ProspectingEngine
    engine = ProspectingEngine()

    # Post matching Playbook 4 (Lead Triage Pipeline)
    hvac_post = {
        "reddit_post_id": "hvac_test_1",
        "subreddit": "smallbusiness",
        "author": "contractor_mike",
        "title": "HVAC company losing emergency repair leads due to slow response times",
        "body": "We are struggling with lead follow-up. Inbound booking requests sit in our Gmail inbox for hours and leads hire competitors. This manual bottleneck is bleeding revenue.",
        "created_utc": 1787640000,
        "permalink": "/r/smallbusiness/comments/hvac_test_1"
    }

    prospect = engine.evaluate_post(hvac_post)
    assert prospect is not None
    assert prospect["matched_playbook"] == "PLAYBOOK_4_LEAD_TRIAGE_PIPELINE"
    assert prospect["maintenance_burden"] == "LOW"
    assert prospect["ongoing_monthly_hours"] <= 5
    assert prospect["effective_hourly_rate"] >= 75.0
    assert "78% of service customers hire the first responder" in prospect["recommended_diagnostic"]

    # Reject vendor noise [For Hire]
    seller_post = {
        "reddit_post_id": "seller_test_1",
        "subreddit": "smallbusiness",
        "author": "agency_spammer",
        "title": "[For Hire] Full Stack Developer available for n8n automations",
        "body": "I can build your websites and workflows for $15/hr.",
        "created_utc": 1787640000
    }
    assert engine.evaluate_post(seller_post) is None


def test_classifier_calibration_automation_gating_regression_cases():
    """Verify that automation/n8n is an orchestration layer gated by business problem + engineering depth:
    Case 1: 'n8n workflow to automate my personal Notion tasks' -> S2
    Case 2: 'n8n + webhook + Postgres + Stripe for lead qualification system' -> S1
    Case 3: 'Node.js API + Postgres backend for existing SaaS' -> S1
    Case 4: 'Build me an AI agent using n8n' (no concrete business requirement) -> S2 or noise
    """
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())

    # Case 1: n8n workflow for personal Notion tasks -> S2 (ADJACENT_HIGH_VALUE)
    post1 = {
        "reddit_post_id": "reg_case_1",
        "subreddit": "n8n",
        "author": "hobby_user",
        "title": "n8n workflow to automate my personal Notion tasks",
        "body": "Looking for help setting up an n8n workflow to sync my daily personal habits and tasks to Notion.",
        "created_utc": now_ts - 3600
    }
    opp1 = clf.classify(post1)
    assert opp1["technical_fit"] == "S2"
    assert opp1["cv_match"] == "CV_MATCH_PARTIAL"
    assert opp1["delivery_fit"] == "CAN_DELIVER_WITH_ADJACENT_LEARNING"

    # Case 2: n8n + webhook + Postgres + Stripe for lead qualification system -> S1 (PRIMARY_CORE_TECH)
    post2 = {
        "reddit_post_id": "reg_case_2",
        "subreddit": "n8n",
        "author": "sales_lead_founder",
        "title": "[Hiring] n8n + webhook + Postgres + Stripe for lead qualification system",
        "body": "We need an n8n lead qualification system connecting incoming webhooks to Postgres and checking Stripe customer status.",
        "created_utc": now_ts - 3600
    }
    opp2 = clf.classify(post2)
    assert opp2["technical_fit"] == "S1"
    assert opp2["cv_match"] == "CV_MATCH_STRONG"
    assert opp2["delivery_fit"] == "CAN_DELIVER"

    # Case 3: Node.js API + Postgres backend for existing SaaS -> S1 (PRIMARY_CORE_TECH)
    post3 = {
        "reddit_post_id": "reg_case_3",
        "subreddit": "forhire",
        "author": "saas_founder_mike",
        "title": "[Hiring] Node.js API + Postgres backend for existing SaaS",
        "body": "Need an experienced backend developer to maintain our Node.js REST API and Postgres database for our B2B SaaS.",
        "created_utc": now_ts - 3600
    }
    opp3 = clf.classify(post3)
    assert opp3["technical_fit"] == "S1"
    assert opp3["cv_match"] == "CV_MATCH_STRONG"
    assert opp3["delivery_fit"] == "CAN_DELIVER"

    # Case 4: Build me an AI agent using n8n (no concrete business/system requirement) -> S2 (or noise)
    post4 = {
        "reddit_post_id": "reg_case_4",
        "subreddit": "n8n",
        "author": "vague_prompter",
        "title": "Build me an AI agent using n8n",
        "body": "Looking for someone to build me an AI agent using n8n. Let me know what you can do.",
        "created_utc": now_ts - 3600
    }
    opp4 = clf.classify(post4)
    assert opp4["technical_fit"] == "S2"
    assert opp4["technical_fit"] != "S1"


def test_buyer_validation_web_endpoints(tmp_path, monkeypatch):
    """Verify buyer validation UI page and API endpoints operate correctly."""
    import src.web.server as web_server
    db_path = tmp_path / "test_buyer_val.db"
    init_db(db_path)
    monkeypatch.setattr(web_server, "DB_PATH", db_path)
    monkeypatch.setattr(web_server, "Repository", lambda: Repository(db_path))

    client = web_server.app.test_client()

    # 1. HTML view
    res = client.get("/buyer-validation")
    assert res.status_code == 200
    assert b"Lead Dispatch Validation Lab" in res.data
    assert b"Observed Market Facts" in res.data

    # 2. Candidates API
    res_cand = client.get("/api/buyer-validation/candidates")
    assert res_cand.status_code == 200
    candidates = res_cand.get_json()
    assert len(candidates) >= 15
    # Verify candidate structure
    first = candidates[0]
    assert "id" in first
    assert "title" in first
    assert "process" in first
    assert "wtp" in first
    assert "disruption_risk" in first

    # 3. Clusters API
    res_clust = client.get("/api/buyer-validation/clusters")
    assert res_clust.status_code == 200
    clusters = res_clust.get_json()
    assert len(clusters) >= 3

    # 4. Outcome recording API
    res_out = client.post("/api/buyer-validation/outcome", json={
        "candidate_id": "1wk9v1q",
        "status": "CONTACTED",
        "notes": "Sent diagnostic draft to RouteWorkz",
        "amount": 1200.0
    })
    assert res_out.status_code == 200
    assert res_out.get_json()["status"] == "SUCCESS"


def test_pitch_generator_archetypes():
    """Verify that ProspectingEngine generates specialized pitches for all 3 archetypes."""
    from src.intelligence.prospecting_engine import ProspectingEngine
    engine = ProspectingEngine()

    # 1. Direct Hiring Post
    hiring_item = {
        "title": "[HIRING] Remote Backend Developer (Node.js/PostgreSQL) - $3,000/mo",
        "body": "Need a developer to maintain our APIs and background jobs.",
        "author": "tech_lead_alex",
        "subreddit": "forhire",
        "opportunity_type": "CONTRACT",
        "intent": "A",
        "commercial_signal": "P1"
    }
    pitch_hiring = engine.generate_pitch(hiring_item)
    assert pitch_hiring["archetype"] == "DIRECT_HIRING"
    assert "tech_lead_alex" in pitch_hiring["pitch_text"]
    assert "TypeScript/Node/Python" in pitch_hiring["pitch_text"] or "Node.js" in pitch_hiring["pitch_text"]

    # 2. Employee Referral Post
    referral_item = {
        "title": "[Referrals open] Top Tech MNC — India roles",
        "body": "I can refer candidates for SDE2 and Backend roles.",
        "author": "insider_raj",
        "subreddit": "developersIndia",
        "opportunity_type": "REFERRAL"
    }
    pitch_ref = engine.generate_pitch(referral_item)
    assert pitch_ref["archetype"] == "EMPLOYEE_REFERRAL"
    assert "insider_raj" in pitch_ref["pitch_text"]
    assert "referral" in pitch_ref["pitch_text"].lower()

    # 3. Consultative Buyer Pain Post
    pain_item = {
        "title": "Our dental clinic misses 30% of calls and loses new patients every week",
        "body": "We struggle with slow response and manual intake spreadsheets.",
        "author": "clinic_manager_sarah",
        "subreddit": "smallbusiness",
        "opportunity_type": "CLIENT_PAIN"
    }
    pitch_pain = engine.generate_pitch(pain_item)
    assert pitch_pain["archetype"] == "CONSULTATIVE_BUYER_PAIN"
    assert "clinic_manager_sarah" in pitch_pain["pitch_text"]
    assert "turnkey" in pitch_pain["pitch_text"].lower() or "sla" in pitch_pain["pitch_text"].lower()


def test_career_intel_and_side_hustle_web_endpoints():
    """Verify Career Intelligence & Side Hustle endpoints function properly."""
    from src.web.server import app
    client = app.test_client()

    # HTML route
    res_html = client.get("/career-intel")
    assert res_html.status_code == 200
    assert b"Career & Side-Hustle Hub" in res_html.data

    # Side-hustle models API
    res_models = client.get("/api/side-hustle-models")
    assert res_models.status_code == 200
    models_data = res_models.get_json()
    assert models_data["total"] >= 8

    # Interviews API
    res_int = client.get("/api/career/interviews?limit=5")
    assert res_int.status_code == 200
    assert "interviews" in res_int.get_json()

    # Referrals API
    res_ref = client.get("/api/career/referrals?limit=5")
    assert res_ref.status_code == 200
    assert "referrals" in res_ref.get_json()

    # Dynamic Pitch Generation API
    res_pitch = client.post("/api/generate-pitch", json={
        "title": "[Hiring] n8n developer for automated triage",
        "author": "automation_buyer",
        "subreddit": "n8n",
        "opportunity_type": "CONTRACT"
    })
    assert res_pitch.status_code == 200
    data = res_pitch.get_json()
    assert data["status"] == "SUCCESS"
    assert "pitch" in data
    assert "automation_buyer" in data["pitch"]["pitch_text"]


def test_ghost_and_bot_filtering():
    """Verify ghost posts, wiped bodies, and bot scams are detected and rejected."""
    hf = HeuristicFilter()

    # 1. Deleted/removed body
    is_ghost, reason = hf.is_ghost_or_deleted("Looking for dev", "[removed]", "john_doe")
    assert is_ghost is True
    assert "removed or deleted" in reason.lower()

    # 2. Stub body < 40 chars
    is_ghost, reason = hf.is_ghost_or_deleted("Need fullstack engineer", "fr", "john_doe")
    assert is_ghost is True
    assert "stub" in reason.lower()

    # 3. Deleted author
    is_ghost, reason = hf.is_ghost_or_deleted("Great job opportunity", "Here is a complete description of the role with plenty of detail.", "[deleted]")
    assert is_ghost is True
    assert "deleted author" in reason.lower()

    # 4. Bot scam: Upwork profile rental
    is_noise, reason = hf.is_vendor_noise("Profile Monetization", "We are looking for US developers to rent your upwork profile and manage IP diversity.")
    assert is_noise is True
    assert "Bot / Scam" in reason or "Seller phrase" in reason

    # 5. Classifier handles ghost post
    clf = OpportunityClassifier()
    ghost_post = {
        "reddit_post_id": "ghost_123",
        "title": "[Hiring] Python & React dev needed immediately",
        "body": "[removed]",
        "author": "random_poster",
        "created_utc": 1700000000
    }
    opp = clf.classify(ghost_post)
    assert opp["action"] == "IGNORE"
    assert opp["opportunity_type"] == "GHOST_POST"
    assert "GHOST_OR_DELETED_POST" in opp["risk_flags"]


def test_job_engine_ghost_rejection(tmp_path):
    """Verify JobEngine rejects posts with wiped bodies, ghost authors, or bot scams."""
    from src.intelligence.job_engine import JobEngine
    db_path = tmp_path / "test_job_ghost.db"
    init_db(db_path)
    repo = Repository(db_path)
    job_engine = JobEngine(repo)

    mock_posts = [
        # Dead post with [removed] body
        {
            "reddit_post_id": "mock_dead_job",
            "title": "[Hiring] Senior Backend Engineer ($100k)",
            "body": "[removed]",
            "author": "recruiter1",
            "created_utc": 1700000000
        },
        # Ghost author
        {
            "reddit_post_id": "mock_ghost_author_job",
            "title": "[Hiring] Python Developer",
            "body": "We need a full-time python developer with django experience to build our web backend.",
            "author": "[deleted]",
            "created_utc": 1700000000
        },
        # Bot scam post
        {
            "reddit_post_id": "mock_scam_job",
            "title": "[Hiring] US Specialists for profile monetization",
            "body": "Rent your upwork account and earn $15k per month with an extra laptop to manage IP diversity.",
            "author": "scammer1",
            "created_utc": 1700000000
        }
    ]

    count = job_engine.extract_and_store_jobs(mock_posts)
    assert count == 0, f"Expected 0 jobs extracted from ghost/scam mock posts, got {count}"


def test_comprehensive_repository_ghost_and_vendor_exclusion(tmp_path):
    """Verify repository queries exclude ghosts, wiped bodies, and vendor noise."""
    db_path = tmp_path / "test_repo_ghosts.db"
    init_db(db_path)
    repo = Repository(db_path)

    with repo._conn() as conn:
        conn.execute(
            """INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, is_ghost)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            ("clean_p1", "hiredev", "real_founder", "[Hiring] Node.js dev", "We need an experienced Node.js and PostgreSQL engineer for a 2-week sprint.", 1700000000, "/r/hiredev/1", 0)
        )
        conn.execute(
            """INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, is_ghost)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            ("ghost_p1", "hiredev", "[deleted]", "[Hiring] Ghost post", "[removed]", 1700000000, "/r/hiredev/2", 1)
        )
        conn.execute(
            """INSERT INTO interview_intelligence (reddit_post_id, round_type, topic, question_or_problem, technologies_json, source_date, is_ghost)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ("clean_p1", "SYSTEM_DESIGN", "Queues", "Design a rate-limited webhook processor using Redis and PostgreSQL with retries.", '["redis","postgresql"]', 1700000000, 0)
        )
        conn.execute(
            """INSERT INTO interview_intelligence (reddit_post_id, round_type, topic, question_or_problem, technologies_json, source_date, is_ghost)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ("ghost_p1", "DSA", "Arrays", "[removed]", '[]', 1700000000, 1)
        )

    repo.save_opportunity({
        "id": "opp_clean_p1", "canonical_post_id": "clean_p1", "intent": "A", "intent_confidence": 0.9,
        "technical_fit": "S1", "technical_confidence": 0.9, "commercial_signal": "P1", "commercial_confidence": 0.9,
        "currentness": "C1", "action": "DM_NOW", "cv_match": "CV_MATCH_STRONG", "category_bucket": "DIRECT_JOB_MATCH",
        "overall_confidence": 0.9, "problem_summary": "Clean job", "observed_facts": [], "inferences": [],
        "recommended_next_step": "DM", "opportunity_type": "CONTRACT"
    })
    repo.save_opportunity({
        "id": "opp_ghost_p1", "canonical_post_id": "ghost_p1", "intent": "E", "intent_confidence": 0.9,
        "technical_fit": "S3", "technical_confidence": 0.9, "commercial_signal": "P3", "commercial_confidence": 0.9,
        "currentness": "C3", "action": "IGNORE", "cv_match": "CV_MATCH_OUTSIDE", "category_bucket": "NOISE",
        "overall_confidence": 0.1, "problem_summary": "Ghost", "observed_facts": [], "inferences": [],
        "recommended_next_step": "Ignore", "opportunity_type": "IGNORE"
    })

    # Verify get_raw_posts_for_subreddits excludes ghosts
    clean_raw = repo.get_raw_posts_for_subreddits(limit=50)
    assert len(clean_raw) == 1
    for p in clean_raw:
        assert p.get("is_ghost") == 0
        assert p.get("author") not in ["[deleted]", "AutoModerator", "reddit", ""]
        assert p.get("body") not in ["[removed]", "[deleted]", ""]
        assert len((p.get("body") or "").strip()) >= 40

    # Verify get_opportunities excludes ghosts
    clean_opps = repo.get_opportunities(limit=50)
    assert len(clean_opps) == 1
    for o in clean_opps:
        assert o.get("opportunity_type") != "GHOST_POST"
        assert o.get("author") not in ["[deleted]", "AutoModerator", "reddit", ""]
        assert o.get("body") not in ["[removed]", "[deleted]", ""]

    # Verify get_interview_intelligence excludes ghosts
    clean_interviews = repo.get_interview_intelligence(limit=50)
    assert len(clean_interviews) == 1
    for i in clean_interviews:
        assert i.get("is_ghost") == 0
        assert i.get("question_or_problem") not in ["[removed]", "[deleted]", ""]
        assert len((i.get("question_or_problem") or "").strip()) >= 50


def test_job_seeker_disqualification():
    """Verify that candidate self-promotion and student job searches are disqualified."""
    clf = OpportunityClassifier()

    # Case 1: Student job seeker
    is_seeker, reason = clf.is_job_seeker("2027 CSE student looking for paid internship", "I have knowledge of Python and React...")
    assert is_seeker is True
    assert "job seeker" in reason.lower()

    # Case 2: Direct classify on job seeker post -> Intent E / IGNORE
    post = {
        "reddit_post_id": "student_post_1",
        "title": "2026 CS graduate looking for entry-level SDE role",
        "body": "Hello everyone, I am looking for a full stack role. Proficient in Node.js and React. Please hire me.",
        "author": "cs_grad_2026",
        "subreddit": "forhire",
        "created_utc": 1700000000
    }
    opp = clf.classify(post)
    assert opp["intent"] == "E"
    assert opp["action"] == "IGNORE"
    assert opp["priority_tier"] == "P4"
    assert "CANDIDATE_JOB_SEEKER" in opp["risk_flags"]
    assert opp["opportunity_type"] == "JOB_SEEKER_POST"

    # Case 3: Genuine employer hiring
    is_seeker_emp, _ = clf.is_job_seeker("[Hiring] We are looking to hire a full stack engineer", "Our company is looking for a developer...")
    assert is_seeker_emp is False


def test_budget_confidence_tiers():
    """Verify quantitative budget tier classification across High, Market, and Lowball tiers."""
    clf = OpportunityClassifier()

    # High Value Tier ($50+/hr, $800+ fixed, $10k+, 15+ LPA)
    t1 = clf.extract_budget_confidence("[Hiring] Node Backend Dev", "Offering $75/hr for senior engineer.")
    assert t1["tier"] == "TIER_A_HIGH_VALUE"
    assert t1["is_lowball"] is False

    t2 = clf.extract_budget_confidence("[Hiring] Next.js Dashboard", "Fixed price $1,200 for 30 hours of work.")
    assert t2["tier"] == "TIER_A_HIGH_VALUE"

    t3 = clf.extract_budget_confidence("[Hiring] SDE 2 India", "CTC offered is 18 - 25 LPA based on experience.")
    assert t3["tier"] == "TIER_A_HIGH_VALUE"

    # Market Standard Tier ($20-$49/hr, $200-$799 fixed, 6-14 LPA)
    t4 = clf.extract_budget_confidence("[Hiring] API integration", "Paying $35/hour for 2 weeks.")
    assert t4["tier"] == "TIER_B_MARKET"
    assert t4["is_lowball"] is False

    t5 = clf.extract_budget_confidence("[Hiring] Shopify app bug", "Budget is $300 for this task.")
    assert t5["tier"] == "TIER_B_MARKET"

    # Lowball / Exploitative Tier (<$20/hr, <$200 fixed, unpaid, equity only)
    t6 = clf.extract_budget_confidence("[Hiring] Fast scraper needed", "Budget is $15/hr, need it done today.")
    assert t6["tier"] == "TIER_C_LOWBALL"
    assert t6["is_lowball"] is True

    t7 = clf.extract_budget_confidence("[Hiring] Full stack MVP", "We are early stage, offering 0% salary and equity only.")
    assert t7["tier"] == "TIER_C_LOWBALL"
    assert t7["is_lowball"] is True

    t8 = clf.extract_budget_confidence("[Hiring] Build my social app", "Budget is $50 fixed for the whole app.")
    assert t8["tier"] == "TIER_C_LOWBALL"

    # Unknown Tier
    t9 = clf.extract_budget_confidence("[Hiring] Looking for developer", "DM me with your rates and portfolio.")
    assert t9["tier"] == "TIER_UNKNOWN"
    assert t9["is_lowball"] is False


def test_lowball_budget_downgrade_to_ignore():
    """Verify that lowball opportunities are downgraded to IGNORE and flagged with LOWBALL_OR_EXPLOITATIVE_BUDGET."""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())
    post = {
        "reddit_post_id": "lowball_post_99",
        "subreddit": "forhire",
        "author": "cheap_founder",
        "title": "[Hiring] Full Stack Node.js & React developer for $12/hr",
        "body": "Need a developer to build REST APIs and React components for $12/hr. Must know TypeScript.",
        "created_utc": now_ts - 3600
    }
    opp = clf.classify(post)

    assert opp["budget_tier"] == "TIER_C_LOWBALL"
    assert opp["action"] == "IGNORE"
    assert opp["priority_tier"] == "P4"
    assert "LOWBALL_OR_EXPLOITATIVE_BUDGET" in opp["risk_flags"]


def test_opportunity_budget_tier_persistence(tmp_path):
    """Verify repository persists and filters opportunities by budget_tier."""
    db_path = tmp_path / "test_budget_tier.db"
    init_db(db_path)
    repo = Repository(db_path)
    opp_id = "test_opp_budget_tier_123"
    post_id = "test_post_budget_123"

    # Insert raw post first to satisfy foreign key
    with repo._conn() as conn:
        conn.execute("""
            INSERT OR REPLACE INTO raw_posts (
                reddit_post_id, subreddit, author, title, body, created_utc, permalink
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (post_id, "forhire", "client_xyz", "Node developer needed", "We need a Node.js developer with Postgres experience.", 1700000000, "/r/forhire/123"))

    opp_data = {
        "id": opp_id,
        "canonical_post_id": post_id,
        "intent": "A",
        "intent_confidence": 0.95,
        "technical_fit": "S1",
        "technical_confidence": 0.90,
        "commercial_signal": "P1",
        "commercial_confidence": 0.90,
        "currentness": "C1",
        "action": "DM_NOW",
        "cv_match": "CV_MATCH_STRONG",
        "category_bucket": "DIRECT_JOB_MATCH",
        "overall_confidence": 0.92,
        "problem_summary": "Test budget opportunity",
        "buyer_evidence": "Budget $65/hr",
        "technical_match": "Node.js",
        "commercial_evidence": "$65/hr",
        "observed_facts": ["Explicit rate"],
        "inferences": ["Strong client"],
        "recommended_next_step": "DM Now",
        "priority_tier": "P1",
        "budget_tier": "TIER_A_HIGH_VALUE"
    }

    repo.save_opportunity(opp_data)

    # Query with budget_tier filter
    results = repo.get_opportunities(budget_tiers=["TIER_A_HIGH_VALUE"], exclude_ghosts=False, limit=10)
    matching = [r for r in results if r["id"] == opp_id]
    assert len(matching) == 1
    assert matching[0]["budget_tier"] == "TIER_A_HIGH_VALUE"


def test_jobspy_adapter_normalization_and_tiering():
    """Verify JobSpyAdapter correctly categorizes hourly and annual compensation tiers and extracts skills."""
    from src.adapters.jobspy_adapter import JobSpyAdapter
    adapter = JobSpyAdapter()

    # Tier A - High Value (>= $50/hr or >= $100k/yr)
    assert adapter._determine_rate_tier(75.0, 75.0, "hourly", "Senior Dev", "TypeScript") == "TIER_A_HIGH_VALUE"
    assert adapter._determine_rate_tier(120000.0, 140000.0, "yearly", "Staff Engineer", "Node") == "TIER_A_HIGH_VALUE"

    # Tier B - Market Standard ($20-$49/hr or $50k-$99k/yr)
    assert adapter._determine_rate_tier(35.0, 45.0, "hourly", "Full Stack Dev", "Python") == "TIER_B_MARKET"
    assert adapter._determine_rate_tier(65000.0, 80000.0, "yearly", "Backend Dev", "Node") == "TIER_B_MARKET"

    # Tier C - Lowball (<$20/hr or <$50k/yr)
    assert adapter._determine_rate_tier(15.0, 18.0, "hourly", "Junior Dev", "HTML") == "TIER_C_LOWBALL"
    assert adapter._determine_rate_tier(30000.0, 40000.0, "yearly", "Dev", "Node") == "TIER_C_LOWBALL"

    # Skills extraction
    skills = adapter._extract_matched_skills(
        title="Senior Node.js and TypeScript Backend Engineer",
        description="We are looking for someone with strong PostgreSQL, Redis, and Python skills to build REST APIs."
    )
    assert any("node" in s for s in skills)
    assert "typescript" in skills
    assert any("postgre" in s for s in skills)


def test_external_jobs_repository_crud(tmp_path):
    """Verify saving, updating, and querying external jobs in Repository."""
    db_path = tmp_path / "test_ext_jobs.db"
    init_db(db_path)
    repo = Repository(db_path)
    job_1 = {
        "id": "ext_indeed_test01",
        "site": "indeed",
        "title": "Cloud Automation Engineer",
        "company": "Apex Dynamics",
        "location": "Remote",
        "job_url": "https://indeed.com/viewjob?jk=test01",
        "job_url_direct": None,
        "min_amount": 70.0,
        "max_amount": 85.0,
        "currency": "USD",
        "interval": "hourly",
        "is_remote": 1,
        "description": "Building automated webhook pipelines with TypeScript and AWS Lambda.",
        "skills_json": '["typescript", "aws", "lambda"]',
        "rate_tier": "TIER_A_HIGH_VALUE",
        "emails_json": '["hiring@apexdynamics.example"]',
        "posted_at": "2026-11-15T00:00:00Z"
    }

    job_2 = {
        "id": "ext_linkedin_test02",
        "site": "linkedin",
        "title": "Junior Python Scraper",
        "company": "DataHub LLC",
        "location": "New York, NY",
        "job_url": "https://linkedin.com/jobs/view/test02",
        "job_url_direct": None,
        "min_amount": 18.0,
        "max_amount": 22.0,
        "currency": "USD",
        "interval": "hourly",
        "is_remote": 0,
        "description": "Scraping public data feeds using Python and BeautifulSoup.",
        "skills_json": '["python"]',
        "rate_tier": "TIER_C_LOWBALL",
        "emails_json": '[]',
        "posted_at": "2026-11-15T00:00:00Z"
    }

    saved = repo.save_external_jobs([job_1, job_2])
    assert saved == 2

    # Query with query filter
    matched_q = repo.get_external_jobs(query="Cloud Automation", limit=5)
    assert any(j["id"] == "ext_indeed_test01" for j in matched_q)

    # Query with min_hourly filter
    high_pay = repo.get_external_jobs(min_hourly=60.0, limit=5)
    assert any(j["id"] == "ext_indeed_test01" for j in high_pay)
    assert not any(j["id"] == "ext_linkedin_test02" for j in high_pay)

    # Query with site filter
    linkedin_jobs = repo.get_external_jobs(site="linkedin", limit=25)
    assert any(j["id"] == "ext_linkedin_test02" for j in linkedin_jobs)
    assert not any(j["id"] == "ext_indeed_test01" for j in linkedin_jobs)


def test_pitch_generator_for_external_job():
    """Verify that ProspectingEngine generates EXTERNAL_JOB_APPLICATION pitch for JobSpy listings."""
    from src.intelligence.prospecting_engine import ProspectingEngine
    engine = ProspectingEngine()

    job_item = {
        "id": "ext_indeed_corp_123",
        "site": "indeed",
        "title": "Senior Backend Integration Engineer",
        "company": "Fintech Global",
        "location": "Remote",
        "job_url": "https://indeed.com/viewjob?jk=fintech123",
        "min_amount": 75.0,
        "max_amount": 80.0,
        "currency": "USD",
        "interval": "hourly",
        "is_remote": 1,
        "description": "Looking for Node.js, TypeScript and PostgreSQL expert to build banking sync services.",
        "skills_json": '["node.js", "typescript", "postgresql"]',
        "rate_tier": "TIER_A_HIGH_VALUE"
    }

    pitch = engine.generate_pitch(job_item)

    assert pitch["archetype"] == "EXTERNAL_JOB_APPLICATION"
    assert pitch["company"] == "Fintech Global"
    assert pitch["site"] == "Indeed"
    assert "Fintech Global" in pitch["subject"]
    assert "Fintech Global" in pitch["pitch_text"]
    assert "https://indeed.com/viewjob?jk=fintech123" in pitch["pitch_text"]
    assert "USD 75 - 80 (hourly)" in pitch["suggested_pricing"]


def test_web_server_external_jobs_and_pitch_endpoint(tmp_path, monkeypatch):
    """Verify Flask server /api/external-jobs and /api/generate-pitch endpoints."""
    import src.web.server as web_server
    db_path = tmp_path / "test_web_ext.db"
    init_db(db_path)
    repo = Repository(db_path)
    repo.save_external_jobs([{
        "id": "ext_indeed_test01",
        "site": "indeed",
        "title": "Cloud Automation Engineer",
        "company": "Apex Dynamics",
        "location": "Remote",
        "job_url": "https://indeed.com/viewjob?jk=test01",
        "job_url_direct": None,
        "min_amount": 70.0,
        "max_amount": 85.0,
        "currency": "USD",
        "interval": "hourly",
        "is_remote": 1,
        "description": "Building automated webhook pipelines with TypeScript and AWS Lambda.",
        "skills_json": '["typescript", "aws", "lambda"]',
        "rate_tier": "TIER_A_HIGH_VALUE",
        "emails_json": '["hiring@apexdynamics.example"]',
        "posted_at": "2026-11-15T00:00:00Z"
    }])
    monkeypatch.setattr(web_server, "DB_PATH", db_path)
    monkeypatch.setattr(web_server, "Repository", lambda: Repository(db_path))

    client = web_server.app.test_client()

    # 1. Test /api/external-jobs
    res = client.get("/api/external-jobs?limit=5")
    assert res.status_code == 200
    data = res.get_json()
    assert "total" in data
    assert "jobs" in data
    assert data["total"] >= 1

    # 2. Test /api/generate-pitch with external job ID
    res_pitch = client.post("/api/generate-pitch", json={"opportunity_id": "ext_indeed_test01"})
    assert res_pitch.status_code == 200
    p_data = res_pitch.get_json()
    assert p_data["status"] == "SUCCESS"
    assert p_data["pitch"]["archetype"] == "EXTERNAL_JOB_APPLICATION"
    assert "Apex Dynamics" in p_data["pitch"]["company"]


def test_equity_intelligence_engine():
    """Verify EquityIntelligenceEngine company detection, pillar classification, and metric extraction."""
    from src.intelligence.equity_engine import EquityIntelligenceEngine

    engine = EquityIntelligenceEngine()

    # 1. Company Identification
    assert engine.identify_company("Caplin Point Laboratories Form 483 audit") == "Caplin Point Laboratories"
    assert engine.identify_company("Kalyan Jewellers SSSG is up 28% across India") == "Kalyan Jewellers"
    assert engine.identify_company("Kovai Medical Center KMCH hospital bed expansion") == "Kovai Medical Center (KMCH)"
    assert engine.identify_company("Tips Music Warner deal gives 100% EBITDA flow") == "Tips Music"
    assert engine.identify_company("Unrelated discussion on general market noise") is None

    # 2. Thematic Pillar Classification
    macro_pillar = engine.classify_thematic_pillar(
        title="The One Ratio That Tells You When to Buy Gold and When to Go Aggressive on Stocks",
        body="Nifty-to-gold ratio on a 1 gram basis signals when central bank currency debasement peaks."
    )
    assert macro_pillar == "MACRO_ASSET_ALLOCATION"

    fda_pillar = engine.classify_thematic_pillar(
        title="Summary of the Form 483 from Caplin Point Inspection",
        body="FDA inspection resulted in 10 observations with zero data integrity violations."
    )
    assert fda_pillar == "REGULATORY_&_CRISIS_MANAGEMENT"

    # 3. Financial Metrics Extraction
    metrics = engine.extract_financial_metrics("Caplin has ROCE of 28% and trades at PE 21x with 25% CAGR.")
    assert metrics.get("roce") == "28%"
    assert metrics.get("pe_ratio") == "21x"
    assert metrics.get("growth_rate") == "25%"


def test_repository_raw_comments_and_case_insensitive_posts(tmp_path):
    """Verify Repository raw comments insertion and case-insensitive posts retrieval."""
    db_path = tmp_path / "test_comments_case.db"
    init_db(db_path)
    repo = Repository(db_path)
    with repo._conn() as conn:
        conn.execute(
            """INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, is_ghost)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            ("eq_p1", "IndiaGrowthStocks", "analyst1", "Caplin Point Q1", "Detailed fundamental breakdown of Caplin Point LatAm cash engine.", 1700000000, "/r/IndiaGrowthStocks/1", 0)
        )
    repo.insert_raw_comments_batch([{
        "reddit_comment_id": "eq_c1",
        "reddit_post_id": "eq_p1",
        "parent_id": "t3_eq_p1",
        "author": "commenter1",
        "body": "Great ROCE breakdown.",
        "created_utc": 1700000100,
        "score": 12
    }])
    
    # Verify case-insensitive retrieval
    posts_lower = repo.get_raw_posts_for_subreddits(["indiagrowthstocks"], min_body_length=0, limit=10)
    posts_mixed = repo.get_raw_posts_for_subreddits(["IndiaGrowthStocks"], min_body_length=0, limit=10)
    assert len(posts_lower) > 0
    assert len(posts_lower) == len(posts_mixed)

    # Verify comments query
    comments = repo.get_raw_comments_for_subreddit("indiagrowthstocks", limit=5)
    assert len(comments) > 0
    assert "post_title" in comments[0]


def test_prospecting_engine_rejects_showcases_and_accepts_seeking_buyers():
    """Verify ProspectingEngine disqualifies maker brag/showcase posts while scoring real solution-seeking buyers."""
    from src.intelligence.prospecting_engine import ProspectingEngine
    engine = ProspectingEngine()

    # 1. SaaS Showcase / Case Study brag -> MUST be rejected (None)
    brag_post = {
        "reddit_post_id": "brag_1",
        "subreddit": "SaaS",
        "author": "indie_flexer",
        "title": "$12k automation saved a brand from bleeding ~$400k/yr",
        "body": "I built an n8n WhatsApp system that stopped churn and rate limit bans for our client. Here are the results.",
        "created_utc": 1787640000
    }
    assert engine.evaluate_post(brag_post) is None

    cold_email_brag = {
        "reddit_post_id": "brag_2",
        "subreddit": "micro_saas",
        "author": "growth_bro",
        "title": "I sent 592,318 cold emails. Here are the actual results.",
        "body": "We tested deliverability, spam scoring, and unsubscribe churn across 20 domains.",
        "created_utc": 1787640000
    }
    assert engine.evaluate_post(cold_email_brag) is None

    no_pronoun_brag = {
        "reddit_post_id": "brag_3",
        "subreddit": "n8n",
        "author": "flex_builder",
        "title": "Built an n8n system that turns hiring signals into cold outreach",
        "body": "It scrapes leads and fixes broken pipelines. Ask me how!",
        "created_utc": 1787640000
    }
    assert engine.evaluate_post(no_pronoun_brag) is None

    sales_rep_hire = {
        "reddit_post_id": "non_tech_hire_1",
        "subreddit": "forhire",
        "author": "agency_x",
        "title": "[Hiring] Cold Callers & Appointment Setters for B2B Lead Generation",
        "body": "Looking for commission-only cold callers to follow up on leads and manage our inbox.",
        "created_utc": 1787640000
    }
    assert engine.evaluate_post(sales_rep_hire) is None

    # 2. Real vertical business owner seeking a solution -> MUST qualify
    shopify_buyer = {
        "reddit_post_id": "buyer_shopify_1",
        "subreddit": "shopify",
        "author": "store_owner_dan",
        "title": "Looking for advice: Shopify inventory sync to Google Sheets is broken",
        "body": "We are struggling with manual inventory tracking and spreadsheet hell across two warehouses. Trying to sync catalog updates automatically without paying for bloated ERPs. Any recommendations?",
        "created_utc": 1787640000
    }
    result = engine.evaluate_post(shopify_buyer)
    assert result is not None
    assert result["matched_playbook"] in ["PLAYBOOK_3_SPREADSHEET_TO_SAAS", "PLAYBOOK_6_DATA_PIPELINE_ORCHESTRATION"]
    assert result["prospect_score"] >= 50.0


def test_repository_freshness_filter_expires_stale_opportunities(tmp_path):
    """Verify max_age_days hides expired posts while surfacing fresh opportunities."""
    import time
    db_path = tmp_path / "test_freshness.db"
    init_db(db_path)
    repo = Repository(db_path)
    now_ts = int(time.time())

    with repo._conn() as conn:
        conn.execute(
            """INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, is_ghost)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            ("fresh_1", "forhire", "buyer_a", "[Hiring] Node.js webhook dev", "We need a Node.js developer to fix Stripe webhooks immediately.", now_ts - (2 * 86400), "/r/forhire/fresh")
        )
        conn.execute(
            """INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, is_ghost)
               VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
            ("stale_1", "forhire", "buyer_b", "[Hiring] Old Node.js dev", "We needed a Node.js developer two months ago for a quick API.", now_ts - (50 * 86400), "/r/forhire/stale")
        )

    for pid, opp_id in [("fresh_1", "opp_fresh_1"), ("stale_1", "opp_stale_1")]:
        repo.save_opportunity({
            "id": opp_id, "canonical_post_id": pid, "intent": "A", "intent_confidence": 0.9,
            "technical_fit": "S1", "technical_confidence": 0.9, "commercial_signal": "P1", "commercial_confidence": 0.9,
            "currentness": "C1", "action": "DM_NOW", "cv_match": "CV_MATCH_STRONG", "category_bucket": "DIRECT_JOB_MATCH",
            "overall_confidence": 0.9, "problem_summary": "Node fix", "observed_facts": [], "inferences": [],
            "recommended_next_step": "DM", "opportunity_type": "CONTRACT"
        })

    fresh_only = repo.get_opportunities(actions=["DM_NOW"], exclude_ignore_types=True, max_age_days=14, limit=20)
    assert [o["id"] for o in fresh_only] == ["opp_fresh_1"]

    all_time = repo.get_opportunities(actions=["DM_NOW"], exclude_ignore_types=True, max_age_days=None, limit=20)
    assert len(all_time) == 2


def test_classifier_python_backend_core_vs_heavy_ml_out_of_scope():
    """Verify Python API/backend roles match S1/STRONG while heavy ML training is flagged S3/OUTSIDE."""
    clf = OpportunityClassifier()
    now_ts = int(datetime.now(timezone.utc).timestamp())

    py_api_post = {
        "reddit_post_id": "py_api_1",
        "subreddit": "forhire",
        "author": "saas_founder",
        "title": "[Hiring] Python FastAPI backend developer for Stripe & Postgres API ($60/hr)",
        "body": "Need an experienced Python and FastAPI developer to build REST APIs, webhooks, and Postgres schemas.",
        "created_utc": now_ts - 1800
    }
    opp_py = clf.classify(py_api_post)
    assert opp_py["technical_fit"] == "S1"
    assert opp_py["cv_match"] == "CV_MATCH_STRONG"
    assert opp_py["delivery_fit"] == "CAN_DELIVER"

    ml_post = {
        "reddit_post_id": "ml_heavy_1",
        "subreddit": "forhire",
        "author": "ai_lab",
        "title": "[Hiring] PyTorch Deep Learning Researcher for Computer Vision Model Training",
        "body": "Looking for an ML researcher experienced in PyTorch, TensorFlow, and custom model training pipelines.",
        "created_utc": now_ts - 1800
    }
    opp_ml = clf.classify(ml_post)
    assert opp_ml["technical_fit"] == "S3"
    assert opp_ml["cv_match"] == "CV_MATCH_OUTSIDE"
    assert opp_ml["action"] == "IGNORE"


def test_external_forums_adapter_and_code_only_filtering(monkeypatch):
    """Verify ExternalForumsAdapter extracts compensation and filters pure nocode-only posts when code_only=True."""
    from src.adapters import external_forums_adapter as efa
    adapter = efa.ExternalForumsAdapter()

    def fake_get_json(url, timeout=10):
        if url.endswith("/74.json"):
            return {
                "topic_list": {
                    "topics": [
                        {"id": 101, "slug": "nocode-only", "title": "Need Make.com scenario for Google Calendar", "last_poster_username": "biz1", "created_at": "2026-11-25T10:00:00Z"},
                        {"id": 102, "slug": "python-stripe", "title": "Webhook + Python FastAPI + Stripe sync developer needed ($1,200/month)", "last_poster_username": "agency1", "created_at": "2026-11-25T11:00:00Z"},
                    ]
                }
            }
        if "/t/101.json" in url:
            return {"post_stream": {"posts": [{"cooked": "<p>Need someone who only drags Make.com modules.</p>"}]}}
        if "/t/102.json" in url:
            return {"post_stream": {"posts": [{"cooked": "<p>Looking for a Python FastAPI developer to debug Stripe webhooks and Postgres sync. Budget $1,200/month.</p>"}]}}
        return {}

    monkeypatch.setattr(efa, "_http_get_json", fake_get_json)
    jobs = adapter.fetch_discourse_jobs("https://community.make.com", "make_community", "/c/hire-a-pro/hire-help/74", code_only=True)
    assert len(jobs) == 1
    assert jobs[0]["id"] == "ext_make_community_102"
    assert jobs[0]["max_amount"] == 1200.0
    assert jobs[0]["interval"] == "monthly"


def test_speed_to_lead_100pt_scorer_and_ai_app_rescue():
    """Verify 100-point lead scorer prioritizes paid code tasks and AI-App-Rescue playbook matches Lovable/Stripe."""
    from src.intelligence.speed_to_lead import SpeedToLeadDaemon
    from src.intelligence.prospecting_engine import ProspectingEngine

    now_ts = int(datetime.now(timezone.utc).timestamp())
    hot_opp = {
        "title": "[Hiring] Fix Stripe webhook + FastAPI checkout sync ($200 fixed)",
        "technical_match": "python, fastapi, stripe, postgres",
        "budget_tier": "TIER_B_MARKET",
        "cv_match": "CV_MATCH_STRONG",
        "created_utc": now_ts - 1800,
        "applicant_count": 2,
        "delivery_fit": "CAN_DELIVER",
        "verification_status": "VERIFIED"
    }
    assert SpeedToLeadDaemon.score_opportunity(hot_opp, now_ts=now_ts) >= 70

    nocode_opp = {
        "title": "[Hiring] Need n8n drag and drop workflow builder",
        "technical_match": "n8n",
        "budget_tier": "TIER_UNKNOWN",
        "cv_match": "CV_MATCH_PARTIAL",
        "created_utc": now_ts - 86400,
        "applicant_count": 12
    }
    assert SpeedToLeadDaemon.score_opportunity(nocode_opp, now_ts=now_ts) < 20

    pe = ProspectingEngine()
    lovable_post = {
        "reddit_post_id": "lovable_1",
        "subreddit": "lovable",
        "author": "vibe_founder",
        "title": "Stuck on Lovable Stripe checkout and Supabase RLS deployment - willing to pay",
        "body": "My Lovable app works locally, but Stripe webhook returns 401 and Supabase RLS blocks users in production. Need help fixing this!",
        "created_utc": now_ts - 1200
    }
    res = pe.evaluate_post(lovable_post)
    assert res is not None
    assert res["matched_playbook"] == "PLAYBOOK_7_AI_APP_RESCUE"
    pitch = pe.generate_pitch(lovable_post)
    assert "Cursor, Claude Code" not in pitch["pitch_text"]
    assert "Supabase" in pitch["pitch_text"] or "Stripe" in pitch["pitch_text"]









