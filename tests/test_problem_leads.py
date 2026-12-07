"""Problem leads: real operators with a fixable problem, with sellers, researchers, vendors and seeded stories filtered out."""
import sqlite3
import time

from src.intelligence.problem_leads import build_problem_section, duplicate_stories, find_problem_leads, score_problem
from src.storage.db import get_db_connection, init_db

GENUINE = ("We run a small e-commerce business and about 30% of our orders now go outside the US. Customs paperwork is eating our afternoons and a few "
           "shipments were held at the border because the commercial invoice was wrong. We fill every form in by hand from Shopify exports and "
           "Google Sheets. Is there an integration or someone who can build this so duties and customs docs are generated automatically?")


def tier(title, body, **kw):
    return score_problem(title, body, **kw)["tier"]


def test_operator_with_a_manual_workaround_and_a_fixable_area_ranks():
    assert tier("International shipping paperwork is eating our afternoons", GENUINE) in ("PROBLEM", "WATCH")


def test_urgent_business_critical_outage_scores_higher_than_a_calm_one():
    outage = ("Our business-critical CRM, used across four fitness clubs, has been down since November 23. We run the clubs on it for member invoices and "
              "bookings and the app stopped publishing. Our developer is gone and we need someone to fix the production deployment urgently.")
    calm = outage.replace("urgently", "sometime").replace("business-critical ", "").replace("has been down since November 23", "is slow")
    a, b = score_problem("Production app down", outage), score_problem("App is slow", calm)
    assert a["tier"] in ("PROBLEM", "WATCH") and a["score"] > b["score"]
    assert "urgent / business-critical" in a["reasons"]


def test_sellers_researchers_vendors_and_consumers_are_rejected():
    assert tier("I build custom automations for small businesses", "I help small businesses automate invoices and spreadsheets. DM me for a quote.") == "C"
    assert tier("What's one task you wish you could automate?", "I'm researching how small businesses work and I'd love to hear from owners. "
                "I'm not pitching anything, I just want to understand your manual spreadsheet problems before building a tool.") == "C"
    assert tier("Agency owners: how do you handle client data?", "I'm a small automation agency owner and my clients send messy spreadsheets and CSV exports "
                "that break every integration we build for them every week.") == "C"
    assert tier("Replit project not loading", "I'm not a developer, this is a passion project and I am on the free plan because I can't afford more.") == "C"
    assert tier("I finally got my first paying customer", "We launched our SaaS ten months ago and today we got our first paying customer for the API product.") == "C"


def test_legal_tax_and_platform_support_topics_are_not_developer_problems():
    assert tier("Closing my LLC with an NOL", "We run a small business and need to close it before year end. The tax and legal side of the lease, "
                "the landlord and the liquidator is confusing and I need help with the paperwork.") == "C"
    assert tier("Store flagged", "Shopify has flagged my store and I have orders to fulfil. We run the store from Google Sheets and WhatsApp orders manually.") == "C"


def test_leaks_from_the_2026_11_30_digest_are_rejected():
    # sellers who opened with "I've built" / "Selling my"
    assert tier("Selling my Agentic software that makes calls and emails your prospects",
                "I've built an Agentic software that makes calls, emails your prospects and generates reports. I used it for my business "
                "because our team spent hours on manual follow-ups in spreadsheets and the CRM sync kept failing.") == "C"
    assert tier("Feedback on a couple AI agents", "I've built a couple AI agents and am curious to get some feedback on them. We run a small "
                "business and the invoices workflow and CRM sync were manual in spreadsheets before.") == "C"
    # content marketing and stories
    assert tier("The integration sidecar pattern", "Most B2B SaaS teams get this request sooner or later. A bigger customer needs the product to "
                "sync with their NetSuite setup or send webhooks in a format their middleware expects, and the integration keeps failing.") == "C"
    assert tier("The simplest way to save $19,000 annually in customer support", "At my previous company, we had multiple internal tools, "
                "custom CRM systems and dashboards. Our customers kept asking the same questions and tickets were handled manually.") == "C"
    # research, venting, cost-sharing, price shopping, financing
    assert tier("What B2B software or micro-SaaS ideas are actually booming right now?", "My Team Lead asked me to research high-demand "
                "software products we can build. Our team handles invoices and CRM integrations for clients manually in spreadsheets.") == "C"
    assert tier("mobile diesel mechanics in az", "I'm posting here mainly just to vent a little. I run my business doing mobile repairs and our "
                "invoices and scheduling are manual in spreadsheets and keep failing to sync.") == "C"
    assert tier("Jungle Scout Brand Owner – Annual Subscription Cost Sharing", "I'm looking for 9 other people to split the annual cost. "
                "We run a store and our inventory reports and tracking are manual in spreadsheets.") == "C"
    assert tier("Credit card processing for keyed in transactions?", "What do you guys like using for the lowest fees? We run a parts business, "
                "about $15k a month in payments, and reconcile invoices manually in Excel.") == "C"
    assert tier("Syndicated Line of Credit Question", "We own a clinic and our invoices and payments tracking is manual in spreadsheets.") == "C"
    # from the 2026-12-02 refresh: a sourcing agency's pitch and ad-spend / SEO growth questions
    assert tier("We help businesses source Toys, Stationery & Sports goods in bulk from India & China", "We run a lean procurement team "
                "based in India. Our clients' orders and invoices used to be tracked manually in spreadsheets and the supplier sync kept failing.") == "C"
    assert tier("New ecomm, 1 sale/day. How to scale beyond?", "I run a small store with orders around $99-169. ~$100/day ad spend on Meta ads, "
                "one sales campaign. Our order tracking and reports are manual in a spreadsheet.") == "C"
    assert tier("My SEO is finally working, but my store still has almost no sales", "I own a winemaking company. Online we have two "
                "WooCommerce storefronts with 640 products and our inventory sync to the shop is manual in spreadsheets.") == "C"
    assert tier("My brand name checker got 3,492 checks since I posted it here 3 weeks ago", "About 3 weeks ago I showed my brand name checker "
                "here. We run a small brand studio and our reports and tracking were manual in spreadsheets before.") == "C"
    # the genuine story is untouched
    assert tier("International shipping paperwork is eating our afternoons", GENUINE) in ("PROBLEM", "WATCH")


def test_operator_describing_their_own_process_is_not_mistaken_for_a_seller():
    body = GENUINE.replace("We fill every form in by hand", "We've built our whole order process around Google Sheets and four Zapier zaps "
                           "and we fill every form in by hand")
    assert "We've built" in body
    assert tier("Our Sheets + Zapier customs paperwork keeps breaking", body) in ("PROBLEM", "WATCH")


def test_find_problem_leads_merges_one_authors_crossposts(tmp_path):
    path = tmp_path / "xpost.db"
    init_db(path)
    now = int(time.time())
    rows = [("x1", "smallbusiness", "owner1", "International shipping paperwork is eating our afternoons", GENUINE, now, 2),
            ("x2", "ecommerce", "owner1", "International shipping paperwork is eating our afternoons", GENUINE, now, 9)]
    with sqlite3.connect(path) as conn:
        conn.executemany("INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, num_comments) "
                         "VALUES (?,?,?,?,?,?,'/r/x/comments/1/x/',?)", rows)
    with get_db_connection(path) as conn:
        leads = find_problem_leads(conn, now - 86400)
    assert [l["id"] for l in leads] == ["x2"]  # the copy with more comments
    assert "also posted in r/smallbusiness" in leads[0]["flags"]


def test_heavy_posters_and_seeded_duplicates_are_rejected():
    assert tier("International shipping paperwork", GENUINE, author_posts=12) == "C"
    assert tier("International shipping paperwork", GENUINE, duplicate_of="other") == "C"


def _row(i, author, title, body):
    return {"id": i, "author": author, "title": title, "body": body}


def test_duplicate_stories_flag_one_pitch_posted_under_two_accounts_but_not_one_author_or_different_stories():
    a = ("I run a small ecommerce business with around 15 employees. Orders, supplier payments, invoices, there is always something to check and match. "
         "I tried codex and anvita mate but data does not always sync and workflows stop halfway, so I still check the results manually.")
    b = ("I run a small e-commerce business with about 15 employees and admin work eats our time: orders, supplier payments, invoices and customer tickets. "
         "I tried tools like codex, openclaw and anvita mate but information does not sync and tasks stop halfway, and I check everything manually.")
    c = ("We operate a bakery with three ovens and a delivery van. Our flour supplier changed prices twice this quarter and we reprice every product by hand "
         "in a notebook before opening, which takes about two hours every morning.")
    rows = [_row("1", "alice", "t1", a), _row("2", "bob", "t2", b), _row("3", "carol", "t3", c), _row("4", "alice", "t4", a)]
    dups = duplicate_stories(rows)
    assert dups.get("2") == "1" or dups.get("1") == "2"          # same story, different authors
    assert "3" not in dups                                        # an unrelated story is left alone
    assert dups.get("4") in (None, "2")                           # the same author repeating herself is not "another author"


def test_find_problem_leads_end_to_end_ranks_genuine_post_and_drops_noise(tmp_path):
    path = tmp_path / "problems.db"
    init_db(path)
    now = int(time.time())
    rows = [
        ("g1", "ecommerce", "owner1", "International shipping paperwork is eating our afternoons", GENUINE, now, 8),
        ("s1", "smallbusiness", "seller1", "I build custom automations for small businesses",
         "I help small businesses automate invoices and spreadsheets. DM me for a quote. " * 4, now, 1),
        ("r1", "smallbusiness", "res1", "What task do you wish you could automate?",
         "I'm researching small business pain and would love to hear from owners about manual spreadsheet work before building a tool. " * 3, now, 3),
    ]
    with sqlite3.connect(path) as conn:
        conn.executemany("INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, num_comments) "
                         "VALUES (?,?,?,?,?,?,'/r/x/comments/1/x/',?)", rows)
    with get_db_connection(path) as conn:
        leads = find_problem_leads(conn, now - 86400)
    assert [l["id"] for l in leads] == ["g1"]
    section = build_problem_section(leads)
    assert "International shipping paperwork" in section and "reddit.com" in section and "What they said" in section


def test_vendors_describing_what_their_team_built_are_not_buyers():
    body = ("Over the past year our team built a school management ERP for private schools in India. A few things surprised us about invoices, "
            "attendance sync and manual fee collection that might help other builders.")
    assert tier("What we learned building a school ERP and why we ended up simplifying it", body) == "C"


def test_trades_subreddits_are_not_scanned():
    from src.intelligence.problem_leads import PROBLEM_SUBS
    assert not {"plumbing", "hvac", "contractor"} & set(PROBLEM_SUBS)


def test_evaluating_or_transitioning_to_nocode_builders_is_rejected():
    body = ("Our operations team currently relies on a bloated Google Sheet connected across four Zapier automation zaps. "
            "At least once a month, an automated webhook breaks or data syncs incorrectly. I've been evaluating modern AI builders "
            "like Base44 and Softr to build a dedicated internal dashboard. Has anyone transitioned daily business workflows "
            "off spreadsheets onto a prompt-built app on Base44 or Retool?")
    assert tier("Has anyone replaced a spreadsheet and three Zapier zaps with a custom internal tool?", body) == "C"


def test_find_problem_leads_drops_ghosts_removed_and_stale_zero_engagement_posts(tmp_path):
    path = tmp_path / "ghosts.db"
    init_db(path)
    now = int(time.time())
    old_ts = now - 5 * 86400
    body_b = ("We run a small logistics company with 12 staff and process 400 shipments a week. Customs invoices and warehouse "
              "manifests are copied manually from supplier spreadsheets into our ERP portal every day and workflows break weekly. "
              "Looking for someone to automate this sync.")
    rows = [
        ("live_fresh", "ecommerce", "owner1", "International shipping paperwork", GENUINE, now, 0, 0, 0),
        ("ghost1", "ecommerce", "owner2", "Ghost shipping paperwork", GENUINE, now, 5, 3, 1),
        ("stale_dead", "ecommerce", "owner3", "Dead freight workflow", body_b, old_ts, 0, 0, 0),
        ("live_old", "logistics", "owner4", "Live freight workflow", body_b, old_ts, 3, 2, 0),
    ]
    with sqlite3.connect(path) as conn:
        conn.executemany(
            "INSERT INTO raw_posts (reddit_post_id, subreddit, author, title, body, created_utc, permalink, score, num_comments, is_ghost) "
            "VALUES (?,?,?,?,?,?,'/r/x/comments/1/x/',?,?,?)",
            rows,
        )
    with get_db_connection(path) as conn:
        leads = find_problem_leads(conn, now - 10 * 86400)
    assert {l["id"] for l in leads} == {"live_fresh", "live_old"}


def test_arctic_shift_skips_removed_by_category(monkeypatch):
    from src.adapters.arctic_shift import ArcticShiftAdapter
    adapter = ArcticShiftAdapter(request_delay=0)
    pages = iter([
        {
            "data": [
                {"id": "rem1", "subreddit": "zapier", "author": "u1", "title": "Zapier webhook question",
                 "selftext": "B" * 60, "created_utc": 1795600000, "removed_by_category": "reddit"},
                {"id": "ok1", "subreddit": "zapier", "author": "u2", "title": "Valid operator issue",
                 "selftext": "C" * 60, "created_utc": 1795599000, "removed_by_category": None},
            ]
        },
        {"data": []},
    ])
    monkeypatch.setattr(adapter, "_make_request", lambda *a, **kw: next(pages))
    fetched = list(adapter.fetch_posts("zapier", min_body_length=40))
    assert [p["reddit_post_id"] for p in fetched] == ["ok1"]
