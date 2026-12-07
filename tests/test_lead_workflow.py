"""Lead workflow: tracking and follow-ups, thread enrichment, reply drafts and the composed digest."""
import sqlite3
import time

import pytest

from src.intelligence.lead_digest import compose, parse_post_id, replies_document, themes_section
from src.intelligence.lead_enrichment import apply_thread_signals, enrich_leads, thread_cell, thread_metrics
from src.intelligence.lead_scoring import score_leads
from src.intelligence.problem_leads import find_problem_leads
from src.intelligence.reply_drafts import categorize, draft_application, draft_problem, key_fragment, proof_of_work
from src.storage import lead_tracking
from src.storage.db import get_db_connection, init_db
from src.storage.repository import Repository

WIRE = ("finance for a games studio, about 40 contractors, 30 of them paid by wire from the bank portal every month. each one is its own form and the "
        "portal won't keep beneficiary details properly, so i type them in again and 3 of 30 bounced this month. Is there any way to batch this?")
HIRE_BODY = "We're hiring a backend engineer: Node, MongoDB and Redis, fully remote and open worldwide. Pay: $3,500/month for 30h/week."
PROFILE = {"experience_years": 3, "core_technologies": ["Node.js", "TypeScript", "Python"],
           "proof_of_work": [{"keywords": ["stripe", "webhook"], "line": "I built a Stripe webhook service."}]}


def _db(tmp_path):
    path = tmp_path / "workflow.db"
    init_db(path)
    return path


def _post(conn, pid, sub, author, title, body, ts=None, comments=0):
    conn.execute("INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, num_comments) VALUES (?,?,?,?,?,?,?,?)",
                 (pid, sub, author, title, body, ts or int(time.time()), f"/r/{sub}/comments/{pid}/x/", comments))


# ---------------------------------------------------------------- tracking
def test_tracking_marks_followups_and_funnel(tmp_path):
    path = _db(tmp_path)
    with get_db_connection(path) as conn:
        for pid in ("a1", "a2", "a3"):
            _post(conn, pid, "forhire", pid, f"[Hiring] Backend Engineer {pid}", HIRE_BODY)
        lead_tracking.record_seen(conn, [{"id": "a1", "tier": "A"}], "hiring")
        lead_tracking.mark(conn, "a1", "contacted", "sent application")
        lead_tracking.mark(conn, "a2", "REPLIED")
        lead_tracking.mark(conn, "a3", "PAID", amount=250, currency="USD")
        # age the contacted one: a follow-up is due after 3 days without a reply
        conn.execute("UPDATE prospect_reviews SET updated_at = datetime('now', '-4 days') WHERE reddit_post_id = 'a1'")
        fu = lead_tracking.followups(conn)
        assert [f["id"] for f in fu] == ["a1"] and fu[0]["days"] >= 3
        f = lead_tracking.funnel(conn)
        assert f["stages"] == {"contacted": 3, "replied": 2, "call": 1, "proposal": 1, "paid": 1}
        assert f["reply_rate"] == pytest.approx(2 / 3) and f["revenue"] == {"USD": 250}
        assert f["by_tier"]["hiring:A"]["contacted"] == 1


def test_mark_validates_status_amount_and_post(tmp_path):
    path = _db(tmp_path)
    with get_db_connection(path) as conn:
        _post(conn, "p1", "forhire", "x", "[Hiring] Dev", HIRE_BODY)
        with pytest.raises(ValueError):
            lead_tracking.mark(conn, "p1", "MAYBE")
        with pytest.raises(ValueError):
            lead_tracking.mark(conn, "p1", "PAID")          # PAID needs a positive amount
        with pytest.raises(ValueError):
            lead_tracking.mark(conn, "missing", "CONTACTED")  # unknown post


def test_first_run_has_no_new_badges_then_only_truly_new_leads_are_new(tmp_path):
    path = _db(tmp_path)
    with get_db_connection(path) as conn:
        first = lead_tracking.record_seen(conn, [{"id": "a", "tier": "A"}, {"id": "b", "tier": "B"}], "hiring", now=1000)
        assert first == set()                                   # everything is new the first time, so the badge would be noise
        second = lead_tracking.record_seen(conn, [{"id": "a", "tier": "A"}, {"id": "c", "tier": "A"}], "hiring", now=2000)
        assert second == {"c"}


def test_parse_post_id_accepts_links_and_ids():
    assert parse_post_id("https://www.reddit.com/r/forhire/comments/1xy9abc/hiring_backend/") == "1xy9abc"
    assert parse_post_id("1xy9abc") == "1xy9abc"


# ---------------------------------------------------------------- enrichment
def _c(author, body):
    return {"author": author, "body": body}


def test_thread_metrics_detects_live_op_solved_pitches_and_applicants():
    comments = [_c("owner", "Thanks, that worked! Fixed it by using the batch upload."), _c("freelancer1", "DM me, I can help build this for you."),
                _c("freelancer2", "I can help with this, reach out."), _c("helper", "You should check whether your bank offers a bulk upload file. " * 3),
                _c("jobhunter", "DM'd you"), _c("[deleted]", "I can help")]
    t = thread_metrics(comments, "Owner")
    assert t["op_active"] and t["op_replies"] == 1 and t["solved"]
    assert t["pitches"] == 2 and t["applicants"] == 1 and t["answers"] == 1
    quiet = thread_metrics([_c("a", "interesting"), _c("b", "same here"), _c("c", "following")], "owner")
    assert not quiet["op_active"] and not quiet["solved"] and quiet["pitches"] == 0


def test_apply_thread_signals_rewards_live_uncrowded_threads_and_flags_crowded_ones():
    live = apply_thread_signals({"score": 6, "reasons": [], "flags": []},
                                {"comments": 4, "op_replies": 2, "op_active": True, "solved": False, "pitches": 0, "applicants": 0, "answers": 2})
    assert live["score"] == 8.0 and any("live human" in r for r in live["reasons"]) and any("nobody has pitched" in r for r in live["reasons"])
    crowded = apply_thread_signals({"score": 6, "reasons": [], "flags": []},
                                   {"comments": 9, "op_replies": 0, "op_active": False, "solved": False, "pitches": 4, "applicants": 6, "answers": 0})
    assert crowded["score"] < 6 and any("crowded" in f for f in crowded["flags"]) and any("applicants" in f for f in crowded["flags"])
    solved = apply_thread_signals({"score": 6, "reasons": [], "flags": []},
                                  {"comments": 3, "op_replies": 1, "op_active": True, "solved": True, "pitches": 0, "applicants": 0, "answers": 1})
    assert solved["solved"] is True
    assert thread_cell({"thread": {"op_active": True, "op_replies": 2, "pitches": 1, "applicants": 0, "comments": 7}}) == "OP replied 2x, 1 pitched, 7 comments"


class FakeAdapter:
    def __init__(self, fail_ids=()):
        self.calls, self.fail_ids = [], set(fail_ids)

    def fetch_comments(self, post_id, limit=100, max_pages=5):
        self.calls.append(post_id)
        if post_id in self.fail_ids:
            raise RuntimeError("network down")
        yield {"reddit_comment_id": f"{post_id}_1", "reddit_post_id": post_id, "parent_id": None, "author": "owner", "body": "it works now, solved", "created_utc": 1, "score": 1}
        yield {"reddit_comment_id": f"{post_id}_2", "reddit_post_id": post_id, "parent_id": None, "author": "x", "body": "dm me I can help", "created_utc": 2, "score": 1}


def test_enrich_leads_stores_comments_survives_a_failing_thread_and_respects_top_n(tmp_path):
    path = _db(tmp_path)
    with get_db_connection(path) as conn:
        for pid in ("l1", "l2", "l3"):
            _post(conn, pid, "smallbusiness", "owner", f"t{pid}", "body " * 60, ts=int(time.time()) - 9 * 86400)
        conn.commit()  # release the write lock: the repository writes comments on its own connection
        leads = [{"id": p, "author": "owner", "created": int(time.time()) - 9 * 86400, "score": 5, "reasons": [], "flags": []} for p in ("l1", "l2", "l3")]
        adapter = FakeAdapter(fail_ids={"l2"})
        enrich_leads(conn, Repository(str(path)), adapter, leads, top_n=2)
        assert adapter.calls == ["l1", "l2"]                          # l3 is beyond top_n, never fetched
        assert leads[0]["thread"]["solved"] and leads[0]["thread"]["pitches"] == 1
        assert "thread" not in leads[1] and "thread" not in leads[2]  # failure and out-of-range leave the lead untouched


# ---------------------------------------------------------------- drafts
def test_categorize_separates_manual_bank_payouts_from_provider_payment_bugs():
    assert categorize(WIRE) == "payouts_batch"
    assert categorize("Stripe webhooks fire twice and customers get charged duplicate subscription invoices") == "payments_billing"
    assert categorize("Our production app has been down since Monday, urgent") == "outage_rescue"
    assert categorize("hello there") == "general"


def test_problem_draft_quotes_the_telling_sentence_gives_matching_advice_and_never_cuts_mid_word():
    d = draft_problem("3 of 30 manual wire transfers to international contractors bounced this month", WIRE, PROFILE)
    assert d["category"] == "payouts_batch"
    assert "bulk-upload" in d["public_reply"] and "idempotency" not in d["public_reply"]   # the right advice, not the Stripe advice
    assert "“" in d["public_reply"] and "bounced thi." not in d["dm"]
    assert "Node.js / TypeScript / Python" in d["dm"] and "[your availability" in d["dm"]
    frag = key_fragment(WIRE)
    assert frag and "3 of 30" in frag or "beneficiary" in frag


def test_proof_of_work_only_appears_when_relevant():
    assert proof_of_work("Stripe webhook keeps duplicating charges", PROFILE) == "I built a Stripe webhook service."
    assert proof_of_work("my spreadsheet is a mess", PROFILE) is None
    pay = draft_problem("Stripe webhooks duplicate invoices", "Our Stripe webhook handler processes events twice and customers are charged twice every week.", PROFILE)
    assert "I built a Stripe webhook service." in pay["dm"]


def test_application_draft_uses_display_names_and_asks_for_budget_only_when_missing():
    with_pay = draft_application("[Hiring] Backend Engineer, Node/TypeScript | $3,500/month", HIRE_BODY, ["node", "typescript", "mongodb"], "3500 USD/mo", PROFILE)
    assert "Node.js, TypeScript, MongoDB" in with_pay["dm"] and "budget" not in with_pay["dm"]
    without = draft_application("[Hiring] Backend Engineer", "Node developer needed", ["node"], None, PROFILE)
    assert "budget or rate" in without["dm"]


# ---------------------------------------------------------------- compose
def test_compose_hides_actioned_and_solved_shows_followups_and_writes_replies(tmp_path):
    path = _db(tmp_path)
    now = int(time.time())
    with get_db_connection(path) as conn:
        _post(conn, "h1", "forhire", "alice", "[Hiring] Remote Backend Engineer - Node, MongoDB - $3,500/month", HIRE_BODY)
        _post(conn, "h2", "forhire", "bob", "[Hiring] Remote Python Engineer - FastAPI - $40/hour", "We are hiring a Python engineer, FastAPI and Postgres, remote worldwide, $40/hour.")
        _post(conn, "p1", "smallbusiness", "carol", "3 of 30 manual wire transfers bounced this month", WIRE + " " + WIRE)
        conn.commit()
        hiring, problems = score_leads(conn, now - 86400), find_problem_leads(conn, now - 86400)
        assert {l["id"] for l in hiring} >= {"h1", "h2"} and [l["id"] for l in problems] == ["p1"]
        lead_tracking.mark(conn, "h2", "CONTACTED", "applied by DM")
        conn.execute("UPDATE prospect_reviews SET updated_at = datetime('now', '-5 days') WHERE reddit_post_id = 'h2'")
        problems[0]["solved"] = True                                   # the OP said it is solved
        out = compose(conn, hiring, problems, 45, set(), set(), now=now)
    assert [l["id"] for l in out["hiring"]] == ["h1"]                   # h2 hidden: already contacted
    assert out["problems"] == [] and out["hidden"] == {"actioned": 1, "solved": 1}
    assert "## Follow-ups due" in out["digest"] and "applied by DM" in out["digest"]
    assert "Hidden: 1 you already actioned, 1 the poster says are solved." in out["digest"]
    assert "Application" not in out["replies"] or "Hiring (A)" in out["replies"]
    assert "[GitHub / portfolio link]" in out["replies"]


def test_themes_group_by_problem_type_and_count_independent_authors():
    leads = [{"title": "wire transfers bounce", "snippet": "paid by wire from the bank portal", "author": "a", "score": 8},
             {"title": "bank portal payroll retyping", "snippet": "payroll batch contractor payments", "author": "b", "score": 7},
             {"title": "inventory out of sync", "snippet": "orders and stock sync between shopify and warehouse", "author": "c", "score": 7},
             {"title": "low ranked noise about invoices", "snippet": "invoice invoice invoice", "author": "d", "score": 4}]
    text = "\n".join(themes_section(leads))
    assert "Batch payouts / manual bank entry | 2 | 2" in text
    assert "top-ranked problem leads" in text and "invoices" not in text   # the low-scoring lead is not counted
    assert themes_section([]) == []


def test_first_run_flag_is_shared_across_lists_recorded_in_one_run(tmp_path):
    """Regression: recording a second list after the first made every problem lead look new on the very first run."""
    path = _db(tmp_path)
    with get_db_connection(path) as conn:
        first = lead_tracking.is_first_run(conn)
        assert first is True
        assert lead_tracking.record_seen(conn, [{"id": "h", "tier": "A"}], "hiring", now=1, first_run=first) == set()
        assert lead_tracking.record_seen(conn, [{"id": "p", "tier": "PROBLEM"}], "problem", now=1, first_run=first) == set()
        later = lead_tracking.is_first_run(conn)
        assert later is False
        assert lead_tracking.record_seen(conn, [{"id": "p2", "tier": "PROBLEM"}], "problem", now=2, first_run=later) == {"p2"}


def test_compose_ranks_fresh_leads_up_and_flags_stale_ones(tmp_path):
    path = _db(tmp_path)
    now = int(time.time())
    with get_db_connection(path) as conn:
        _post(conn, "f1", "forhire", "a", "[Hiring] Backend Engineer", HIRE_BODY, ts=now - 3600)
        _post(conn, "o1", "forhire", "b", "[Hiring] Backend Engineer too", HIRE_BODY, ts=now - 40 * 86400)
        conn.commit()
        fresh = {"id": "f1", "tier": "A", "score": 5.0, "created": now - 3600, "reasons": [], "flags": [], "facts": {}, "title": "x", "sub": "forhire", "link": "", "overlap": []}
        old = {"id": "o1", "tier": "A", "score": 5.0, "created": now - 40 * 86400, "reasons": [], "flags": [], "facts": {}, "title": "y", "sub": "forhire", "link": "", "overlap": []}
        out = compose(conn, [old, fresh], [], 100, set(), set(), now=now)
    assert [l["id"] for l in out["hiring"]] == ["f1", "o1"]
    assert any("fresh" in r for r in out["hiring"][0]["reasons"]) and any("probably stale" in f for f in out["hiring"][1]["flags"])


def test_apply_stored_threads_uses_comments_already_in_the_database(tmp_path):
    from src.intelligence.lead_enrichment import apply_stored_threads
    path = _db(tmp_path)
    with get_db_connection(path) as conn:
        _post(conn, "t1", "smallbusiness", "owner", "t", "body " * 60)
        conn.execute("INSERT INTO raw_comments (reddit_comment_id, reddit_post_id, author, body, created_utc, score) VALUES ('c1','t1','owner','that worked, solved',1,1)")
        conn.commit()
        leads = [{"id": "t1", "author": "owner", "score": 5, "reasons": [], "flags": []}, {"id": "none", "author": "x", "score": 5, "reasons": [], "flags": []}]
        assert apply_stored_threads(conn, leads) == 1
    assert leads[0]["solved"] and "thread" not in leads[1]
