"""Extraction must read pay, experience, skills and geography without counting non-salary numbers."""
import sqlite3
import time

from src.intelligence.career_report import build_report, percentile, summarize
from src.intelligence.extractors import (
    extract_comp_mentions, extract_interview_facts, extract_job_facts, extract_skills, extract_usd_pay,
    extract_yoe, find_companies, india_eligibility, is_promotional, yoe_band,
)
from src.intelligence.interview_engine import analyze_interview, refresh_interview_intelligence
from src.intelligence.job_engine import refresh_job_intelligence
from src.storage.db import get_db_connection, init_db


def kinds(text):
    return [(m["kind"], m["mid"]) for m in extract_comp_mentions(text)]


def test_inr_pay_is_labelled_by_nearby_words():
    assert kinds("3 YOE, current 14 LPA, expecting 22 LPA") == [("current", 14.0), ("expected", 22.0)]
    assert kinds("Received an offer of 9 LPA. HR mentioned their budget is 10 LPA, but I requested 15 LPA") == [
        ("offer", 9.0), ("offer", 10.0), ("expected", 15.0)]
    assert kinds("30L SDE-2 offer at Snabbit") == [("offer", 30.0)]
    assert kinds("I moved to CG Power at 32 LPA") == [("current", 32.0)]


def test_ranges_crores_and_monthly_figures_are_normalised_to_lpa():
    assert extract_comp_mentions("CTC: 38-40 LPA")[0]["mid"] == 39.0
    assert kinds("My CTC is 1.2 cr and I want to switch")[0][1] == 120.0
    assert kinds("Currently drawing ₹85k per month in hand")[0][1] == 10.2
    # a monthly figure written in lakh is monthly, not annual
    assert kinds("my monthly income is approximately 2.95 lakh")[0][1] == 35.4


def test_non_salary_numbers_are_not_pay():
    assert kinds("We have 5 lakh users on our platform") == []
    assert kinds("HR said 45L fixed 5L relocation 5L joining bonus")[1:] == [("component", 5.0), ("component", 5.0)]
    assert kinds("34.4 LPA fixed, 2.6 L variable")[1][0] == "component"
    assert kinds("major medical expenses of around 7L this year") == []  # below-range guard or expense label
    assert kinds("reached 20LPA base, around 1.3 Cr personal portfolio")[-1][0] == "other"
    assert kinds("stipend of ₹25,000 per month for the internship")[0][0] == "stipend"
    assert kinds("I earn 50 lpa, wife earns 4 lpa") == [("current", 50.0), ("other", 4.0)]
    assert kinds("My last job paid 6 LPA")[0][0] == "past"
    # differences and the previous figure in "X, up from Y" are not the current/offer level
    assert kinds("Recro is paying 5lac less compared to Capco, both below 30lpa")[0][0] == "delta"
    assert kinds("I got the offer (13.5 LPA, up from 10.5 LPA)") == [("offer", 13.5), ("past", 10.5)]


def test_usd_pay_requires_a_unit_and_skips_per_task_prices():
    pay = lambda t: [(p["lo"], p["hi"], p["unit"]) for p in extract_usd_pay(t)]
    assert pay("$60-$90 / hour") == [(60.0, 90.0, "hr")]
    assert pay("$3,000-$4,000/month") == [(3000.0, 4000.0, "mo")]
    assert pay("$170k-200k") == [(170000.0, 200000.0, "yr")]
    assert pay("$10 per clip") == []
    assert pay("$30") == []


def test_experience_and_bands():
    assert extract_yoe("5+ YOE Java backend") == 5.0
    assert extract_yoe("I have 3.5 years of experience") == 3.5
    assert extract_yoe("Graduated, a fresher looking for a job") == 0.0
    assert extract_yoe("5 years gap after college") is None
    assert [yoe_band(x) for x in (0.5, 2, 4, 6, 10, 15, None)] == ["0-1", "1-3", "3-5", "5-8", "8-12", "12+", "unknown"]


def test_companies_skills_and_promotions():
    assert [c["name"] for c in find_companies("offers from Atos and Swiggy")] == ["Atos", "Swiggy"]
    skills = extract_skills("Node.js, Express, React, TypeScript, PostgreSQL, Stripe webhooks, LangChain and n8n")["all"]
    assert {"node", "express", "react", "typescript", "postgres", "stripe", "webhooks", "langchain", "n8n"} <= set(skills)
    assert "java" not in extract_skills("JavaScript and React Native developer")["all"]
    assert "rest_api" not in extract_skills("send an API request to our API")["all"]
    assert is_promotional("Assured placement with 8-12 LPA package, enroll now")
    assert not is_promotional("Got an offer of 12 LPA from Infosys")


def test_geography_and_job_facts():
    assert india_eligibility("[Hiring] [Remote, India / LatAm] Python reviewers", "") == "yes"
    assert india_eligibility("[HIRING] Remote Fullstack Developer", "Must be authorized to work in the US") == "restricted"
    facts = extract_job_facts("[Hiring] Remote Python Backend Engineers for AI Code Review | $60-90/hour",
                              "FastAPI, Postgres and AWS. 3+ years experience. Work from anywhere.")
    assert facts["compensation"] == 75.0 and facts["currency"] == "USD/hr"
    assert facts["ai_eval_gig"] and facts["company_type"] == "ai_training_vendor"
    assert {"python", "fastapi", "postgres", "aws"} <= set(facts["skills"])
    assert facts["databases"] == ["postgres"] and facts["cloud"] == ["aws"]
    assert facts["experience_required"] == "3+ yrs" and facts["india_eligibility"] == "yes"
    onsite = extract_job_facts("[Hiring] [Palo Alto, CA] Senior Engineer", "On-site role")
    assert onsite["india_eligibility"] == "restricted"


def test_interview_gate_keeps_debriefs_and_rejects_ads_and_advice():
    debrief = analyze_interview(
        "Amazon SDE-2 interview experience",
        "I had 4 YoE. Round 1 was DSA, they asked a rate limiter design. Round 2 system design. Offer 38 LPA.", "developersIndia")
    assert debrief and debrief["company"] == "Amazon" and debrief["experience_level"] == "4 YOE"
    assert "38 LPA" in debrief["compensation_discussed"]
    assert analyze_interview("Not getting interview calls", "I have applied everywhere and nothing works for me at all.", "developersIndia") is None
    assert analyze_interview("[FOR HIRE] Full stack", "I interviewed well, round 1 is cleared. DM me for hire.", "forhire") is None
    assert extract_interview_facts("x", "I was rejected because of weak system design")["rejection_reason"]


def test_summaries_suppress_small_samples():
    assert summarize([1, 2, 3, 4]) is None
    assert summarize([1, 2, 3, 4, 5])["median"] == 3
    assert percentile([10, 20, 30, 40], 0.5) == 25


def _db(tmp_path):
    path = tmp_path / "report.db"
    init_db(path)
    return path


def _insert_post(conn, pid, sub, title, body, ts, author=None):
    conn.execute(
        "INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink) VALUES (?,?,?,?,?,?,?)",
        (pid, sub, author or f"user_{pid}", title, body, ts, f"/r/{sub}/comments/{pid}/x/"))


def test_report_end_to_end_and_refresh_fills_empty_job_fields(tmp_path):
    path = _db(tmp_path)
    now = int(time.time())
    with sqlite3.connect(path) as conn:
        for i, lpa in enumerate([14, 15, 16, 18, 20, 22]):
            _insert_post(conn, f"c{i}", "developersIndia", f"{lpa} LPA at 3 YOE, is this fair?",
                         f"I have 3 YOE and my current CTC is {lpa} LPA working with Node and React.", now - i * 3600)
        _insert_post(conn, "ad1", "developersIndia", "Course", "Assured placement with 30 LPA package, enroll now", now)
        _insert_post(conn, "j1", "PythonJobs", "[Hiring] [Remote, India] Python engineers | $60-90/hour",
                     "Python, FastAPI and AWS for AI code review. Work from anywhere. 3+ years experience.", now)
        conn.execute("INSERT INTO job_intelligence (reddit_post_id, role_title, skills_json, created_utc) VALUES "
                     "('j1', 'x', '[]', ?)", (now,))
    with get_db_connection(path) as conn:
        stats = refresh_job_intelligence(conn)
        refresh_interview_intelligence(conn)
        assert stats["with_compensation"] == 1
        row = conn.execute("SELECT compensation, currency, location FROM job_intelligence WHERE reddit_post_id='j1'").fetchone()
        assert row["compensation"] == 75.0 and row["currency"] == "USD/hr"
        report = build_report(conn, days=30, profile={"experience_years": 3, "career_target": {"ctc_inr_lpa": "15-20"}}, now=now + 60)
    assert "| 3-5 | 17.0" in report or "| 3-5 | 16" in report  # six current observations in the 3-5 band
    assert "30.0" not in report and "ad1" not in report  # coaching ad excluded from pay figures
    assert "Where you sit against your target" in report and "peer median" in report
    assert "AI evaluation / code-review" in report
    assert "no comments are stored" in report


def _gold_result(g):
    import src.intelligence.extractors as ex
    cands = [m for m in ex.extract_comp_mentions(g["text"]) if abs(m["mid"] - g["mid"]) < 0.05]
    if not cands:
        return False
    m = min(cands, key=lambda c: abs(c["pos"] - g["rel"]))
    if g["expect"] == "nonpay":
        return m["kind"] in ex.NON_PAY_KINDS
    if m["kind"] in ex.NON_PAY_KINDS:
        return False
    if g.get("kind") and m["kind"] != g["kind"]:
        return False
    return not (g.get("not_kind") and m["kind"] == g["not_kind"])


def test_pay_extraction_against_hand_judged_gold_set():
    """155 real developersIndia pay mentions judged by hand (sets A, B, C drawn with different seeds).

    Known unresolved cases stay in the set on purpose: a figure used as a rough idea of a fresher
    package, 'every listing over 9LPA', and an 'Up to 3.6 LPA' incentive range labelled current.
    The floor guards against regressions; raise it only after re-judging fresh samples.
    """
    import json
    from pathlib import Path
    gold = json.loads((Path(__file__).parent / "fixtures" / "pay_gold.json").read_text(encoding="utf-8"))
    passed = sum(_gold_result(g) for g in gold)
    assert len(gold) >= 150
    assert passed / len(gold) >= 0.95, f"gold accuracy fell to {passed}/{len(gold)}"


def test_interview_gate_rejects_preparation_and_other_peoples_interviews():
    prep = analyze_interview(
        "Amazon interview round 1 tomorrow - what should I expect?",
        "I have my round 1 interview tomorrow for SDE-1. They will ask DSA. What should I expect in round 1 and round 2?", "developersIndia")
    assert prep is None
    mock = analyze_interview(
        "What I learned from conducting a mock interview",
        "I conducted a mock interview recently. I asked a Java question, they asked me to explain it, round 1 went fine.", "developersIndia")
    assert mock is None
    soft = analyze_interview(
        "Got rejected in final round at Cognizant - any advice?",
        "I cleared round 1, round 2 and round 3. In the final round they asked me system design and gave negative feedback. Result: rejected.",
        "developersIndia")
    assert soft and soft["round_type"] == "system_design"  # a soft cue ("any advice") does not veto a strong narrative


def test_company_detection_ignores_platforms_and_tools_and_finds_later_mentions():
    from src.intelligence.extractors import nearest_company
    assert find_companies("500 followers on LinkedIn and a Java, Spring Boot, Oracle stack") == []
    assert [c["name"] for c in find_companies("joined Oracle Cloud Infrastructure as SDE")] == ["Oracle"]
    # a company mentioned twice: the mention next to the figure must win, not the first one in the post
    text = "Infosys rejected me last year. " + "x " * 60 + "Now Swiggy offered 24 LPA"
    pos = text.index("24 LPA")
    assert nearest_company(text, pos)["name"] == "Swiggy"
    assert nearest_company("Infosys " + "x " * 60 + "offer 20 LPA", len("Infosys " + "x " * 60)) is None  # too far away to trust


def test_company_patterns_match_the_capitalisation_people_actually_write():
    names = lambda t: sorted(c["name"] for c in find_companies(t))
    assert names("Got offers from TCS, Cognizant, EY, ZS, IBM, EPAM, HCL, Citi and UBS") == \
        sorted(["Cognizant", "Citi", "EPAM", "EY", "HCL", "IBM", "TCS", "UBS", "ZS"])
    # common words must not read as employers
    assert names("a meta tag, visa process, persistent applicants, apple pie, dell laptop, cred score") == []
    from src.intelligence.extractors import nearest_company
    t = "Cognizant: 12.5 LPA and LTI Mindtree 14 LPA"
    assert nearest_company(t, t.index("12.5"))["name"] == "Cognizant"
    t = "EY - 20 LPA (2 LPA variable) Bounteous x Accolite (Morgan Stanley)"
    assert nearest_company(t, t.index("20 LPA"))["name"] == "EY"


def test_monthly_take_home_and_dated_ladder_entries():
    assert kinds("I'm 3.4 yoe, I get 24 LPA! I take 2 lakhs home.")[-1][1] == 24.0  # 2 lakh home pay is monthly (24 LPA)
    ladder = kinds("my progression: - 2021: 3.6 LPA - 2024: 14 LPA - 2025: 18 LPA")
    assert [k for k, _ in ladder] == ["past", "past", "past"]
