"""The money workflow: HN job leads, service offers, the daily queue, the time/income ledger and earning insights."""
import sqlite3
import time

import pytest

from src.adapters import hn_hiring
from src.intelligence import daily_queue
from src.intelligence.earning_insights import earning_reports, is_supply, rising_demand
from src.intelligence.job_leads import eligibility, is_remote, score_job
from src.intelligence.lead_digest import parse_post_id
from src.intelligence.offers import match_offer
from src.intelligence.reply_drafts import draft_application
from src.storage import lead_tracking, ledger
from src.storage.db import get_db_connection, init_db

STACK = {"node", "typescript", "python", "postgres", "react", "fastapi", "aws", "docker", "llm", "sql"}
FIT = {"yoe": 3, "min_inr_lpa": 12, "min_usd_month": 1149, "min_usd_hour": 12, "min_usd_year": 13793, "remote_only": True, "max_age_days": 21}
OPERATOR = ("Finance for a games studio, about 40 contractors, 30 of them paid by wire from the bank portal every month. Each one is its own "
            "form and the portal won't keep beneficiary details, so I retype them by hand. 3 of 30 wire transfers bounced this month because "
            "of typos and each one costs us a $45 fee plus a week of delay. Is there a way to automate this or someone who can build it?")


def job(title, body="Python, FastAPI and Postgres. Remote.", **kw):
    return score_job(title, body, stack=STACK, fit=FIT, **kw)


# --- Hacker News job leads -------------------------------------------------------------------------------------------

def test_location_gate_reads_hn_headers():
    assert eligibility("Evaboot | Agentic Python Engineer | REMOTE worldwide | $60-120K", "") == "yes"
    assert eligibility("Microcom | GenAI Engineer | REMOTE (India) | ₹12–22 LPA", "") == "yes"
    assert eligibility("Acme | Backend Engineer | REMOTE (US)", "") == "no"
    assert eligibility("Mary & Pip | Full-Stack Software Engineer | REMOTE US | Nodejs", "") == "no"
    assert eligibility("Alt Payments | Senior Engineer | REMOTE (Brazil) | Full-time", "") == "no"
    assert eligibility("Opsfleet | AI Engineer | REMOTE (EEA) | Full-time", "") == "no"
    assert eligibility("Mastra | AI Engineer | REMOTE (AMER or EMEA time zones)", "") == "no"
    assert eligibility("Checkly | REMOTE | Full-time", "Node and TypeScript.") == "unknown"
    assert eligibility("Acme | Engineer | REMOTE", "You must be authorized to work in the United States.") == "no"


def test_onsite_roles_that_mention_remote_are_not_remote():
    assert not is_remote("ClearWatt | Product Engineer | London, UK | ONSITE (in person, not remote)", "")
    assert not is_remote("UMH | Product Engineer | ONSITE (part remote)", "")
    assert is_remote("Grist Labs | Software Engineer | NYC OR REMOTE | $100k-$120k", "")


def test_job_tiers():
    assert job("Evaboot | Agentic Python Engineer | REMOTE worldwide | Full-time | $60-120K USD/year")["tier"] == "A"
    assert job("Checkly | Backend Engineer | REMOTE | Full-time")["tier"] == "B"  # location unstated
    assert job("MixRank | Software Engineers | 100% Remote (Global)", "Python and Postgres. 5+ years of experience.")["tier"] == "B"
    res = job("ALBERT | REMOTE, ALMOST ANYWHERE | New grads who've shipped AI features (max 2 years out of school)",
              "We hire engineers. Python, React, LLM.")
    assert res["tier"] == "B" and any("up to 2 years" in f for f in res["flags"])
    assert job("Location: Jaipur, India Remote: Yes", "Location: Jaipur\nRemote: Yes\nWilling to relocate: No\nTechnologies: Python")["tier"] == "C"
    assert job("update (Nov 20) - this position has been filled.", "Backend Engineer, REMOTE worldwide, Python")["tier"] == "C"
    assert job("SEEKING FREELANCE - Egypt - Remote", "SEEKING FREELANCE - Egypt\nNode, TypeScript")["tier"] == "C"


def test_hn_posts_store_once_and_link_back(tmp_path):
    path = tmp_path / "hn.db"
    init_db(path)
    assert hn_hiring.strip_html("Acme | Engineer<p>We use <i>Python</i> &amp; Postgres") == "Acme | Engineer\nWe use Python & Postgres"
    row = {"reddit_post_id": "hn_123", "subreddit": hn_hiring.SUBREDDIT, "author": "acme", "title": "Acme | Engineer | REMOTE worldwide",
           "body": "Acme | Engineer | REMOTE worldwide\nPython", "created_utc": int(time.time()), "permalink": "https://news.ycombinator.com/item?id=123",
           "num_comments": 0}
    with get_db_connection(path) as conn:
        assert hn_hiring.store_posts(conn, [row]) == 1
        assert hn_hiring.store_posts(conn, [row]) == 0
    assert parse_post_id("https://news.ycombinator.com/item?id=123") == "hn_123"
    assert lead_tracking.post_link("https://news.ycombinator.com/item?id=123").startswith("https://news.ycombinator.com")
    assert lead_tracking.post_link("/r/x/comments/1/x/") == "https://reddit.com/r/x/comments/1/x/"


def test_company_applications_ask_about_hiring_from_india():
    msg = draft_application("Evaboot | Agentic Python Engineer | REMOTE worldwide", "Python", ["python"], "90000 USD/yr", {},
                            company="Evaboot", role="Agentic Python Engineer")["dm"]
    assert "Agentic Python Engineer role at Evaboot" in msg and "India" in msg and "interview process" in msg and "trial task" not in msg


# --- service offers --------------------------------------------------------------------------------------------------

def test_offers_match_specific_problems_and_skip_generic_mentions():
    assert match_offer("3 of 30 manual wire transfers bounced", OPERATOR)["id"] == "payments_fix"
    assert match_offer("Plugin to have inventory pull from the same pile", "We sell bundles on Shopify and inventory for singles and "
                       "bundles is tracked separately, so stock goes wrong every week and we fix orders manually.")["id"] == "order_sync"
    assert match_offer("CPA situation", "Our accountant sends invoices late and I want a new CPA for the business.") is None


# --- ledger ----------------------------------------------------------------------------------------------------------

def _db(tmp_path):
    path = tmp_path / "money.db"
    init_db(path)
    return path


def test_ledger_validates_and_scores_channels(tmp_path):
    path = _db(tmp_path)
    now = int(time.time())
    with get_db_connection(path) as conn:
        conn.execute("INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink) "
                     "VALUES ('p1', 'smallbusiness', 'a', 'wire transfers', 'x', ?, '/r/x/comments/p1/x/')", (now,))
        ledger.ensure_tables(conn)
        ledger.record_queue(conn, [{"id": "p1", "channel": "service"}], "2026-12-01")
        with pytest.raises(ValueError):
            ledger.log_time(conn, 0)
        with pytest.raises(ValueError):
            ledger.log_income(conn, 100, "BTC")
        ledger.log_time(conn, 2, "service")
        lead_tracking.mark(conn, "p1", "CONTACTED")
        lead_tracking.mark(conn, "p1", "REPLIED")
        lead_tracking.mark(conn, "p1", "PAID", amount=300, currency="USD")
        ledger.log_income(conn, 300, "USD", lead_id="p1")  # the same payment logged twice must count once
        sb = ledger.scoreboard(conn, now + 60)
    w = sb["windows"][7]
    assert w["hours"] == 2 and w["contacted"] == 1 and w["replied"] == 1
    assert w["income_inr"] == pytest.approx(300 * ledger.FX["USD"])
    assert w["inr_per_hour"] == pytest.approx(300 * ledger.FX["USD"] / 2)
    assert sb["channels"]["service"]["signal"].startswith("earning")
    assert ledger.channel_signal({"contacted": 25, "replied": 0, "income_inr": 0}).startswith("20+ contacts, no replies")
    assert ledger.channel_signal({"contacted": 5, "replied": 0, "income_inr": 0}).startswith("too early")


# --- daily queue -----------------------------------------------------------------------------------------------------

def test_daily_queue_mixes_channels_caps_to_budget_and_retires_skipped_leads(tmp_path):
    path = _db(tmp_path)
    now = int(time.time())
    hn_body = "Evaboot | Backend Engineer (Python) | REMOTE worldwide | Full-time | $60-120K USD/year\nPython, FastAPI, Postgres, AWS."
    rows = [
        ("hn_1", "hn_whoishiring", "evaboot", hn_body.splitlines()[0], hn_body, now - 86400, "https://news.ycombinator.com/item?id=1", 0, 0),
        ("op1", "smallbusiness", "finance1", "3 of 30 manual wire transfers to international contractors bounced this month", OPERATOR,
         now - 2 * 86400, "/r/smallbusiness/comments/op1/x/", 5, 6),
    ]
    with sqlite3.connect(path) as conn:
        conn.executemany("INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, score, num_comments) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", rows)
    live = lambda ids: [{"id": i, "_meta": {"retrieved_2nd_on": now}} for i in ids]
    with get_db_connection(path) as conn:
        q = daily_queue.build(conn, now=now, minutes=30, fetch=live)
        channels = {i["id"]: i["channel"] for i in q["items"]}
        assert channels.get("hn_1") == "job" and channels.get("op1") == "service"
        assert len(q["items"]) <= q["slots"] == 5
        svc = next(i for i in q["items"] if i["id"] == "op1")
        assert "fixed-scope job" in svc["draft"]["dm"] and svc["draft"]["public_reply"]
        text = daily_queue.render(q, ["## Scoreboard", ""])
        assert "lead mark hn_1 CONTACTED" in text and "Payment & webhook reliability fix" in text
        # shown on three earlier days without action: retired
        for day in ("2026-01-01", "2026-01-02", "2026-01-03"):
            ledger.record_queue(conn, [{"id": "hn_1", "channel": "job"}], day)
        assert "hn_1" not in {i["id"] for i in daily_queue.build(conn, now=now, minutes=30, fetch=live)["items"]}
        # actioned leads leave the queue
        lead_tracking.mark(conn, "op1", "CONTACTED")
        assert "op1" not in {i["id"] for i in daily_queue.build(conn, now=now, minutes=30, fetch=live)["items"]}


# --- removed posts and Reddit safety ---------------------------------------------------------------------------------

def test_liveness_classifies_archive_meta():
    from src.intelligence.liveness import classify
    assert classify({"_meta": {"removal_type": "moderator", "edited_title": "[ Removed by moderator ]"}}) == "removed"
    assert classify({"_meta": {"was_deleted_later": True}}) == "deleted"
    assert classify({"author": "[deleted]"}) == "deleted"
    assert classify({"_meta": {"retrieved_2nd_on": 1}}) == "live"
    assert classify({"_meta": {}}) == "unverified"


def _ops_db(tmp_path, n=6, extra_body=""):
    """n Reddit hiring posts plus a stubbed candidate pool for them (so these tests exercise the queue, not the scorers)."""
    path = _db(tmp_path)
    now = int(time.time())
    rows = [(f"op{i}", "forhire", f"client{i}", f"[Hiring] Python developer for project {i}",
             f"Need a Python developer for a FastAPI project {i}.{extra_body}", now - 2 * 86400, f"/r/forhire/comments/op{i}/x/", 5, 6)
            for i in range(n)]
    with sqlite3.connect(path) as conn:
        conn.executemany("INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, score, num_comments) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", rows)
    leads = [{"id": r[0], "channel": "job", "title": r[3], "sub": r[1], "created": r[5], "link": "https://reddit.com" + r[6],
              "reasons": ["stack overlap: python"], "flags": [], "overlap": ["python"], "facts": {}} for r in rows]
    hn = [{"id": f"hn_{i}", "channel": "job", "title": f"Co{i} | Backend Engineer | REMOTE worldwide", "company": f"Co{i}", "sub": "hn_whoishiring",
           "created": now - 86400, "link": f"https://news.ycombinator.com/item?id={i}", "reasons": [], "flags": [], "overlap": ["python"], "facts": {}}
          for i in range(n)]
    return path, now, leads, hn


def _stub_pools(monkeypatch, jobs):
    monkeypatch.setattr(daily_queue, "gather", lambda conn, now: {"job": [dict(l) for l in jobs], "service": [], "ai_eval": []})


def test_removed_posts_are_dropped_and_hidden_and_network_failure_keeps_them(tmp_path, monkeypatch):
    path, now, leads, _ = _ops_db(tmp_path, n=2)
    _stub_pools(monkeypatch, leads)

    def fetch(ids):
        return [{"id": i, "_meta": {"removal_type": "moderator"} if i == "op0" else {"retrieved_2nd_on": now}} for i in ids]

    with get_db_connection(path) as conn:
        q = daily_queue.build(conn, now=now, minutes=30, fetch=fetch)
        ids = {i["id"] for i in q["items"]}
        assert "op0" not in ids and "op1" in ids and q["removed"] == 1
        assert conn.execute("SELECT is_ghost FROM raw_posts WHERE reddit_post_id='op0'").fetchone()[0] == 1
        assert "dropped because Reddit has since removed" in daily_queue.render(q, [])

    def broken(ids):
        raise OSError("network down")

    (tmp_path / "b").mkdir()
    path2, now2, leads2, _ = _ops_db(tmp_path / "b", n=1)
    _stub_pools(monkeypatch, leads2)
    with get_db_connection(path2) as conn:
        item = next(i for i in daily_queue.build(conn, now=now2, minutes=30, fetch=broken)["items"] if i["id"] == "op0")
        assert any("could not check" in f for f in item["flags"])


def test_reddit_actions_are_capped_per_day_and_post_rules_are_flagged(tmp_path, monkeypatch):
    path, now, leads, hn = _ops_db(tmp_path, n=6, extra_body=" Please no DMs, comment below. My site is https://example.com")
    _stub_pools(monkeypatch, leads + hn)
    live = lambda ids: [{"id": i, "_meta": {"retrieved_2nd_on": now}} for i in ids]
    with get_db_connection(path) as conn:
        q = daily_queue.build(conn, now=now, minutes=60, fetch=live)
        reddit_items = [i for i in q["items"] if not i["id"].startswith("hn_")]
        assert len(reddit_items) == daily_queue.DEFAULT_REDDIT_ACTIONS
        # the Reddit allowance does not cap Hacker News: every HN lead still fits in the 10 slots; extra Reddit leads stay in reserve
        assert q["slots"] == 10 and len(q["items"]) == 3 + len(hn) and q["pool"]["job"] == len(leads) - 3
        assert all(any("no DMs" in f for f in i["flags"]) for i in reddit_items)
        assert all("[GitHub / portfolio link]" not in i["draft"]["dm"] for i in reddit_items)
        assert "Reddit safety" in daily_queue.render(q, [])


def test_subreddits_that_auto_remove_new_account_comments_are_found(tmp_path):
    from src.intelligence.liveness import restricted_subreddits
    path, now, _, _ = _ops_db(tmp_path, n=1)
    with get_db_connection(path) as conn:
        conn.executemany("INSERT INTO raw_comments (reddit_comment_id, reddit_post_id, author, body, created_utc) VALUES (?, 'op0', 'AutoModerator', ?, ?)",
                         [(f"c{i}", "This comment was removed, because your account doesn't meet our karma and account age requirements.", now)
                          for i in range(3)])
        assert restricted_subreddits(conn) == {"forhire": 3}


# --- earning insights ------------------------------------------------------------------------------------------------

def _row(i, sub, title, body, ts, author="a"):
    return {"reddit_post_id": i, "subreddit": sub, "author": author, "title": title, "body": body, "created_utc": ts, "permalink": f"/r/{sub}/comments/{i}/x/"}


def test_supply_posts_are_not_demand():
    assert is_supply("[For Hire] Shopify developer available", "I build Shopify stores, DM me")
    assert is_supply("The integration sidecar pattern", "Most B2B SaaS teams get this request")
    assert not is_supply("Plugin to have inventory pull from the same pile", "I run my company's Shopify and inventory is wrong")


def test_earning_reports_flag_marketing_and_classify_kind():
    now = int(time.time())
    rows = [_row("1", "SaaS", "At $550 MRR, what matters next?", "We hit $550 MRR all organic after 6 months.", now),
            _row("2", "WebDeveloperJobs", "How I'd make my first $10K selling SEO", "I'd charge $5,000 per client for SEO projects.", now, "agency"),
            _row("3", "forhire", "Client work this year", "As a freelancer I charged $2,400 per project to two clients.", now, "dev")]
    reps = {r["id"]: r for r in earning_reports(rows)}
    assert reps["1"]["kind"] == "product" and not reps["1"]["marketing"]
    assert reps["2"]["marketing"]
    assert reps["3"]["kind"] == "service"
    # someone else's money is not an earning report
    others = [_row("4", "SaaS", "Launch videos", "I made a launch video for YC startups who raised $1M+ last year.", now),
              _row("5", "micro_saas", "My first $7", "I know people here post $10k MRR screenshots. Someone paid $7 for my app.", now)]
    assert earning_reports(others) == []


def test_demand_counts_only_posts_the_scorers_accept(tmp_path):
    from src.intelligence.earning_insights import demand_ids
    path = _db(tmp_path)
    now = int(time.time())
    rows = [("op1", "smallbusiness", "finance1", "3 of 30 manual wire transfers to contractors bounced this month", OPERATOR, now - 86400,
             "/r/smallbusiness/comments/op1/x/", 5, 6),
            ("news1", "shopify", "newsbot", "This Week's Top E-commerce News Stories", "Shopify launched new AI features this week. " * 10,
             now - 86400, "/r/shopify/comments/news1/x/", 5, 6),
            ("hn_1", "hn_whoishiring", "acme", "Acme | Backend Engineer | REMOTE", "Acme | Backend Engineer | REMOTE\nPython", now - 86400,
             "https://news.ycombinator.com/item?id=1", 0, 0),
            ("hn_2", "hn_whoishiring", "me", "SEEKING WORK - India - Remote", "SEEKING WORK - India - Remote\nPython", now - 86400,
             "https://news.ycombinator.com/item?id=2", 0, 0)]
    with sqlite3.connect(path) as conn:
        conn.executemany("INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, score, num_comments) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", rows)
    with get_db_connection(path) as conn:
        assert demand_ids(conn, now - 30 * 86400, now) == {"op1", "hn_1"}


def test_rising_demand_ignores_sellers_and_adjusts_for_subreddit_mix():
    now = int(time.time())
    old, new = now - 60 * 86400, now - 5 * 86400
    rows = []
    # r/shopify: 40 earlier posts with 4 Shopify asks, 40 recent with 12 → growth ~3x
    for i in range(40):
        rows.append(_row(f"o{i}", "shopify", "Inventory sync on Shopify broken" if i < 4 else "Question about my store", "We run a store. budget $500", old))
        rows.append(_row(f"n{i}", "shopify", "Inventory sync on Shopify broken" if i < 12 else "Question about my store", "We run a store. budget $500", new))
    # many recent seller ads must not count
    rows += [_row(f"s{i}", "forhire", "[For Hire] Shopify expert", "I build Shopify stores, $30/hr", new) for i in range(50)]
    demand, n_recent, _ = rising_demand(rows, now)
    shop = next(d for d in demand if d["work"].startswith("Shopify"))
    assert shop["recent"] == 12 and shop["growth"] == pytest.approx(3.0)
    assert n_recent == 40


# --- warm network -----------------------------------------------------------------------------------------------------

def test_warm_contacts_are_tracked_like_leads_but_hidden_from_every_digest(tmp_path):
    from src.storage import warm_network
    path = _db(tmp_path)
    now = int(time.time())
    csv_path = tmp_path / "contacts.csv"
    csv_path.write_text("name,relation,org,reach,note\nRavi Kumar,ex-colleague,Acme Logistics,WhatsApp,runs ops\n"
                        "Meera Iyer,friend,,https://linkedin.com/in/x,\n,missing name,,,\n", encoding="utf-8")
    with get_db_connection(path) as conn:
        cid = warm_network.add_contact(conn, "Anil Shah", "past client", "Shah Traders", "WhatsApp", "manual invoices", now=now - 10 * 86400)
        assert cid == "warm_1" and warm_network.add_contact(conn, "anil shah", org="shah traders") == "warm_1"  # no duplicates
        assert warm_network.import_csv(conn, csv_path) == 2
        ghost, body = conn.execute("SELECT is_ghost, body FROM raw_posts WHERE reddit_post_id='warm_1'").fetchone()
        assert ghost == 1 and body == ""  # skipped by digests and legacy pipelines
        lead_tracking.mark(conn, "warm_1", "CONTACTED")
        assert ledger.channel_of(conn, "warm_1") == "warm"
        fu = lead_tracking.followups(conn, now + 4 * 86400)
        assert [f["link"] for f in fu if f["id"] == "warm_1"] == ["WhatsApp"]
        assert {c["id"]: c["status"] for c in warm_network.contacts(conn)}["warm_1"] == "CONTACTED"
    msg = warm_network.draft_warm({"name": "Ravi Kumar", "org": "Acme Logistics"})["dm"]
    assert msg.startswith("Hi Ravi,") and "at Acme Logistics" in msg and "http" not in msg


def test_queue_puts_warm_contacts_first_outside_the_reddit_allowance_and_nudges_when_empty(tmp_path, monkeypatch):
    from src.storage import warm_network
    path, now, leads, _ = _ops_db(tmp_path, n=5)
    live = lambda ids: [{"id": i, "_meta": {"retrieved_2nd_on": now}} for i in ids]
    with get_db_connection(path) as conn:
        q = daily_queue.build(conn, now=now, minutes=30, fetch=live)
        assert q["warm_total"] == 0 and "Add people you know" in daily_queue.render(q, [])
        for i in range(3):
            warm_network.add_contact(conn, f"Person {i}", "friend", f"Org {i}", now=now)
        q = daily_queue.build(conn, now=now, minutes=60, fetch=live)
        ids = [i["id"] for i in q["items"]]
        assert ids[0] == "warm_1" and {"warm_1", "warm_2", "warm_3"} <= set(ids)
        assert sum(1 for i in ids if daily_queue.is_reddit(i)) <= daily_queue.DEFAULT_REDDIT_ACTIONS
        text = daily_queue.render(q, [])
        assert "Someone you know: Person 0 (Org 0)" in text and "Add people you know" not in text


# --- partner leads ----------------------------------------------------------------------------------------------------

def test_partner_leads_find_paid_builders_for_agencies_and_founders():
    from src.intelligence.partner_leads import score_partner
    agency = score_partner("Looking for an automation specialist for ongoing paid client work",
                           "I run a small-business consulting company and work directly with clients. I handle strategy, I need someone to "
                           "build the technical side: missed-call to text follow-ups, CRM automation, website forms to CRM via webhooks.")
    assert agency["tier"] == "PARTNER" and not any("pay not stated" in f for f in agency["flags"])
    network = score_partner("Hiring: AI Automation / AI Agent Developers",
                            "I'm building a **network** of **developers** who can take an automation project from requirements to deployment. "
                            "DM me your tech stack and typical project rate.")
    assert network["tier"] == "PARTNER"
    founder = score_partner("Need a dev - any advice?", "Built a SaaS product for fitness coaches and already got 5 customers from cold "
                            "outreach. I vibe coded it and a lot of the code doesn't really work, so I need help on the developer side.")
    assert founder["tier"] == "FOUNDER"
    new = score_partner("Looking for AI Automation Developers & Freelancers - Long-Term, Paid",
                        "I'm starting a small AI automation agency. I'll handle client acquisition; looking for developers with n8n, "
                        "API integrations and Python. Paid per project.")
    assert new["tier"] == "NEW" and any("paying clients" in f for f in new["flags"])
    senior = score_partner("HIRING SOFTWARE DEVELOPERS", "Our software consulting firm is hiring developers. Minimum of 10 years of "
                           "professional software development experience in Python. Competitive salary.")
    assert any("10+ years" in f for f in senior["flags"])


def test_partner_leads_skip_unpaid_sales_and_story_posts():
    from src.intelligence.partner_leads import score_partner
    C = lambda t, b: score_partner(t, b)["tier"] == "C"
    assert C("Hiring: AI Automation Developer (commission-based)", "I run an AI automation agency with clients. Need a developer for "
             "n8n and voice agents. This is commission-only.")
    assert C("Looking for an AI Automation partner", "You have the product and the AI automation knowledge and I'll do the selling. "
             "Looking for developers with a working tool.")
    assert C("Need a reality check on my next move (10 years of dev/marketing experience)", "I ran a dev agency and built SaaS backends "
             "for clients, now I need some guidance on what to do next.")
    assert C("How to spot a bullshitter when hiring an AI automation agency", "Before hiring an automation agency for your business, "
             "ask them about API limits, CRM integrations and who maintains it.")
    assert C("Looking for a meta ads expert to run our ads", "Our SaaS has paying customers; we need an ads expert, percentage based payment.")
    assert C("Looking for App Development Agency Partners", "If you run a digital agency and receive app projects, let's connect! You handle "
             "the client relationship, and I'll handle the complete app development. Backend, API and payment integration.\nPortfolio: x")


def test_partner_leads_flag_website_design_work():
    from src.intelligence.partner_leads import score_partner
    r = score_partner("[HIRE] Freelance Website Designer / Developer", "I'm looking for a reliable freelance website developer for "
                      "ongoing client projects. WordPress, Webflow or Framer experience, contact forms and basic integrations. Paid per project.")
    assert r["tier"] == "PARTNER" and any("website design" in f for f in r["flags"])


def test_partner_draft_leads_with_reliability_and_asks_the_right_questions():
    from src.intelligence.reply_drafts import draft_partner
    p = draft_partner("Looking for an automation specialist", "crm", "PARTNER", {"experience_years": 3})["dm"]
    assert "small paid project" in p and "rate" in p and "http" not in p and "lined up" not in p
    assert "lined up" in draft_partner("Looking for AI devs", "agency", "NEW", {})["dm"]
    assert "without a rewrite" in draft_partner("Need a dev", "saas", "FOUNDER", {})["dm"]
