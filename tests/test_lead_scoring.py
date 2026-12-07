"""Lead scoring must separate genuine hiring posts from sellers, seekers, roundups and non-developer roles."""
import sqlite3
import time

from src.intelligence.lead_scoring import fit_misses, score_leads, score_post
from src.storage.db import get_db_connection, init_db

STACK = {"node", "react", "typescript", "python", "postgres", "mongodb", "express", "aws", "docker"}
# most tests here check "is this genuine hiring?", so they use a fit that accepts any experience, pay and work mode;
# the fit tests below use FIT, which mirrors config/user_profile.json (3 YoE, 15-20 LPA target, remote)
LENIENT = {"yoe": 99, "min_inr_lpa": 0, "min_usd_month": 0, "min_usd_hour": 0, "min_usd_year": 0, "remote_only": False, "max_age_days": 10 ** 6}
FIT = {"yoe": 3, "min_inr_lpa": 12, "min_usd_month": 1149, "min_usd_hour": 12, "min_usd_year": 13793, "remote_only": True, "max_age_days": 21}


def tier(title, body="", sub="forhire", fit=LENIENT, **kw):
    return score_post(title, body, stack=STACK, subreddit=sub, fit=fit, **kw)["tier"]


def fit_tier(title, body=""):
    res = score_post(title, body, stack=STACK, subreddit="forhire", fit=FIT)
    return res["tier"], [f for f in res["flags"] if f.startswith("fit:")]


def test_a_tier_requires_fit_experience_role_stack_pay_and_remote():
    # real titles from the 2026-11-30 digest that were A before the fit gates
    cases = {
        "[HIRING] Senior .NET Developer – AWS & DevOps / 10+ Years / Remote India / Permanent": "Docker, SQL Server, AWS. 25 LPA. Remote, India.",
        "Looking for a DevOps engineer with 5+ years of experience. $3k to $4k per month": "AWS, Docker, Python. Remote.",
        "[Hiring] [Remote] DevOps Engineer (2-4 yrs exp) / $3,000-$4,000/month": "AWS, Docker, Postgres, Python.",
        "[HIRING] Senior AI/ML & Data Engineer / Remote / Full-time": "Python, FastAPI, AWS. $65,000/year.",
        "[Hiring] Full Stack Developer — New Delhi, India — Onsite": "React, Node.js, AWS. 12-15 LPA. Onsite in Delhi.",
        "[HIRE] Senior Full Stack Developer – E-commerce SaaS Project": "React, Node.js, Express. Compensation: ₹50,000 - ₹70,000 per month",
        "[HIRING] Craft CMS Developer – Dual-Language Platform with Stripe & Google Maps": "Stripe integration, $75-90/hr, remote.",
    }
    for title, body in cases.items():
        t, misses = fit_tier(title, body)
        assert t == "B" and misses, (title, t, misses)


def test_fitting_hiring_posts_stay_tier_a():
    assert fit_tier("[Hiring] (Online) Part-time Backend Engineer, Node/TypeScript + MongoDB - $3,500/month", "Remote, part-time.") == ("A", [])
    assert fit_tier("[HIRING] Remote Fullstack JavaScript Developer (React, Node.js, TypeScript) - $3,500/month", "Worldwide remote.")[0] == "A"
    # a foreign/mobile term does not demote when the title also names your stack
    assert fit_tier("[Hiring] React Native + Node.js developer: EV charging platform", "Node, Postgres, Redis. Remote, $30/hr.")[0] == "A"
    # "Senior" with a stated range you meet is fine
    assert fit_tier("[Hiring] Senior Python Developer - remote", "Python and FastAPI, 4+ years. $45/hr, worldwide.")[0] == "A"


def test_leaks_from_the_2026_12_02_refresh():
    # equity-based "$20/hr" gig
    assert tier("[Hiring] technical dev ($20/hr)", "We're not technical. Need someone to build it in Python and React. It's equity based. "
                "Being honest it'll take some time to make money.") == "C"
    assert tier("[Hiring] Backend Engineer - Node - $5,000/month", "Remote, Node and Postgres. Salary plus options; not equity based.") == "A"
    # computer vision work described only in the body
    t, misses = fit_tier("[Hiring] Looking for a Developer: Real-Time Cricket Livestream Monitoring Bot",
                         "I'm looking for a Python developer to build a Telegram bot. Is anyone experienced with Python, FFmpeg, OCR, "
                         "computer vision or live video processing who could help build this? $40/hr, remote.")
    assert t == "B" and any("outside your scope" in m for m in misses)
    # one passing mention is not enough
    assert fit_tier("[Hiring] Python Backend Developer - remote - $40/hr", "FastAPI and Postgres. We may add OCR of invoices later.")[0] == "A"


def test_fit_misses_name_the_reason():
    misses = fit_misses("Senior .NET Developer", {"experience_required": "10+ yrs", "compensation": 6, "currency": "INR LPA",
                                                   "remote_status": "On-site"}, FIT)
    joined = "; ".join(misses)
    assert "10+ yrs" in joined and ".NET" in joined and "below your floor" in joined and "on-site" in joined


def test_score_leads_demotes_old_hiring_posts_from_a(tmp_path):
    path = tmp_path / "age.db"
    init_db(path)
    now = int(time.time())
    title, body = "[Hiring] Remote Backend Engineer - Node, MongoDB - $3,000/month", "Node, MongoDB backend work, remote worldwide."
    rows = [("new", "forhire", "u1", title, body, now - 86400, 3, 2), ("old", "forhire", "u2", title.replace("Remote", "Remote "), body, now - 40 * 86400, 3, 2)]
    with sqlite3.connect(path) as conn:
        conn.executemany("INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, score, num_comments) "
                         "VALUES (?,?,?,?,?,?,'/x/',?,?)", rows)
    with get_db_connection(path) as conn:
        leads = {l["id"]: l for l in score_leads(conn, now - 60 * 86400, now_ts=now)}
    assert leads["old"]["tier"] == "B" and any("days old" in f for f in leads["old"]["flags"])


def test_genuine_hiring_posts_with_stack_or_pay_are_tier_a():
    assert tier("[Hiring] (Online) Part-time Backend Engineer, Node/TypeScript + MongoDB - $3,500/month",
                "Small bootstrapped SaaS. Part-time, 30h/week.") == "A"
    assert tier("[HIRE] Senior Full Stack Developer - E-commerce SaaS Project",
                "Required: React, Node.js, Express. No interns or beginners. Compensation: ₹50,000 - ₹70,000 per month") == "A"
    assert tier("[Hiring] Full Stack Developer — New Delhi, India — Onsite", "React, Node.js, AWS") == "A"


def test_sellers_seekers_roundups_and_questions_are_rejected():
    assert tier("[For Hire] Full-Stack Developer | React, Node | $30/hr") == "C"
    assert tier("Looking for a developer for your next web project? I’m available.") == "C"  # curly apostrophe
    assert tier("Looking for Full Stack Developer Opportunities | 1+ YOE", "React Node") == "C"
    assert tier("[Hiring/Job Seeking] Senior Full Stack Developer | React.js", "") == "C"
    assert tier("[HIRING] [US] 30 Remote Javascript jobs", "- Senior Design Engineer https://omnijobs.io/x") == "C"
    assert tier("how do you scope a project before hiring a freelancer?", "I run a small shop") == "C"


def test_non_developer_roles_and_out_of_scope_stacks_are_rejected():
    assert tier("[Hiring] Resume writing help (for software engineering jobs) - $15/hour", "") == "C"
    assert tier("[Hire] $50/hr Beta Testers Wanted for a New AI Web App", "") == "C"
    assert tier("[HIRING] Industrial Engineers & Equipment Diagnostics Experts | Remote | $109/hour", "") == "C"
    assert tier("Looking for Cold Calling freelancers in India", "") == "C"
    assert tier("[HIRING] Front-End Engineer (Flutter / iOS) - Full-Time Remote - $2,000/month", "Flutter, Swift") == "C"


def test_unreachable_or_unpaid_roles_are_rejected():
    assert tier("[Hiring] Staff Software Engineer (IC4a) - TX, MD, SC, IN", "React TypeScript") == "C"
    assert tier("[Hiring] Senior Java Developer | Olympia, WA (Hybrid) | $99,300-$133,608", "Hybrid in office") == "C"
    assert tier("[Hiring] Python Developer — unpaid volunteer code reviewer", "") == "C"
    assert tier("Looking for Backend Developer – Profit-Share Gameserver Hosting Project", "Node docker") == "C"
    assert tier("Early-Stage Fintech Project: Searching for Strong Mobile Dev (Equity Role)", "") == "C"


def test_negated_intern_wording_and_self_described_cofounder_do_not_reject():
    body = "Python and FastAPI, 4+ years. No interns or beginners. I am Co-founder and tech lead of a team of 16."
    assert tier("[Hiring] Senior Python Developer - remote", body) in ("A", "B")


def test_ai_training_vendors_and_repeat_posters_are_downgraded_to_b():
    assert tier("[Hiring] [Remote] Python Backend Engineers for AI Code Review | $60-90/hr", "AI code review, Python, FastAPI") == "B"
    assert tier("[Hiring] Remote Backend Engineer - Node, React - $40/hr", "Node React", repeat_poster=True) == "B"


def test_need_tier_requires_a_technical_ask_in_the_posters_own_words():
    assert tier("Looking for someone to audit my Supabase setup", "We run a small SaaS and our signup flow may be abusable.",
                sub="SaaS") == "NEED"
    assert tier("Looking for someone to review my website", "my business website, tell me what you think", sub="micro_saas") == "C"
    assert tier("Need an API integration built", "I built a tool, check it out, we offer a free plan", sub="SaaS") == "C"  # promo opening


def _db(tmp_path):
    path = tmp_path / "leads.db"
    init_db(path)
    return path


def test_score_leads_ignores_cross_posts_as_repeat_spam_and_sorts_a_first(tmp_path):
    path = _db(tmp_path)
    now = int(time.time())
    rows = [
        ("p1", "forhire", "alice", "[Hiring] Remote Backend Engineer - Node, MongoDB - $3,000/month", "Node, MongoDB and Redis backend work, fully remote and open worldwide.", now),
        ("p2", "hiredev", "alice", "[Hiring] Remote Backend Engineer - Node, MongoDB - $3,000/month", "Node, MongoDB and Redis backend work, fully remote and open worldwide.", now),
        ("p3", "forhire", "bob", "[For Hire] Developer available", "I can help build apps and websites for your business, DM me.", now),
        ("p4", "developers_hire", "carol", "[Hiring] Python Developer for AI Code Review $60/hr", "AI code review contract work reviewing model-generated Python code.", now),
    ]
    with sqlite3.connect(path) as conn:
        conn.executemany("INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink) VALUES (?,?,?,?,?,?,'/x/')", rows)
    with get_db_connection(path) as conn:
        leads = score_leads(conn, now - 86400)
    assert [l["tier"] for l in leads][0] == "A" or [l["tier"] for l in leads][0] == "B"
    assert len([l for l in leads if "Backend Engineer" in l["title"]]) == 1  # cross-post collapsed, not flagged as repeat poster
    assert all(l["tier"] != "A" for l in leads if "AI Code Review" in l["title"])
    assert not any("For Hire" in l["title"] for l in leads)


def test_very_low_posted_pay_keeps_a_lead_out_of_tier_a():
    body = "Looking for a full-stack developer, stack: fastapi, react. budget - 5k INR per month (this is what I can afford)."
    assert tier("[hiring] full stack developer for small ai project", body) == "B"
    assert tier("[Hiring] Full Stack Developer - remote", "Node.js, React. Compensation: \u20b950,000 per month, worldwide.") == "A"


def test_vendor_marketplace_and_early_stage_posts_are_tier_b_not_a():
    assert tier("Software Engineer $50-$100/hour", "We're looking for talented Software Engineers working through micro1. Remote. Openings: 100. Python, JavaScript") == "B"
    assert tier("[Hiring] [Remote] Senior React Full-stack Developer at Lemon.io", "apply on remotive.com. React, Node.js") == "B"
    assert tier("Looking for a Developer for an F1 startup", "pre-seed, help us build the MVP. React + Python") == "B"


def test_recruiter_blasts_and_product_testing_asks_are_rejected():
    assert tier("Hiring: Developers for remote job", "Software Developers, Blockchain Developers, Web3 Developers, DeFi Developers, "
                "Full-Stack Developers, Frontend Developers, Backend Developers") == "C"
    assert tier("Looking for 10 n8n freelancers/agencies to test a client portal I built", "I would love honest feedback") == "C"


def test_founders_asking_for_feedback_or_pitching_are_not_hiring_posts():
    # regression from fresh data: "looking for developer feedback" matched the "looking for ... developer" intent pattern
    assert tier("I'm a solo founder building an electricity tariff API. Looking for developer feedback",
                "I'm building Power Expert India, an API covering 11 states. Node and Postgres.", sub="SaaS") == "C"
    assert tier("Secured licensing to issue virtual cards for AI agents - looking for feedback on dev adoption",
                "Hey founders, I'm building payment infrastructure for autonomous AI agents.", sub="SaaS") == "C"
    assert tier("[Hiring] Backend developer for our payments API", "Node and Postgres, remote, $40/hour. We would love feedback on your approach.") in ("A", "B")


def test_score_leads_drops_ghosts_and_stale_zero_engagement_posts(tmp_path):
    path = _db(tmp_path)
    now = int(time.time())
    old_ts = now - 3 * 86400
    rows = [
        ("fresh_ok", "forhire", "u1", "[Hiring] Remote Backend Engineer - Node, MongoDB - $3,000/month",
         "Node, MongoDB backend work, remote worldwide.", now, 0, 0, 0),
        ("ghost_ok", "forhire", "u2", "[Hiring] Remote Backend Engineer - Node, Postgres - $3,000/month",
         "Node, Postgres backend work, remote worldwide.", now, 4, 2, 1),
        ("stale_dead", "forhire", "u3", "[Hiring] Remote Backend Engineer - Python, Postgres - $3,000/month",
         "Python, Postgres backend work, remote worldwide.", old_ts, 0, 0, 0),
        ("stale_alive", "forhire", "u4", "[Hiring] Remote Backend Engineer - TypeScript, Node - $3,000/month",
         "TypeScript, Node backend work, remote worldwide.", old_ts, 2, 1, 0),
    ]
    with sqlite3.connect(path) as conn:
        conn.executemany(
            "INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, score, num_comments, is_ghost) "
            "VALUES (?,?,?,?,?,?,'/x/',?,?,?)",
            rows,
        )
    with get_db_connection(path) as conn:
        leads = score_leads(conn, now - 10 * 86400)
    assert [l["id"] for l in leads] == ["fresh_ok", "stale_alive"]
