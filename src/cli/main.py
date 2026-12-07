"""CLI interface for Reddit Opportunity & Career Intelligence V1."""
import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from tabulate import tabulate

from src.storage.db import init_db
from src.storage.ledger import CHANNELS
from src.storage.repository import Repository
from src.pipeline.ingest import IngestionPipeline
from src.intelligence.opportunity_engine import OpportunityEngine
from src.intelligence.job_engine import JobEngine
from src.intelligence.interview_engine import InterviewEngine
from src.intelligence.prospecting_engine import ProspectingEngine
from src.intelligence.direct_requests import get_direct_requests
from src.intelligence.speed_to_lead import SpeedToLeadDaemon

def configure_windows_utf8():
    if sys.platform == "win32":
        try:
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(encoding="utf-8")
            if hasattr(sys.stderr, "reconfigure"):
                sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"

def cmd_ingest(args):
    init_db()
    pipeline = IngestionPipeline()
    days = args.days

    if args.all_v1:
        with open(CONFIG_DIR / "subreddits.json", "r", encoding="utf-8") as f:
            subs_cfg = json.load(f)
        all_subs = (
            [s["name"] for s in subs_cfg["direct_opportunities"]] +
            [s["name"] for s in subs_cfg["buyer_pain"]] +
            [s["name"] for s in subs_cfg["career_intelligence"]]
        )
        print(f"Ingesting {len(all_subs)} subreddits for past {days} days...")
        for sub in all_subs:
            res = pipeline.ingest_subreddit(sub, days=days, fetch_comments=args.comments)
            print(f"  r/{sub:20} -> {res.get('posts_fetched', 0)} fetched, {res.get('posts_new', 0)} new ({res.get('status')})")
    elif args.subreddit:
        print(f"Ingesting r/{args.subreddit} for past {days} days...")
        res = pipeline.ingest_subreddit(args.subreddit, days=days, fetch_comments=args.comments)
        print(f"Result: {res}")
    else:
        print("Please specify --subreddit <name> or --all-v1")

def cmd_ingest_comments(args):
    """Fetch comment threads only for posts that state pay (resumable)."""
    init_db()
    pipeline = IngestionPipeline()
    res = pipeline.ingest_pay_thread_comments(
        args.subreddit, days=args.days, min_comments=args.min_comments,
        max_threads=args.max_threads, max_pages=args.max_pages)
    print(f"Result: {res}")


def cmd_classify(args):
    init_db()
    engine = OpportunityEngine()
    print(f"Running classification on up to {args.limit} posts...")
    res = engine.process_and_classify_all(limit=args.limit)
    print("\n=== Classification Summary ===")
    for k, v in res.items():
        print(f"  {k:30}: {v}")

    # Also run job and interview intelligence extraction
    repo = Repository()
    raw = repo.get_raw_posts_for_subreddits(limit=args.limit)
    job_engine = JobEngine(repo)
    interview_engine = InterviewEngine(repo)
    jobs_saved = job_engine.extract_and_store_jobs(raw)
    interviews_saved = interview_engine.extract_and_store_interviews(raw)
    print(f"  jobs_extracted               : {jobs_saved}")
    print(f"  interviews_extracted         : {interviews_saved}")

def rank_opportunities(opps):
    """Sort opportunities by Personal Action Priority ranking."""
    def priority_score(o):
        p_map = {"P1": 4, "P2": 3, "P3": 2, "P4": 1}
        cv_map = {"CV_MATCH_STRONG": 4, "CV_MATCH_PARTIAL": 3, "CV_MATCH_GAP": 1, "SKILL_GAP": 1, "CV_MATCH_OUTSIDE": 0, "OUT_OF_SCOPE": 0}
        del_map = {"CAN_DELIVER": 4, "CAN_DELIVER_WITH_ADJACENT_LEARNING": 3, "SIGNIFICANT_GAP": 1, "OUTSIDE_SCOPE": 0}
        comm_map = {"P1": 3, "P2": 2, "P3": 1}
        wk_map = {
            "WEEKEND_NOW": 6, "WEEKEND_POSSIBLE": 5, "REVIEW": 4, "HIGH": 4,
            "PART_TIME": 3, "MEDIUM": 3, "UNKNOWN": 2,
            "LOW": 1, "LONG_TERM": 0, "NOT_FEASIBLE": 0
        }
        verif_map = {"VERIFIED": 4, "PARTIALLY_VERIFIED": 3, "UNKNOWN": 2, "SUSPICIOUS": 0}
        comp_map = {"LOW_APPARENT": 4, "LOWER_APPARENT": 4, "MEDIUM_APPARENT": 3, "UNKNOWN": 2, "HIGH_APPARENT": 1}

        pt = p_map.get(o.get("priority_tier"), 0)
        cv = cv_map.get(o.get("cv_match"), 0)
        dl = del_map.get(o.get("delivery_fit"), 0)
        cm = comm_map.get(o.get("commercial_signal"), 0)
        wk = wk_map.get(o.get("weekend_fit"), 0)
        vf = verif_map.get(o.get("verification_status"), 0)
        ts = o.get("created_utc", 0)
        cp = comp_map.get(o.get("competition_level", o.get("competition_signal")), 0)

        # 1. Priority Tier, 2. CV fit, 3. Delivery fit, 4. Commercial, 5. Weekend fit, 6. Verification, 7. Recency, 8. Apparent competition
        return (pt, cv, dl, cm, wk, vf, ts, cp)

    return sorted(opps, key=priority_score, reverse=True)

def cmd_opportunities(args):
    repo = Repository()
    intents = [args.intent] if args.intent else None
    if args.action and args.action.upper() != "ALL":
        actions = [args.action.upper()]
    elif not args.action:
        # Default to actionable opportunities, excluding IGNORE
        actions = ["DM_NOW", "RESEARCH_FIRST", "OBSERVE"]
    else:
        actions = None

    cv_matches = [args.cv_match] if getattr(args, "cv_match", None) else None
    category_buckets = [args.bucket] if getattr(args, "bucket", None) else None
    opp_types = [args.type] if getattr(args, "type", None) else None
    weekend_fits = [args.weekend] if getattr(args, "weekend", None) else None
    budget_tiers = [args.budget_tier] if getattr(args, "budget_tier", None) else None

    max_age_days = args.days if getattr(args, "days", 0) and args.days > 0 else None
    exclude_ignore = (args.type != "IGNORE") and (not args.action or args.action.upper() != "IGNORE")

    opps = repo.get_opportunities(
        intents=intents,
        actions=actions,
        cv_matches=cv_matches,
        category_buckets=category_buckets,
        opportunity_types=opp_types,
        weekend_fits=weekend_fits,
        budget_tiers=budget_tiers,
        min_confidence=args.min_conf,
        exclude_ignore_types=exclude_ignore,
        max_age_days=max_age_days,
        limit=max(args.limit * 10, 500)
    )

    if not opps:
        print("No opportunities found matching the specified filters.")
        return

    # Sort using Personal Action Priority
    ranked_opps = rank_opportunities(opps)[:args.limit]

    table_data = []
    for o in ranked_opps:
        comp_lvl = (o.get("competition_level") or o.get("competition_signal") or "UNK").replace("_APPARENT", "")[:4]
        comp_conf = (o.get("competition_confidence") or "L")[:1]
        b_tier = (o.get("budget_tier") or "UNKNOWN").replace("TIER_", "")[:6]
        table_data.append([
            o["id"],
            o.get("priority_tier") or "P4",
            b_tier,
            f"r/{o.get('subreddit', '')}",
            (o.get("title") or "")[:35],
            o.get("opportunity_type") or "N/A",
            (o.get("cv_match") or "N/A").replace("CV_MATCH_", ""),
            (o.get("delivery_fit") or "N/A")[:11],
            o.get("weekend_fit") or "N/A",
            (o.get("verification_status") or "N/A")[:7],
            f"{comp_lvl}({comp_conf})",
            o.get("action") or "IGNORE"
        ])

    headers = ["ID", "Tier", "Budget", "Subreddit", "Title", "Type", "CV", "Delivery", "Weekend", "Verif", "Comp", "Action"]
    print(tabulate(table_data, headers=headers, tablefmt="github"))
    print(f"\nShowing top {len(ranked_opps)} opportunities (ranked by Priority Tier & Fit).")

def cmd_weekend(args):
    """View top weekend-feasible freelance opportunities."""
    repo = Repository()
    max_age = args.days if getattr(args, "days", 0) and args.days > 0 else None
    weekend_opps = repo.get_weekend_opportunities(limit=args.limit, max_age_days=max_age)

    if not weekend_opps:
        print("No weekend-feasible opportunities currently identified.")
        return

    print(f"\n==================================================")
    print(f"TOP WEEKEND FREELANCE GIGS (FOR IMMEDIATE VALIDATION)")
    print(f"==================================================")

    for idx, o in enumerate(weekend_opps, start=1):
        budget_str = o.get("commercial_evidence", "Budget not specified")
        cv_str = o.get("cv_match", "UNKNOWN").replace("CV_MATCH_", "")
        comp_str = f"{o.get('competition_level', o.get('competition_signal', 'UNKNOWN'))} (Confidence: {o.get('competition_confidence', 'LOW')})"
        url = f"https://reddit.com{o.get('permalink', '')}"

        tier_tag = f"[{o.get('priority_tier', 'P4')}]"
        if o.get("weekend_fit") in ["WEEKEND_NOW", "HIGH"]:
            priority_tag = f"🟢 {tier_tag} [WEEKEND NOW]"
        elif o.get("weekend_fit") in ["WEEKEND_POSSIBLE", "MEDIUM"]:
            priority_tag = f"🟡 {tier_tag} [WEEKEND POSSIBLE]"
        elif o.get("weekend_fit") == "REVIEW":
            priority_tag = f"🔍 {tier_tag} [REVIEW SCOPE]"
        elif o.get("weekend_fit") == "PART_TIME":
            priority_tag = f"⚪ {tier_tag} [PART-TIME]"
        else:
            priority_tag = f"{tier_tag} [WEEKEND CANDIDATE]"

        print(f"\n#{idx} {priority_tag} {o['title']}")
        print(f"Subreddit    : r/{o['subreddit']} | ID: {o['id']}")
        print(f"URL          : {url}")
        print(f"Priority     : {o.get('priority_tier', 'P4')}")
        if o.get("differentiation_angle"):
            print(f"Diff Angle   : {o.get('differentiation_angle')}")
        print(f"Type         : {o.get('opportunity_type', 'N/A')}")
        print(f"Compensation : {budget_str}")
        print(f"CV Fit       : {cv_str}")
        print(f"Delivery Fit : {o.get('delivery_fit', 'N/A')}")
        print(f"Weekend Fit  : {o.get('weekend_fit', 'N/A')}")
        print(f"Verification : {o.get('verification_status', 'N/A')}")
        print(f"Competition  : {comp_str}")
        appl = o.get("applicant_count")
        if appl is not None:
            print(f"Applicants   : {appl} stated")
        if o.get("engagement_velocity"):
            print(f"Velocity     : {float(o.get('engagement_velocity') or 0.0):.1f} comments/hr")
        ev_list = o.get("competition_evidence") or o.get("competition_reasons") or []
        if ev_list:
            print(f"Comp Evidence: {', '.join(ev_list)}")
        print(f"Action       : {o.get('action')}")
        print(f"Why Matched  : \"{o.get('why_matched', '')}\"")
        print("-" * 50)

    print(f"\nTotal Weekend Candidates Surfaced: {len(weekend_opps)}")

def cmd_outcomes(args):
    """View actual empirical outcome funnel."""
    repo = Repository()
    funnel = repo.get_funnel_stats()

    print("\n==================================================")
    print("OUTCOME INTELLIGENCE: REAL-WORLD CONVERSION FUNNEL")
    print("==================================================")
    print(f"  Sent (Contacted)  : {funnel['sent']}")
    print(f"  Replies           : {funnel['replies']}")
    print(f"  Calls Scheduled   : {funnel['calls']}")
    print(f"  Offers Received   : {funnel['offers']}")
    print(f"  Paid Projects     : {funnel['paid']}")
    print(f"  Completed Gigs    : {funnel['completed']}")
    print(f"  No Response       : {funnel['no_response']}")
    print("--------------------------------------------------")

    if not funnel["has_sufficient_data"]:
        print("Funnel Conversion Rate: Insufficient empirical data.")
        print("(Note: Minimum 5 outreach trials required before calculating conversion percentages to prevent misleading statistics.)")
    else:
        sent_denom = max(1, funnel["sent"])
        reply_pct = (funnel["replies"] / sent_denom) * 100
        paid_pct = (funnel["paid"] / sent_denom) * 100
        print(f"Empirical Reply Rate : {reply_pct:.1f}% ({funnel['replies']}/{sent_denom})")
        print(f"Empirical Paid Rate  : {paid_pct:.1f}% ({funnel['paid']}/{sent_denom})")

    print("\nDetailed Status Breakdown:")
    for status, count in funnel["counts"].items():
        print(f"  {status:20}: {count}")

    print("==================================================\n")

def cmd_detail(args):
    repo = Repository()
    with repo._conn() as conn:
        row = conn.execute("""
            SELECT o.*, p.title, p.subreddit, p.author, p.permalink, p.created_utc, p.body
            FROM opportunities o
            JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
            WHERE o.id = ?
        """, (args.opp_id,)).fetchone()
        if not row:
            print(f"Opportunity {args.opp_id} not found.")
            return
        target = dict(row)
        target["observed_facts"] = json.loads(target["observed_facts"]) if target.get("observed_facts") else []
        target["inferences"] = json.loads(target["inferences"]) if target.get("inferences") else []
        target["verification_signals"] = json.loads(target["verification_signals"]) if target.get("verification_signals") else []
        target["competition_reasons"] = json.loads(target["competition_reasons"]) if isinstance(target.get("competition_reasons"), str) else (target.get("competition_reasons") or [])
        target["competition_evidence"] = json.loads(target["competition_evidence"]) if isinstance(target.get("competition_evidence"), str) else (target.get("competition_evidence") or [])
        target["risk_flags"] = json.loads(target["risk_flags"]) if target.get("risk_flags") else []
        sources = conn.execute("SELECT subreddit FROM opportunity_sources WHERE opportunity_id = ?", (args.opp_id,)).fetchall()
        target["source_subreddits"] = list(set([s["subreddit"] for s in sources]))

    print(f"\n==================================================")
    print(f"OPPORTUNITY: {target['id']}")
    print(f"Title: {target['title']}")
    print(f"Subreddit: r/{target['subreddit']} | Permalink: https://reddit.com{target['permalink']}")
    print(f"Author: u/{target['author']} | Sources: {', '.join(target.get('source_subreddits', []))}")
    print(f"Priority Tier: {target.get('priority_tier', 'P4')}")
    if target.get("differentiation_angle"):
        print(f"Differentiation Angle: {target.get('differentiation_angle')}")
    print(f"Opportunity Type: {target.get('opportunity_type', 'N/A')}")
    print(f"Intent: {target['intent']} (Conf: {target['intent_confidence']})")
    print(f"CV Match: {target.get('cv_match', 'N/A')} | Delivery Fit: {target.get('delivery_fit', 'N/A')}")
    print(f"Weekend Fit: {target.get('weekend_fit', 'N/A')}")
    print(f"Verification: {target.get('verification_status', 'N/A')}")
    if target.get("verification_signals"):
        print(f"Verification Signals: {', '.join(target.get('verification_signals', []))}")
    if target.get("risk_flags"):
        print(f"Risk Flags: {', '.join(target.get('risk_flags', []))}")
    print(f"Competition Level: {target.get('competition_level', target.get('competition_signal', 'UNKNOWN'))} (Confidence: {target.get('competition_confidence', 'LOW')})")
    appl = target.get('applicant_count')
    print(f"Applicant Count: {appl if appl is not None else 'Not explicitly stated'}")
    print(f"Engagement Velocity: {float(target.get('engagement_velocity') or 0.0):.1f} comments/hr")
    ev_list = target.get("competition_evidence") or target.get("competition_reasons") or []
    if ev_list:
        print(f"Competition Evidence:")
        for ev in ev_list:
            print(f"  • {ev}")
    print(f"Technical Fit: {target['technical_fit']} ({target.get('technical_match', '')})")
    print(f"Commercial Signal: {target['commercial_signal']} ({target.get('commercial_evidence', '')})")
    print(f"Currentness: {target['currentness']} | Overall Confidence: {target['overall_confidence']}")
    print(f"ACTION: {target['action']}")
    print(f"Why Matched: {target.get('why_matched', '')}")
    print(f"Recommended Next Step: {target['recommended_next_step']}")
    print(f"\nOBSERVED FACTS:")
    for fact in target.get("observed_facts", []):
        print(f"  • {fact}")
    print(f"\nINFERENCES:")
    for inf in target.get("inferences", []):
        print(f"  • {inf}")
    print(f"==================================================\n")

def cmd_outcome(args):
    repo = Repository()
    repo.record_outcome(
        opportunity_id=args.opp_id,
        status=args.status,
        notes=args.notes,
        amount=args.amount,
        currency=args.currency
    )
    print(f"Recorded outcome '{args.status}' for opportunity {args.opp_id}.")

def cmd_stats(args):
    repo = Repository()
    with repo._conn() as conn:
        total_posts = conn.execute("SELECT COUNT(*) FROM raw_posts").fetchone()[0]
        total_opps = conn.execute("SELECT COUNT(*) FROM opportunities").fetchone()[0]
        action_counts = conn.execute("SELECT action, COUNT(*) FROM opportunities GROUP BY action").fetchall()
        intent_counts = conn.execute("SELECT intent, COUNT(*) FROM opportunities GROUP BY intent").fetchall()
        type_counts = conn.execute("SELECT opportunity_type, COUNT(*) FROM opportunities GROUP BY opportunity_type").fetchall()
        weekend_counts = conn.execute("SELECT weekend_fit, COUNT(*) FROM opportunities GROUP BY weekend_fit").fetchall()
        verif_counts = conn.execute("SELECT verification_status, COUNT(*) FROM opportunities GROUP BY verification_status").fetchall()

    print("\n=== Reddit Intelligence Database Stats ===")
    print(f"Total Raw Ingested Posts: {total_posts}")
    print(f"Total Canonical Opportunities: {total_opps}")
    print("\nOpportunity Type Breakdown:")
    for t, c in type_counts:
        print(f"  {str(t):25}: {c}")
    print("\nWeekend Fit Breakdown:")
    for w, c in weekend_counts:
        print(f"  {str(w):25}: {c}")
    print("\nVerification Breakdown:")
    for v, c in verif_counts:
        print(f"  {str(v):25}: {c}")
    print("\nAction Breakdown:")
    for a, c in action_counts:
        print(f"  {str(a):25}: {c}")
    print("\nIntent Breakdown:")
    for i, c in intent_counts:
        print(f"  Intent {str(i):20}: {c}")

def cmd_prospects(args):
    """View source-linked posts that merit manual buyer review."""
    init_db()
    engine = ProspectingEngine()
    max_age = args.days if getattr(args, "days", 0) and args.days > 0 else None
    if getattr(args, "scan", False):
        print(f"Scanning up to {args.limit} posts for consultative prospects...")
        saved = engine.scan_and_store_prospects(limit=max(args.limit, 10000), max_age_days=max_age or 60)
        print(f"Saved/Updated {saved} consultative prospects.")

    prospects = engine.get_top_prospects(
        limit=args.limit,
        playbook=args.playbook,
        max_burden=args.max_burden,
        max_age_days=max_age
    )
    if not prospects:
        print("No prospects found in database. Run 'python -m src.cli.main prospects --scan' to scan raw posts.")
        return

    table_data = []
    for p in prospects:
        short_title = p["title"][:68] + "..." if len(p["title"]) > 68 else p["title"]
        table_data.append([
            p["reddit_post_id"],
            p["signal_type"].replace("_", " "),
            f"r/{p['subreddit']}",
            datetime.fromtimestamp(p["created_utc"], timezone.utc).date().isoformat(),
            p["matched_playbook"].replace("PLAYBOOK_", "PB_")[:11],
            short_title
        ])

    headers = ["Post ID", "Signal", "Subreddit", "Posted (UTC)", "Possible Playbook", "Title"]
    print("\n=== Posts to Review (Direct Requests First, Then First-Person Problems) ===")
    print(tabulate(table_data, headers=headers, tablefmt="github"))
    print("\nBuyer identity, current need, scope, and price still require verification.")
    print("Run 'python -m src.cli.main prospect <post_id>' for the source and scenario assumptions.")


def cmd_requests(args):
    """List recent technical hiring posts without forcing a business playbook."""
    init_db()
    with Repository()._conn() as conn:
        rows = get_direct_requests(conn, days=max(1, min(args.days, 90)), limit=max(1, min(args.limit, 100)))
    if not rows:
        print("No recent direct requests found. Refresh the relevant subreddits and try again.")
        return
    table = [[
        p['reddit_post_id'], p['request_type'].replace('_', ' '),
        datetime.fromtimestamp(p['created_utc'], timezone.utc).date().isoformat(),
        f"r/{p['subreddit']}",
        'CHECK' if p['location_flag'] else '',
        p['title'][:72],
    ] for p in rows]
    print(tabulate(table, headers=['Post ID', 'Type', 'Posted (UTC)', 'Subreddit', 'Location', 'Title'], tablefmt='github'))
    print("\nThese are unverified posts. Check the original thread, location eligibility, and terms before applying.")

def cmd_prospect_detail(args):
    """View full consultative decision dossier for a specific prospect."""
    init_db()
    repo = Repository()
    with repo._conn() as conn:
        row = conn.execute("""
            SELECT p.*, r.permalink, r.body
            FROM prospects p
            JOIN raw_posts r ON p.reddit_post_id = r.reddit_post_id
            WHERE p.reddit_post_id = ? OR p.id = ?
        """, (args.post_id, args.post_id)).fetchone()
        if not row:
            print(f"Prospect '{args.post_id}' not found. Run 'prospects --scan' to discover prospects.")
            return
        p = dict(row)

    print("\n" + "="*80)
    print(f"CONSULTATIVE PROSPECT DOSSIER: {p['id']} (Reddit: {p['reddit_post_id']})")
    print("="*80)
    print(f"Title      : {p['title']}")
    print(f"Subreddit  : r/{p['subreddit']} by u/{p['author']}")
    print(f"URL        : https://reddit.com{p['permalink']}")
    from src.intelligence.prospecting_engine import assess_buyer_signal
    signal = assess_buyer_signal(p["title"], p["body"] or "")
    print(f"Signal     : {signal['signal_type'] if signal else 'UNVERIFIED'}")
    if signal:
        print(f"Evidence   : {signal['evidence_excerpt']}")
    print(f"Playbook   : {p['matched_playbook']} (keyword match; manual review required)")
    print("\n--- POSSIBLE PROBLEM ---")
    print(f"Pain       : {p['pain_summary']}")
    print(f"Impact hypothesis: {p['business_impact']}")
    print("\n--- UNVALIDATED OFFER SCENARIO ---")
    print(f"Acquisition Effort (Lead Gen) : {p.get('acquisition_hours', 4)} hours (prospecting, reading posts, diagnostic draft)")
    print(f"Sales & Scoping Effort        : {p.get('sales_hours', 3)} hours (discovery call, scope agreement, NDA)")
    print(f"Technical Implementation      : {p.get('implementation_hours', p.get('initial_build_hours'))} hours (code, integration, deployment)")
    print(f"Total Initial Time Invested   : {p.get('total_initial_hours', 22)} hours")
    print(f"Setup Fee (Upfront)           : ${p['setup_price_min']:.0f} - ${p['setup_price_max']:.0f}")
    print(f"Ongoing Monthly Maintenance   : {p['ongoing_monthly_hours']} hours/month ({p['maintenance_burden']} burden)")
    print(f"Monthly Recurring Retainer    : ${p['recurring_monthly_price']:.0f}/month")
    print("\n--- SCENARIO MATH (ASSUMES A SALE AND 12 PAID MONTHS) ---")
    print(f"1. Steady-State Hourly Rate   : ${p.get('steady_state_hourly_rate', p['effective_hourly_rate']):.0f}/hour (Monthly Retainer / Ongoing Maintenance)")
    print(f"2. Year-1 Effective Hourly Rate: ${p.get('year_1_effective_rate', p['effective_hourly_rate']):.0f}/hour (Total Year-1 Revenue / Total Year-1 Hours)")
    payback_txt = f"{p.get('payback_period_months', 0.0):.1f} months" if p.get('payback_period_months', 0.0) > 0 else "0.0 months (Instant break-even on setup fee)"
    print(f"3. Payback Period             : {payback_txt} (Break-even on initial hours @ $40/hr baseline)")
    print("\n--- DIAGNOSTIC DRAFT TO VERIFY ---")
    print(p['recommended_diagnostic'])
    print("\nNext Action: Verify the buyer's current problem, scope, and budget before offering a solution.")
    print("="*80 + "\n")

def cmd_pitch(args):
    """Generate ready-to-send technical outreach pitch or Reddit DM."""
    from src.intelligence.prospecting_engine import ProspectingEngine
    engine = ProspectingEngine()
    repo = Repository()
    item = None

    with repo._conn() as conn:
        # Check external_jobs first if ID starts with ext_
        if args.id.startswith("ext_"):
            ext_row = conn.execute("SELECT * FROM external_jobs WHERE id = ?", (args.id,)).fetchone()
            if ext_row:
                item = dict(ext_row)
                item["is_external"] = True

        if not item:
            row = conn.execute("""
                SELECT o.*, p.title, p.body, p.author, p.subreddit, p.permalink
                FROM opportunities o
                JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
                WHERE o.id = ? OR p.reddit_post_id = ?
            """, (args.id, args.id)).fetchone()
            if not row:
                row = conn.execute("SELECT * FROM raw_posts WHERE reddit_post_id = ?", (args.id,)).fetchone()
                if not row:
                    # Final fallback: check external_jobs by id
                    ext_fallback = conn.execute("SELECT * FROM external_jobs WHERE id = ?", (args.id,)).fetchone()
                    if ext_fallback:
                        item = dict(ext_fallback)
                        item["is_external"] = True
                    else:
                        print(f"Error: Opportunity, post, or external job '{args.id}' not found.")
                        return
                else:
                    item = dict(row)
            else:
                item = dict(row)

    pitch = engine.generate_pitch(item)
    print("\n" + "="*80)
    print(f"🚀 OUTREACH PITCH GENERATOR: {item.get('title', '')}")
    print("="*80)
    if item.get("site") or item.get("is_external"):
        print(f"Target Company   : {item.get('company', 'Direct Employer')}")
        print(f"Platform / Site  : {(item.get('site') or 'job board').capitalize()}")
        print(f"Location         : {item.get('location', 'Remote')}")
        print(f"Compensation     : {pitch.get('suggested_pricing', 'N/A')} ({item.get('rate_tier', 'UNKNOWN')})")
        print(f"Job URL          : {item.get('job_url', 'N/A')}")
    else:
        print(f"Target Subreddit : r/{item.get('subreddit', 'N/A')}")
        print(f"Target Author    : u/{item.get('author', 'N/A')}")
    print(f"Archetype        : {pitch.get('archetype', 'N/A')}")
    print(f"Suggested Offer  : {pitch.get('suggested_pricing', 'N/A')}")
    print("-" * 80)
    print(f"SUBJECT: {pitch.get('subject', '')}\n")
    print("--- MESSAGE BODY ---")
    print(pitch.get('pitch_text', ''))
    print("="*80 + "\n")

def cmd_jobs_hunt(args):
    """Search and hunt funded developer and contract jobs across Indeed, LinkedIn, etc."""
    init_db()
    from src.adapters.jobspy_adapter import JobSpyAdapter
    repo = Repository()

    sites = [s.strip().lower() for s in (args.sites or "indeed,linkedin").split(",") if s.strip()]

    # If --scrape is passed, or if DB has no jobs matching the query, scrape live
    if args.scrape:
        print(f"Scraping live jobs via JobSpy for query: '{args.query}' (location: {args.location}, sites: {sites})...")
        adapter = JobSpyAdapter()
        scraped = adapter.fetch_jobs(
            search_term=args.query,
            location=args.location,
            sites=sites,
            results_wanted=args.limit
        )
        saved = repo.save_external_jobs(scraped)
        print(f"Scraped {len(scraped)} jobs, persisted {saved} records into database.\n")
    else:
        # Check if we have any existing matching records
        existing = repo.get_external_jobs(query=args.query, limit=1)
        if not existing:
            print(f"No existing local jobs matching '{args.query}'. Running initial live scrape via JobSpy...")
            adapter = JobSpyAdapter()
            scraped = adapter.fetch_jobs(
                search_term=args.query,
                location=args.location,
                sites=sites,
                results_wanted=args.limit
            )
            saved = repo.save_external_jobs(scraped)
            print(f"Scraped {len(scraped)} jobs, persisted {saved} records.\n")

    # Query from database with filters
    jobs = repo.get_external_jobs(
        query=args.query,
        site=args.site,
        rate_tier=args.rate_tier,
        min_hourly=args.min_rate,
        limit=args.limit
    )

    if not jobs:
        print(f"No external jobs found matching criteria (query='{args.query}', rate_tier={args.rate_tier}, min_rate={args.min_rate}).")
        print("Tip: Use --scrape to perform a fresh live search across job boards.")
        return

    print("\n" + "="*85)
    print(f"💼 FUNDED EXTERNAL JOBS RADAR (Indeed & LinkedIn via JobSpy)")
    print("="*85)

    table_data = []
    for j in jobs:
        rate_str = "Unspecified"
        if j.get("min_amount") or j.get("max_amount"):
            inter = j.get("interval", "hr")
            curr = j.get("currency", "$")
            if curr == "USD":
                curr = "$"
            min_a = j.get("min_amount")
            max_a = j.get("max_amount")
            if min_a and max_a:
                rate_str = f"{curr}{min_a:,.0f}-{curr}{max_a:,.0f}/{inter[:2]}"
            elif max_a:
                rate_str = f"up to {curr}{max_a:,.0f}/{inter[:2]}"
            elif min_a:
                rate_str = f"{curr}{min_a:,.0f}+/{inter[:2]}"

        tier_display = j.get("rate_tier", "UNKNOWN").replace("TIER_", "")
        remote_icon = "🌐 Remote" if j.get("is_remote") else (j.get("location") or "On-site")[:15]

        table_data.append([
            j["id"],
            j["site"].capitalize()[:8],
            (j["title"] or "")[:35],
            (j["company"] or "Direct")[:20],
            rate_str[:18],
            tier_display[:10],
            remote_icon[:15],
            j.get("job_url", "")[:45] + "..." if len(j.get("job_url", "")) > 45 else j.get("job_url", "")
        ])

    headers = ["ID", "Site", "Title", "Company", "Rate", "Tier", "Location", "URL"]
    print(tabulate(table_data, headers=headers, tablefmt="github"))
    print(f"\nShowing {len(jobs)} jobs. Use `python -m src.cli.main pitch <ID>` to generate a 1-click tailored application proposal.\n")

def cmd_equity(args):
    """Equities & Growth Stocks intelligence from r/indiagrowthstocks."""
    init_db()
    from src.storage.repository import Repository
    from src.intelligence.equity_engine import EquityIntelligenceEngine
    from src.pipeline.ingest import IngestionPipeline

    repo = Repository()

    if args.scrape:
        print(f"\nScraping r/indiagrowthstocks for the past {args.days} days (posts + full comment trees)...")
        pipeline = IngestionPipeline(repo=repo)
        post_res = pipeline.ingest_subreddit(
            subreddit="indiagrowthstocks",
            days=args.days,
            min_body_length=0,
            fetch_comments=True
        )
        print(f"Posts Ingested    : {post_res.get('posts_fetched', 0)} fetched, {post_res.get('posts_new', 0)} new")
        comm_res = post_res.get("comments") or {}
        print(f"Comments Ingested : {comm_res.get('comments_fetched', 0)} fetched, {comm_res.get('comments_new', 0)} new\n")

    engine = EquityIntelligenceEngine(repo=repo)
    dossier = engine.generate_equity_dossier(subreddit="indiagrowthstocks")

    print("\n" + "="*85)
    print("📈 INDIA GROWTH STOCKS INTELLIGENCE DOSSIER (r/indiagrowthstocks)")
    print("="*85)
    print(f"Total Posts Analyzed    : {dossier['total_posts_analyzed']}")
    print(f"Total Comments Analyzed : {dossier['total_comments_analyzed']}")
    print("-" * 85)

    # 1. Company Deep Dives
    print("\n🏆 IDENTIFIED GROWTH COMPANIES & DEEP-DIVE THESES:")
    for comp_name, comp_data in dossier["companies"].items():
        if args.company and args.company.lower() not in comp_name.lower():
            continue
        print(f"\n• {comp_name} [{comp_data['ticker']}] - {comp_data['sector']}")
        print(f"  Engagement   : {comp_data['threads_count']} threads | {comp_data['total_score']} upvotes | {comp_data['comment_count']} comments")
        if comp_data["identified_themes"]:
            print(f"  Core Themes  : {', '.join(comp_data['identified_themes'])}")
        if comp_data["financial_metrics"]:
            metrics_str = ", ".join(f"{k.upper()}: {v}" for k, v in comp_data["financial_metrics"].items())
            print(f"  Key Metrics  : {metrics_str}")
        print(f"  Top Threads  :")
        for t in comp_data["threads"][:3]:
            print(f"    - [{t['score']} pts, {t['num_comments']} comms] {t['title']}")
            if t["top_comments"]:
                top_c = t["top_comments"][0]
                print(f"      Top Take: \"{top_c['body'][:160]}...\" (u/{top_c['author']}, {top_c['score']} pts)")

    # 2. Macro & Capital Allocation Pillars
    print("\n" + "="*85)
    print("🧠 MACRO ALLOCATION & CAPITAL ALLOCATION FRAMEWORKS:")
    print("="*85)
    for pillar_key, threads in dossier["thematic_pillars"].items():
        if pillar_key == "HIGH_CONVICTION_STOCK_THESIS":
            continue
        pillar_title = threads[0]["pillar_title"] if threads else pillar_key
        print(f"\n📂 {pillar_title} ({len(threads)} discussions):")
        for t in threads[:3]:
            print(f"  • [{t['score']} pts, {t['num_comments']} comms] {t['title']}")
            if t["body_snippet"]:
                print(f"    Insight: {t['body_snippet'][:200]}...")
            if t["top_comments"]:
                top_c = t["top_comments"][0]
                print(f"    Community Verdict: \"{top_c['body'][:180]}...\" (u/{top_c['author']}, {top_c['score']} pts)")
    print("\n" + "="*85 + "\n")

def cmd_web(args):
    """Launch local opportunity radar web dashboard."""
    from src.web.server import start_server
    start_server(host=args.host, port=args.port)

def cmd_watch(args):
    """Speed-to-Lead background daemon to alert on hot P1/P2 deals."""
    init_db()
    daemon = SpeedToLeadDaemon()
    subs = [s.strip() for s in args.subreddits.split(",")] if args.subreddits else None
    min_score = getattr(args, "min_score", 0)
    if args.once:
        alerts = daemon.poll_once(subreddits=subs, min_tier=args.min_tier, min_score=min_score)
        print(f"\nScan completed: {len(alerts)} new hot alerts generated.")
        for a in alerts:
            print(f"[{a['priority_tier']} | Score {a.get('lead_score', 0)}] ({a['action']}) r/{a['subreddit']} | u/{a['author']}")
            print(f"  Title: {a['title']}")
            print(f"  URL: {a['url']}")
            print(f"  Pitch preview: {a['pitch_text'][:160]}...\n")
    else:
        daemon.run_daemon(interval_seconds=args.interval, subreddits=subs, min_tier=args.min_tier, min_score=min_score)


def cmd_forums_hunt(args):
    """Fetch and list paid gigs, agency subcontracting, and GitHub bounties outside Reddit."""
    init_db()
    from src.adapters.external_forums_adapter import ExternalForumsAdapter
    repo = Repository()
    adapter = ExternalForumsAdapter()
    code_only = not getattr(args, "include_nocode", False)

    source_map = {
        "make": "make_community",
        "n8n": "n8n_community",
        "hn": "hackernews",
        "bounty": "bounty_radar"
    }
    target_site = source_map.get(args.source)

    if args.scrape:
        fetched = []
        if args.source in ["all", "make"]:
            fetched.extend(adapter.fetch_discourse_jobs(
                base_url="https://community.make.com",
                site_name="make_community",
                category_path="/c/hire-a-pro/hire-help/74",
                max_topics=args.limit,
                code_only=code_only
            ))
        if args.source in ["all", "n8n"]:
            fetched.extend(adapter.fetch_discourse_jobs(
                base_url="https://community.n8n.io",
                site_name="n8n_community",
                category_path="/c/jobs/13",
                max_topics=args.limit,
                code_only=code_only
            ))
        if args.source in ["all", "hn"]:
            fetched.extend(adapter.fetch_hn_freelancers(max_hits=args.limit))
        if args.source in ["all", "bounty"]:
            fetched.extend(adapter.fetch_bounty_radar(min_usd=args.min_usd, limit=args.limit))

        saved = repo.save_external_jobs(fetched)
        print(f"Scraped {len(fetched)} external opportunities, persisted {saved} records into database.\n")

    jobs = repo.get_external_jobs(site=target_site, limit=args.limit * 3)
    if args.source == "all":
        jobs = [j for j in jobs if j.get("site") in {"make_community", "n8n_community", "hackernews", "bounty_radar"}]
    if code_only:
        jobs = [j for j in jobs if j.get("rate_tier") != "TIER_NOCODE_ONLY"]

    jobs = jobs[:args.limit]
    if not jobs:
        print("No matching external forum/bounty opportunities found. Run with --scrape to fetch live.")
        return

    table_data = []
    for j in jobs:
        comp_str = "Unspecified"
        if j.get("min_amount") or j.get("max_amount"):
            amt = j.get("max_amount") or j.get("min_amount")
            inter = j.get("interval", "fixed")[:3]
            comp_str = f"${amt:,.0f}/{inter}"
        skills = ", ".join(json.loads(j.get("skills_json") or "[]")[:4])
        table_data.append([
            j["id"],
            j["site"][:13],
            (j["title"] or "")[:40],
            comp_str,
            skills[:25],
            j.get("job_url", "")[:48]
        ])

    print("\n" + "="*88)
    print("🌐 EXTERNAL FORUMS, AGENCY SUBCONTRACTING & GITHUB BOUNTIES")
    print("="*88)
    print(tabulate(table_data, headers=["ID", "Source", "Title", "Comp", "Skills", "URL"], tablefmt="github"))
    print(f"\nShowing {len(jobs)} opportunities. Run `python -m src.cli.main pitch <ID>` for a tailored outreach message.\n")

def cmd_career(args):
    """View career intelligence: direct jobs, referrals, interviews, learnings, and market stats."""
    repo = Repository()
    sub = args.career_subcommand

    if sub == "jobs":
        jobs = repo.get_career_opportunities(skill=args.skill, remote=args.remote, limit=args.limit)
        if not jobs:
            print("No career job postings found matching criteria.")
            return
        print("\n==================================================")
        print("CAREER PIPELINE: DIRECT JOB POSTINGS")
        print("==================================================")
        table_data = []
        for j in jobs:
            cv = j.get("cv_match", "").replace("CV_MATCH_", "")
            comp = j.get("competition_signal", "")
            verif = j.get("verification_status", "")
            table_data.append([
                j["id"],
                f"r/{j.get('subreddit')}",
                (j.get("title") or "")[:40],
                j.get("opportunity_type"),
                cv,
                verif,
                comp,
                j.get("action")
            ])
        headers = ["ID", "Subreddit", "Title", "Type", "CV Fit", "Verif", "Comp", "Action"]
        print(tabulate(table_data, headers=headers, tablefmt="github"))
        print(f"\nTotal Direct Job Postings Surfaced: {len(jobs)}")

    elif sub == "referrals":
        referrals = repo.get_career_referrals(company=args.company, skill=args.skill, limit=args.limit)
        if not referrals:
            print("No internal employee referral leads found matching criteria.")
            return
        print("\n==================================================")
        print("CAREER PIPELINE: EMPLOYEE REFERRAL / HIRING LEADS")
        print("==================================================")
        for idx, r in enumerate(referrals, start=1):
            url = f"https://reddit.com{r.get('permalink', '')}"
            cv = r.get("cv_match", "").replace("CV_MATCH_", "")
            print(f"\n#{idx} 🤝 [REFERRAL LEAD] {r['title']}")
            print(f"Subreddit    : r/{r['subreddit']} | ID: {r['id']}")
            print(f"Author       : u/{r.get('author')}")
            print(f"URL          : {url}")
            print(f"CV Fit       : {cv}")
            print(f"Action       : {r.get('action')}")
            print(f"Summary      : {r.get('problem_summary')}")
            print("-" * 50)
        print(f"\nTotal Referral Leads Surfaced: {len(referrals)}")

    elif sub == "interviews":
        interviews = repo.get_interview_intelligence(company=args.company, topic=args.topic, limit=args.limit)
        if not interviews:
            print("No interview intelligence records found matching criteria.")
            return
        print("\n==================================================")
        print("CAREER INTELLIGENCE: REAL INTERVIEW EXPERIENCES")
        print("==================================================")
        for idx, iv in enumerate(interviews, start=1):
            techs = ", ".join(iv.get("technologies", []))
            print(f"\n#{idx} 🧠 [{iv.get('round_type', 'coding').upper()}] {iv.get('topic')}")
            print(f"Company      : {iv.get('company_type', 'Unknown')}")
            print(f"Experience   : {iv.get('experience_level', 'Unknown')}")
            print(f"Technologies : {techs if techs else 'General'}")
            print(f"Details      : {iv.get('question_or_problem', '')[:300]}...")
            print("-" * 50)
        print(f"\nTotal Interview Records Surfaced: {len(interviews)}")

    elif sub == "learnings":
        learnings = repo.get_job_learnings(skill=args.skill, limit=args.limit)
        if not learnings:
            print("No job learnings found matching criteria.")
            return
        print("\n==================================================")
        print("CAREER INTELLIGENCE: JOB LEARNINGS & TOPICS")
        print("==================================================")
        for idx, l in enumerate(learnings, start=1):
            techs = ", ".join(l.get("technologies", []))
            print(f"\n#{idx} 📌 {l.get('topic')}")
            print(f"Subreddit    : r/{l.get('subreddit')}")
            print(f"Stack Topics : {techs}")
            print(f"Core Insight : {l.get('question_or_problem', '')[:250]}...")
            print("-" * 50)
        print(f"\nTotal Job Learnings Surfaced: {len(learnings)}")

    elif sub == "market":
        stats = repo.get_market_salary_stats(skill=args.skill, location=args.location)
        print("\n==================================================")
        print(f"MARKET INTELLIGENCE: SALARY & CTC DISTRIBUTION")
        if args.skill:
            print(f"Filtered by Skill: {args.skill}")
        if args.location:
            print(f"Filtered by Location: {args.location}")
        print("==================================================")
        print(f"Total Relevant Posts Analyzed: {stats['total_posts_analyzed']}")
        print("\nObserved LPA Compensation Brackets:")
        for bracket, count in stats["salary_brackets"].items():
            bar = "█" * (count // 2) if count > 0 else ""
            print(f"  {bracket:12} : {count:3} mentions {bar}")
        if stats["sample_discussions"]:
            print("\nRecent Market Discussions:")
            for d in stats["sample_discussions"]:
                print(f"  - [{d['subreddit']}] {d['title']}")
        print("==================================================\n")
    else:
        print("Unknown career subcommand. Use: jobs, referrals, interviews, learnings, or market.")

def cmd_reextract(args):
    """Recompute structured job/interview fields for rows already in the database."""
    import sqlite3
    from src.storage.db import DEFAULT_DB_PATH, get_db_connection
    from src.intelligence.job_engine import refresh_job_intelligence
    from src.intelligence.interview_engine import refresh_interview_intelligence

    init_db()
    if not args.no_backup and DEFAULT_DB_PATH.exists():
        # timestamped so a repeat run can never overwrite the copy taken before the first change
        backup = DEFAULT_DB_PATH.with_name(f"reddit_intel.pre-reextract-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db")
        # sqlite backup API: consistent even if WAL pages are pending or another process is writing
        src, dst = sqlite3.connect(str(DEFAULT_DB_PATH)), sqlite3.connect(str(backup))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        print(f"Backup written: {backup}")
    with get_db_connection() as conn:
        jobs = refresh_job_intelligence(conn)
        interviews = refresh_interview_intelligence(conn, quarantine_noise=args.hide_noise)
        # first-hand debriefs the loose old gate never stored (the strict gate skips rows already present)
        career_posts = [dict(r) for r in conn.execute(
            "SELECT reddit_post_id, subreddit, author, title, body, created_utc FROM raw_posts "
            "WHERE lower(subreddit) IN ('developersindia', 'indiandevelopers', 'experienceddevs', 'cscareerquestions') "
            "AND length(body) >= 50").fetchall()]
    interviews["debriefs_added"] = InterviewEngine(Repository()).extract_and_store_interviews(career_posts)
    print("\nJob intelligence")
    for k, v in jobs.items():
        print(f"  {k:20}: {v}")
    print("Interview intelligence")
    for k, v in interviews.items():
        print(f"  {k:20}: {v}")
    if interviews["noise"] and not args.hide_noise:
        print(f"\n{interviews['noise']} interview rows are not first-hand experiences (ads or career-advice questions). "
              "Re-run with --hide-noise to hide them from queries (reversible: sets is_ghost=1; nothing is deleted).")


def cmd_leads(args):
    """Score recent hiring / need-help posts and write a lead digest."""
    import time as _time
    from src.storage.db import get_db_connection
    from src.adapters.arctic_shift import ArcticShiftAdapter
    from src.intelligence.lead_digest import compose
    from src.intelligence.lead_enrichment import apply_stored_threads, enrich_leads
    from src.intelligence.lead_scoring import score_leads
    from src.intelligence.problem_leads import find_problem_leads
    from src.storage import lead_tracking

    init_db()
    since = int(_time.time()) - args.days * 86400
    with get_db_connection() as conn:
        hiring = score_leads(conn, since)
        problems = find_problem_leads(conn, since)
        if args.tier:
            wanted = {t.strip().upper() for t in args.tier.split(",")}
            hiring = [l for l in hiring if l["tier"] in wanted]
        if args.enrich > 0:
            # read the comment threads of the strongest leads: is the poster a live human, is it solved, who already pitched
            ordered = ([l for l in hiring if l["tier"] == "A"] + [l for l in problems if l["tier"] == "PROBLEM"]
                       + [l for l in problems if l["tier"] == "WATCH"][:15] + [l for l in hiring if l["tier"] == "B"][:10])
            print(f"Reading comment threads for the top {min(args.enrich, len(ordered))} leads (network)...")
            enrich_leads(conn, Repository(), ArcticShiftAdapter(), ordered, top_n=args.enrich)
        # every other lead still gets thread signals if its comments are already stored (no network)
        apply_stored_threads(conn, hiring + problems)
        first = lead_tracking.is_first_run(conn)  # decided once, so the second list is not mistaken for "not the first run"
        new_hiring = lead_tracking.record_seen(conn, hiring, "hiring", first_run=first)
        new_problems = lead_tracking.record_seen(conn, [l for l in problems if l["id"] not in {h["id"] for h in hiring}], "problem", first_run=first)
        conn.commit()
        result = compose(conn, hiring, problems, args.days, new_hiring, new_problems, show_all=args.all)
    reports = Path(__file__).resolve().parent.parent.parent / "reports"
    out = Path(args.out) if args.out else reports / f"leads_{datetime.now().strftime('%Y-%m-%d')}.md"
    replies = out.with_name(out.stem.replace("leads_", "lead_replies_") + out.suffix)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(result["digest"], encoding="utf-8")
    replies.write_text(result["replies"], encoding="utf-8")
    h, p = result["hiring"], result["problems"]
    print(f"Lead digest written: {out}")
    print(f"Reply drafts written: {replies}")
    print(f"  hiring A {sum(1 for l in h if l['tier'] == 'A')}, B {sum(1 for l in h if l['tier'] == 'B')}; "
          f"problem PROBLEM {sum(1 for l in p if l['tier'] == 'PROBLEM')}, WATCH {sum(1 for l in p if l['tier'] == 'WATCH')}; "
          f"{result['new']} new, {len(result['followups'])} follow-ups due, hidden {result['hidden']}")
    if args.print:
        print(result["digest"])


def cmd_lead(args):
    """Track leads: mark outreach status, list what you have acted on, show the funnel, or draft a reply."""
    from src.intelligence.lead_digest import parse_post_id
    from src.intelligence.reply_drafts import draft_application, draft_problem
    from src.intelligence.lead_scoring import score_post
    from src.storage import lead_tracking
    from src.storage.db import get_db_connection

    init_db()
    sub = args.lead_command
    with get_db_connection() as conn:
        lead_tracking.ensure_tables(conn)
        if sub == "mark":
            post_id = parse_post_id(args.post)
            try:
                lead_tracking.mark(conn, post_id, args.status, args.notes or "", args.amount, args.currency)
            except ValueError as e:
                print(f"Could not record: {e}")
                return
            conn.commit()
            print(f"Recorded {post_id}: {args.status.upper()}" + (f" ({args.amount:g} {args.currency})" if args.amount else ""))
        elif sub == "list":
            sm = lead_tracking.status_map(conn)
            rows = [(pid, v) for pid, v in sm.items() if not args.status or v["status"] == args.status.upper()]
            if not rows:
                print("No leads recorded yet.")
                return
            for pid, v in sorted(rows, key=lambda kv: -(kv[1]["updated_at"] or 0)):
                title = conn.execute("SELECT title FROM raw_posts WHERE reddit_post_id=?", (pid,)).fetchone()
                print(f"{v['status']:10} {pid:8} {(title['title'] if title else '')[:70]}  {v['notes'][:40]}")
        elif sub == "funnel":
            from src.intelligence.lead_digest import funnel_section
            print("\n".join(funnel_section(lead_tracking.funnel(conn))))
            fu = lead_tracking.followups(conn)
            if fu:
                print(f"\n{len(fu)} follow-ups due:")
                for f in fu:
                    print(f"  {f['days']}d {f['status']:9} {f['title'][:60]}  -> {f['action']}")
        elif sub == "draft":
            post_id = parse_post_id(args.post)
            p = conn.execute("SELECT title, body, subreddit FROM raw_posts WHERE reddit_post_id=?", (post_id,)).fetchone()
            if not p:
                print("Post not found in the database.")
                return
            scored = score_post(p["title"], p["body"], subreddit=p["subreddit"])
            if scored["tier"] in ("A", "B"):
                f = scored["facts"]
                pay = f"{f['compensation']:g} {f['currency']}" if f.get("compensation") else None
                d = draft_application(p["title"], p["body"], scored["overlap"], pay)
            else:
                d = draft_problem(p["title"], p["body"])
            print(f"[{d['label']}]\n")
            if d["public_reply"]:
                print("PUBLIC REPLY\n" + d["public_reply"] + "\n")
            print("DM / APPLICATION\n" + d["dm"])


def cmd_refresh(args):
    """Ingest the last few days of the lead subreddits, then rebuild the digest and reply drafts."""
    from src.intelligence.lead_scoring import HIRING_SUBS
    from src.intelligence.partner_leads import PARTNER_SUBS
    from src.intelligence.problem_leads import PROBLEM_SUBS

    init_db()
    if not args.no_ingest:
        subs = list(dict.fromkeys(HIRING_SUBS + PROBLEM_SUBS))
        pipeline = IngestionPipeline()
        print(f"Ingesting the last {args.ingest_days} days from {len(subs)} subreddits (public Arctic Shift API; slow when rate limited)...")
        for s in subs:
            res = pipeline.ingest_subreddit(s, days=args.ingest_days)
            print(f"  r/{s:18} {res.get('posts_fetched', 0):4} fetched, {res.get('posts_new', 0):4} new ({res.get('status')})")
    args.tier, args.out, args.print = None, None, False
    cmd_leads(args)


def cmd_today(args):
    """The daily queue: follow-ups plus the best job, service and AI-eval actions for today, each with a draft."""
    from src.adapters import hn_hiring
    from src.intelligence import daily_queue
    from src.intelligence.lead_scoring import HIRING_SUBS
    from src.intelligence.problem_leads import PROBLEM_SUBS
    from src.storage import ledger
    from src.storage.db import get_db_connection

    init_db()
    with get_db_connection() as conn:
        if args.fetch:
            print("Fetching Hacker News 'Who is hiring' (latest 2 threads)...")
            try:
                print(f"  {hn_hiring.refresh(conn)}")
            except Exception as e:
                print(f"  Hacker News fetch failed ({e}); using stored posts.")
            subs = list(dict.fromkeys(HIRING_SUBS + PROBLEM_SUBS + PARTNER_SUBS))
            print(f"Fetching the last {args.ingest_days} days from {len(subs)} subreddits (slow when rate limited)...")
            pipeline = IngestionPipeline()
            for s in subs:
                res = pipeline.ingest_subreddit(s, days=args.ingest_days)
                print(f"  r/{s:18} {res.get('posts_new', 0):4} new")
        q = daily_queue.build(conn, minutes=args.minutes, check_live=not args.offline)
        if q.get("removed"):
            print(f"Dropped {q['removed']} leads that Reddit has since removed or deleted.")
        ledger.record_queue(conn, q["items"], q["day"])
        sb = ledger.scoreboard_lines(ledger.scoreboard(conn))
        conn.commit()
    text = daily_queue.render(q, sb)
    out = Path(__file__).resolve().parent.parent.parent / "reports" / f"today_{q['day']}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"\nToday's queue: {out}")
    for f in q["followups"]:
        print(f"  FOLLOW-UP  {f['title'][:70]}")
    for n, it in enumerate(q["items"], 1):
        print(f"  {n}. {it['channel']:8} {it['title'][:80]}")
    print(f"  In reserve: {q['pool']}")
    if not q.get("warm_total"):
        print('  No warm contacts yet: add people you know with `python -m src.cli.main contact add "Name" --org Company`.')


def cmd_contact(args):
    """People you already know: the warm channel of the daily queue. Stored only in the local database."""
    from src.storage import warm_network
    from src.storage.db import get_db_connection

    init_db()
    with get_db_connection() as conn:
        if args.contact_command == "add":
            cid = warm_network.add_contact(conn, args.name, args.relation, args.org, args.reach, args.note)
            conn.commit()
            print(f"Saved {args.name} as {cid}. It will appear in `today`; after messaging them run "
                  f"`python -m src.cli.main lead mark {cid} CONTACTED`.")
        elif args.contact_command == "import":
            n = warm_network.import_csv(conn, Path(args.file))
            conn.commit()
            print(f"Added {n} new contacts from {args.file}.")
        else:
            rows = warm_network.contacts(conn)
            if not rows:
                print('No contacts yet. Add one: python -m src.cli.main contact add "Name" --relation ex-colleague --org Company')
                return
            print(tabulate([[c["id"], c["name"], c["relation"], c["org"], c["reach"], c["status"] or "-"] for c in rows],
                           headers=["Id", "Name", "Relation", "Org", "Reach", "Status"], tablefmt="simple"))


def cmd_log(args):
    """Record hours spent or money received."""
    from src.storage import ledger
    from src.storage.db import get_db_connection
    from src.intelligence.lead_digest import parse_post_id

    init_db()
    with get_db_connection() as conn:
        try:
            if args.log_command == "time":
                ledger.log_time(conn, args.hours, args.channel, args.note or "")
                msg = f"Logged {args.hours:g} h ({args.channel})."
            else:
                lead = parse_post_id(args.lead) if args.lead else None
                ledger.log_income(conn, args.amount, args.currency, args.channel, lead, args.note or "")
                msg = f"Logged income {args.amount:,.0f} {args.currency.upper()}" + (f" for {lead}" if lead else "") + "."
        except ValueError as e:
            print(f"Could not record: {e}")
            return
        conn.commit()
        print(msg)
        print("\n".join(ledger.scoreboard_lines(ledger.scoreboard(conn))[2:5]))


def cmd_scoreboard(args):
    """Hours, outreach, replies and income per channel, with a verdict for each channel."""
    from src.storage import ledger
    from src.storage.db import get_db_connection

    init_db()
    with get_db_connection() as conn:
        print("\n".join(ledger.scoreboard_lines(ledger.scoreboard(conn))))


def cmd_earnings(args):
    """Earning insights report: growing kinds of paid work, credible earning reports, niche checks."""
    from src.intelligence.earning_insights import build_report
    from src.storage.db import get_db_connection

    init_db()
    with get_db_connection() as conn:
        text = build_report(conn)
    out = Path(__file__).resolve().parent.parent.parent / "reports" / f"earning_insights_{datetime.now().strftime('%Y-%m-%d')}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"Earning insights written: {out}")


def cmd_report(args):
    """Write the career intelligence report (compensation, skills demand, hiring channels)."""
    from src.storage.db import get_db_connection
    from src.intelligence.career_report import build_report

    init_db()
    out = Path(args.out) if args.out else Path(__file__).resolve().parent.parent.parent / "reports" / f"career_report_{datetime.now().strftime('%Y-%m-%d')}.md"
    csv_path = out.with_name(out.stem.replace("career_report", "pay_observations") + ".csv")
    with get_db_connection() as conn:
        text = build_report(conn, days=args.days, csv_path=csv_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    if args.print:
        print(text)
    else:
        print(f"Report written: {out}")
        print(f"Pay observations CSV: {csv_path}")


def main():
    parser = argparse.ArgumentParser(description="Reddit Opportunity & Career Intelligence CLI")
    subparsers = parser.add_subparsers(dest="command")

    # Ingest
    p_ingest = subparsers.add_parser("ingest", help="Ingest Reddit posts from Arctic Shift")
    p_ingest.add_argument("--subreddit", type=str, help="Subreddit name")
    p_ingest.add_argument("--all-v1", action="store_true", help="Ingest all 18 V1 subreddits")
    p_ingest.add_argument("--days", type=int, default=14, help="Window in days (default: 14)")
    p_ingest.add_argument("--comments", action="store_true", help="Also ingest comments (slow on large subreddits; comment threads hold many first-person pay figures)")

    # Classify
    p_classify = subparsers.add_parser("classify", help="Run 3-stage candidate filter and classifier")
    p_classify.add_argument("--limit", type=int, default=5000, help="Max posts to classify")

    # Opportunities
    p_opps = subparsers.add_parser("opportunities", help="List surfaced opportunities")
    p_opps.add_argument("--days", type=int, default=30)
    p_opps.add_argument("--intent", type=str, help="Filter by Intent (A, B, C, D, E)")
    p_opps.add_argument("--action", type=str, help="Filter by Action (DM_NOW, RESEARCH_FIRST, OBSERVE, IGNORE)")
    p_opps.add_argument("--cv-match", type=str, help="Filter by CV Match (CV_MATCH_STRONG, CV_MATCH_PARTIAL, CV_MATCH_GAP, CV_MATCH_OUTSIDE)")
    p_opps.add_argument("--bucket", type=str, help="Filter by Category Bucket (DIRECT_JOB_MATCH, FREELANCE_BUSINESS_APP, ADJACENT_OPPORTUNITY, BUSINESS_PAIN, NOISE)")
    p_opps.add_argument("--type", type=str, help="Filter by Opportunity Type (FULL_TIME, CONTRACT, FIXED_SCOPE_FREELANCE, SMALL_GIG, REFERRAL, CLIENT_PAIN, CAREER_INTELLIGENCE, DISCUSSION, IGNORE)")
    p_opps.add_argument("--weekend", type=str, help="Filter by Weekend Fit (WEEKEND_NOW, WEEKEND_POSSIBLE, REVIEW, PART_TIME, LONG_TERM, NOT_FEASIBLE, UNKNOWN)")
    p_opps.add_argument("--budget-tier", type=str, choices=["TIER_A_HIGH_VALUE", "TIER_B_MARKET", "TIER_C_LOWBALL", "TIER_UNKNOWN"], help="Filter by Quantitative Budget Tier")
    p_opps.add_argument("--min-conf", type=float, default=0.5, help="Minimum overall confidence")
    p_opps.add_argument("--limit", type=int, default=20, help="Max results")

    # Weekend Gigs
    p_weekend = subparsers.add_parser("weekend", help="Show top weekend-feasible freelance opportunities")
    p_weekend.add_argument("--days", type=int, default=21, help="Max post age in days (default: 21, 0=all)")
    p_weekend.add_argument("--limit", type=int, default=10, help="Max weekend results (default: 10)")

    # Career Intelligence Pipeline
    p_career = subparsers.add_parser("career", help="Career pipeline: jobs, referrals, interviews, learnings, market")
    career_subs = p_career.add_subparsers(dest="career_subcommand", required=True)

    # career jobs
    p_c_jobs = career_subs.add_parser("jobs", help="Direct full-time & contract job postings")
    p_c_jobs.add_argument("--skill", type=str, help="Filter by skill (e.g. node, react, typescript)")
    p_c_jobs.add_argument("--remote", action="store_true", help="Filter for remote roles only")
    p_c_jobs.add_argument("--limit", type=int, default=15, help="Max results (default: 15)")

    # career referrals
    p_c_ref = career_subs.add_parser("referrals", help="Employee internal referral opportunities")
    p_c_ref.add_argument("--company", type=str, help="Filter by company name (e.g. razorpay, google)")
    p_c_ref.add_argument("--skill", type=str, help="Filter by skill")
    p_c_ref.add_argument("--limit", type=int, default=15, help="Max results (default: 15)")

    # career interviews
    p_c_int = career_subs.add_parser("interviews", help="Real interview experiences and technical rounds")
    p_c_int.add_argument("--company", type=str, help="Filter by company (e.g. razorpay, amazon)")
    p_c_int.add_argument("--topic", type=str, help="Filter by topic (e.g. system design, dsa, event loop)")
    p_c_int.add_argument("--limit", type=int, default=15, help="Max results (default: 15)")

    # career learnings
    p_c_learn = career_subs.add_parser("learnings", help="Job learnings, skills demanded, and interview patterns")
    p_c_learn.add_argument("--skill", type=str, help="Filter by skill (e.g. node, postgres, redis)")
    p_c_learn.add_argument("--limit", type=int, default=15, help="Max results (default: 15)")

    # career market
    p_c_mkt = career_subs.add_parser("market", help="Market compensation and CTC brackets intelligence")
    p_c_mkt.add_argument("--skill", type=str, help="Filter by skill (e.g. node, react)")
    p_c_mkt.add_argument("--location", type=str, help="Filter by location (e.g. pune, bangalore, remote)")

    p_ingc = subparsers.add_parser("ingest-comments", help="Fetch comment threads for posts that state pay (resumable, much faster than ingest --comments)")
    p_ingc.add_argument("--subreddit", type=str, default="developersIndia")
    p_ingc.add_argument("--days", type=int, default=180)
    p_ingc.add_argument("--min-comments", type=int, default=8, help="Skip threads with fewer comments (default: 8)")
    p_ingc.add_argument("--max-threads", type=int, default=300, help="Busiest N threads per run (default: 300)")
    p_ingc.add_argument("--max-pages", type=int, default=5, help="Pages of 100 comments per thread (default: 5)")

    p_leads = subparsers.add_parser("leads", help="Score recent hiring/need-help posts into a lead digest (tiers A, B, NEED) with reasons and flags")
    p_leads.add_argument("--days", type=int, default=45, help="Window in days (default: 45)")
    p_leads.add_argument("--tier", type=str, help="Comma-separated tiers to keep, e.g. A,B")
    p_leads.add_argument("--out", type=str, help="Output markdown path (default: reports/leads_<date>.md)")
    p_leads.add_argument("--print", action="store_true", help="Also print the digest")
    p_leads.add_argument("--enrich", type=int, default=30, help="Read comment threads for the top N leads (default 30; 0 skips the network step)")
    p_leads.add_argument("--all", action="store_true", help="Also show leads you already marked CONTACTED/REPLIED/PAID/REJECTED")

    p_lead = subparsers.add_parser("lead", help="Track leads: mark outreach status, list, funnel, or draft a reply")
    lead_sub = p_lead.add_subparsers(dest="lead_command", required=True)
    p_lm = lead_sub.add_parser("mark", help="Record outreach status for a lead (post link or id)")
    p_lm.add_argument("post", type=str, help="Reddit post link or id")
    p_lm.add_argument("status", type=str, help="NEW, VERIFIED, CONTACTED, REPLIED, CALL, PROPOSAL, PAID or REJECTED")
    p_lm.add_argument("--notes", type=str, help="Short note (max 2000 chars)")
    p_lm.add_argument("--amount", type=float, help="Amount paid (required for PAID)")
    p_lm.add_argument("--currency", type=str, default="USD", help="USD, INR, EUR or GBP (default USD)")
    p_ll = lead_sub.add_parser("list", help="List leads you recorded")
    p_ll.add_argument("--status", type=str, help="Only this status")
    lead_sub.add_parser("funnel", help="Outreach funnel, conversion by lead type and follow-ups due")
    p_ld = lead_sub.add_parser("draft", help="Print a reply draft for one post (link or id)")
    p_ld.add_argument("post", type=str, help="Reddit post link or id")

    p_refresh = subparsers.add_parser("refresh", help="Ingest the last few days of the lead subreddits, then rebuild the digest and reply drafts")
    p_refresh.add_argument("--ingest-days", type=int, default=7, help="Days of posts to fetch (default 7)")
    p_refresh.add_argument("--days", type=int, default=45, help="Digest window in days (default 45)")
    p_refresh.add_argument("--no-ingest", action="store_true", help="Skip fetching; just rebuild from stored posts")
    p_refresh.add_argument("--enrich", type=int, default=30, help="Read comment threads for the top N leads (default 30)")
    p_refresh.add_argument("--all", action="store_true", help="Also show leads you already actioned")

    # Re-extract + report
    p_reex = subparsers.add_parser("reextract", help="Recompute compensation, skills, location and experience for stored job/interview rows")
    p_reex.add_argument("--no-backup", action="store_true", help="Skip the database backup copy")
    p_reex.add_argument("--hide-noise", action="store_true", help="Hide interview rows that are ads or career-advice questions (sets is_ghost=1)")
    p_today = subparsers.add_parser("today", help="Daily queue: follow-ups plus the best job, service and AI-eval actions, with drafts")
    p_today.add_argument("--fetch", action="store_true", help="Fetch fresh Hacker News hiring posts and recent subreddit posts first (slow)")
    p_today.add_argument("--ingest-days", type=int, default=2, help="Days of subreddit posts to fetch with --fetch (default 2)")
    p_today.add_argument("--minutes", type=int, default=None, help="Time budget (default: daily_minutes in config/user_profile.json)")
    p_today.add_argument("--offline", action="store_true", help="Skip the check for posts Reddit has removed since they were stored")

    p_contact = subparsers.add_parser("contact", help="People you already know (the warm channel of `today`)")
    contact_sub = p_contact.add_subparsers(dest="contact_command", required=True)
    p_ca = contact_sub.add_parser("add", help='Add a person, e.g. contact add "Priya Shah" --relation ex-manager --org Acme --reach WhatsApp')
    p_ca.add_argument("name")
    p_ca.add_argument("--relation", default="", help="How you know them (ex-colleague, friend, past client...)")
    p_ca.add_argument("--org", default="", help="Their business or employer")
    p_ca.add_argument("--reach", default="", help="How you talk to them: a profile link, WhatsApp, an email")
    p_ca.add_argument("--note", default="", help="What they do, or a problem you suspect they have")
    p_ci = contact_sub.add_parser("import", help="Add contacts from a CSV with columns name, relation, org, reach, note")
    p_ci.add_argument("file")
    contact_sub.add_parser("list", help="List contacts and their outreach status")

    p_log = subparsers.add_parser("log", help="Log hours spent or income received (feeds the scoreboard)")
    log_sub = p_log.add_subparsers(dest="log_command", required=True)
    p_lt = log_sub.add_parser("time", help="Hours spent, e.g. `log time 0.5 --channel job`")
    p_lt.add_argument("hours", type=float)
    p_lt.add_argument("--channel", default="other", choices=list(CHANNELS))
    p_lt.add_argument("--note", default="")
    p_li = log_sub.add_parser("income", help="Money received, e.g. `log income 25000 --currency INR --lead <id>`")
    p_li.add_argument("amount", type=float)
    p_li.add_argument("--currency", default="INR", choices=["INR", "USD", "EUR", "GBP"])
    p_li.add_argument("--channel", default="other", choices=list(CHANNELS))
    p_li.add_argument("--lead", default=None, help="Lead link or id the money came from")
    p_li.add_argument("--note", default="")

    subparsers.add_parser("scoreboard", help="Hours vs income and outreach per channel, with a verdict per channel")
    subparsers.add_parser("earnings", help="Earning insights: growing paid work, credible earning reports, niche checks")

    p_rep = subparsers.add_parser("report", help="Career report: pay benchmarks by experience, skills demand, hiring channels")
    p_rep.add_argument("--days", type=int, default=180, help="Window in days (default: 180)")
    p_rep.add_argument("--out", type=str, help="Output markdown path (default: reports/career_report_<date>.md)")
    p_rep.add_argument("--print", action="store_true", help="Print the report instead of only writing the file")

    # Outcomes
    p_outcomes = subparsers.add_parser("outcomes", help="Show empirical outcome funnel metrics")

    # Detail
    p_detail = subparsers.add_parser("detail", help="View full opportunity breakdown with facts and inferences")
    p_detail.add_argument("opp_id", type=str, help="Opportunity ID")

    # Outcome record
    p_outcome = subparsers.add_parser("outcome", help="Record feedback outcome for an opportunity")
    p_outcome.add_argument("--opp-id", type=str, required=True)
    p_outcome.add_argument("--status", type=str, required=True, choices=[
        "DISCOVERED", "VERIFIED", "CONTACTED", "REPLIED", 
        "CALL_SCHEDULED", "CALL_COMPLETED", "PROPOSAL_SENT", 
        "OFFER_RECEIVED", "PAID", "COMPLETED", "REJECTED", 
        "NO_RESPONSE", "EXPIRED", "SCAM", "WITHDRAWN",
        "NEW", "REVIEWED", "CONVERSATION", "CALL", "INTERVIEW", "NOT_RELEVANT"
    ])
    p_outcome.add_argument("--notes", type=str)
    p_outcome.add_argument("--amount", type=float)
    p_outcome.add_argument("--currency", type=str, default="INR")

    # Stats
    subparsers.add_parser("stats", help="Show system database and funnel statistics")

    # Web Dashboard
    p_web = subparsers.add_parser("web", help="Launch interactive opportunity radar web dashboard")
    p_web.add_argument("--host", type=str, default="127.0.0.1", help="Host address (default: 127.0.0.1)")
    p_web.add_argument("--port", type=int, default=8765, help="Port number (default: 8765)")

    # Prospects (Consultative Decision Engine)
    p_prosp = subparsers.add_parser("prospects", help="Consultative decision engine: business operational pain matching playbooks")
    p_prosp.add_argument("--scan", action="store_true", help="Scan raw posts and update prospects table")
    p_prosp.add_argument("--days", type=int, default=45, help="Max post age in days (default: 45, 0=all)")
    p_prosp.add_argument("--playbook", type=str, help="Filter by playbook key (e.g. PLAYBOOK_1_SYSTEMS_OVERHAUL)")
    p_prosp.add_argument("--max-burden", type=str, choices=["LOW", "MEDIUM"], help="Filter by maximum maintenance burden")
    p_prosp.add_argument("--limit", type=int, default=15, help="Max results (default: 15)")

    p_requests = subparsers.add_parser("requests", help="Recent direct technical roles and project requests")
    p_requests.add_argument("--days", type=int, default=30, help="Max post age in days (default: 30)")
    p_requests.add_argument("--limit", type=int, default=15, help="Max results (default: 15)")

    p_prosp_det = subparsers.add_parser("prospect", help="View full decision dossier and diagnostic comment for a prospect")
    p_prosp_det.add_argument("post_id", type=str, help="Reddit Post ID or Prospect ID")

    # Pitch generator
    p_pitch = subparsers.add_parser("pitch", help="Generate ready-to-send technical pitch or DM for an opportunity or post")
    p_pitch.add_argument("id", type=str, help="Opportunity ID (opp_xxx) or Reddit Post ID")

    # Speed to lead daemon
    p_watch = subparsers.add_parser("watch", help="Speed-to-Lead background daemon to alert on hot P1/P2 deals")
    p_watch.add_argument("--once", action="store_true", help="Run a single polling cycle instead of daemon loop")
    p_watch.add_argument("--interval", type=int, default=900, help="Polling interval in seconds (default: 900)")
    p_watch.add_argument("--min-tier", type=str, default="P2", choices=["P1", "P2", "ALL"], help="Minimum tier to alert on (default: P2)")
    p_watch.add_argument("--min-score", type=int, default=0, help="Minimum 0-100 lead score threshold (e.g. 70)")
    p_watch.add_argument("--subreddits", type=str, help="Comma-separated subreddits to monitor")

    # External Forums & Bounties (Make, n8n, HN, Bounty Radar)
    p_forums = subparsers.add_parser("forums-hunt", help="Search paid contracts & bounties on Make Hire Help, n8n Jobs, HN, and Bounty Radar")
    p_forums.add_argument("--source", type=str, default="all", choices=["all", "make", "n8n", "hn", "bounty"], help="Source to query (default: all)")
    p_forums.add_argument("--scrape", action="store_true", help="Fetch live feeds from external forums & bounties")
    p_forums.add_argument("--include-nocode", action="store_true", help="Include pure n8n/Make-only posts without Python/Node/API code skills")
    p_forums.add_argument("--min-usd", type=float, default=50.0, help="Minimum GitHub bounty USD amount (default: 50)")
    p_forums.add_argument("--limit", type=int, default=20, help="Max results to display (default: 20)")

    # Jobs Hunt (JobSpy: Indeed, LinkedIn, etc.)
    p_jobs = subparsers.add_parser("jobs-hunt", help="Search funded external contracts and jobs across Indeed and LinkedIn via JobSpy")
    p_jobs.add_argument("--query", type=str, default="TypeScript Node", help="Search query or skill (default: 'TypeScript Node')")
    p_jobs.add_argument("--location", type=str, default="Remote", help="Location (default: 'Remote')")
    p_jobs.add_argument("--sites", type=str, default="indeed,linkedin", help="Target platforms: indeed, linkedin (default: 'indeed,linkedin')")
    p_jobs.add_argument("--site", type=str, help="Filter stored results by site (indeed, linkedin)")
    p_jobs.add_argument("--min-rate", type=float, help="Minimum hourly compensation rate (e.g. 50.0)")
    p_jobs.add_argument("--rate-tier", type=str, choices=["TIER_A_HIGH_VALUE", "TIER_B_MARKET", "TIER_C_LOWBALL", "TIER_UNKNOWN"], help="Filter by Budget Tier")
    p_jobs.add_argument("--scrape", action="store_true", help="Force fresh scrape from job boards")
    p_jobs.add_argument("--limit", type=int, default=15, help="Max results to display (default: 15)")

    # Equities & Growth Stocks Intelligence
    p_eq = subparsers.add_parser("equity", help="Equity & growth stocks intelligence from r/indiagrowthstocks")
    p_eq.add_argument("--scrape", action="store_true", help="Scrape latest threads and comments")
    p_eq.add_argument("--days", type=int, default=365, help="Day window (default: 365)")
    p_eq.add_argument("--company", type=str, help="Filter by specific company name or ticker")

    args = parser.parse_args()
    if args.command == "ingest":
        cmd_ingest(args)
    elif args.command == "classify":
        cmd_classify(args)
    elif args.command == "opportunities":
        cmd_opportunities(args)
    elif args.command == "weekend":
        cmd_weekend(args)
    elif args.command == "career":
        cmd_career(args)
    elif args.command == "ingest-comments":
        cmd_ingest_comments(args)
    elif args.command == "reextract":
        cmd_reextract(args)
    elif args.command == "report":
        cmd_report(args)
    elif args.command == "leads":
        cmd_leads(args)
    elif args.command == "lead":
        cmd_lead(args)
    elif args.command == "refresh":
        cmd_refresh(args)
    elif args.command == "today":
        cmd_today(args)
    elif args.command == "log":
        cmd_log(args)
    elif args.command == "contact":
        cmd_contact(args)
    elif args.command == "scoreboard":
        cmd_scoreboard(args)
    elif args.command == "earnings":
        cmd_earnings(args)
    elif args.command == "jobs-hunt":
        cmd_jobs_hunt(args)
    elif args.command == "forums-hunt":
        cmd_forums_hunt(args)
    elif args.command == "equity":
        cmd_equity(args)
    elif args.command == "prospects":
        cmd_prospects(args)
    elif args.command == "requests":
        cmd_requests(args)
    elif args.command == "prospect":
        cmd_prospect_detail(args)
    elif args.command == "pitch":
        cmd_pitch(args)
    elif args.command == "watch":
        cmd_watch(args)
    elif args.command == "outcomes":
        cmd_outcomes(args)
    elif args.command == "detail":
        cmd_detail(args)
    elif args.command == "outcome":
        cmd_outcome(args)
    elif args.command == "stats":
        cmd_stats(args)
    elif args.command == "web":
        cmd_web(args)
    else:
        parser.print_help()

if __name__ == "__main__":
    configure_windows_utf8()
    main()
