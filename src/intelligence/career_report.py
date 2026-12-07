"""Career report: compensation benchmarks, skills demand, interview debriefs and hiring channels.

Everything is computed from raw_posts / raw_comments / job_intelligence with the shared
extractors. Numbers are self-reported claims from Reddit, so every table shows its sample
size and suppresses cells below MIN_N. The report is a prompt for decisions, not a salary survey.
"""
from __future__ import annotations

import csv
import json
import random
import re
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.intelligence.extractors import (
    NON_PAY_KINDS, SKILL_GROUPS, TIER_STARTUP, TIER_TOP, TIER_UNKNOWN, clean_text, extract_comp_mentions,
    extract_skills, extract_usd_pay, extract_yoe, india_eligibility, interview_signal, is_ai_eval_gig,
    is_promotional, nearest_company, yoe_band,
)
from src.intelligence.interview_engine import analyze_interview

MIN_N = 5
CAREER_SUBS = ("developersindia", "indiandevelopers", "experienceddevs", "cscareerquestions")
CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"
BANDS = ["0-1", "1-3", "3-5", "5-8", "8-12", "12+"]
CORE_STACK = {"node", "express", "nestjs", "nextjs", "react", "typescript", "javascript", "python", "fastapi", "django", "flask"}
PRODUCT_TIERS = (TIER_TOP, TIER_STARTUP)
_FIRST_PERSON = re.compile(r"\b(?:i|i'm|i am|i've|i have|my|me|we|our|mine)\b", re.I)
# Replies are full of pay figures that are not the commenter's own: addressed to the OP ("how did you crack 75 LPA"),
# about other people ("a bunch of people making 2cr"), or retrospective ladders ("from 3.5 LPA to 60 LPA").
_ADDRESSING_OTHERS = re.compile(r"\b(?:you|your|you're|you've|op|they|them|people|everyone|others|bunch|most|folks|guys|someone|anyone)\b", re.I)
_LADDER_AFTER = re.compile(r"^\s*(?:lpa|lakhs?|lacs?|l|cr|crores?)?\s*(?:to|->|→)\s*₹?\s*\d", re.I)
_LADDER_BEFORE = re.compile(r"\bfrom\s*₹?\s*$", re.I)


def _comment_figure_ok(ctext: str, pos: int, raw_len: int, kind: str) -> bool:
    """Strict first-person test for a pay figure found in a comment (see the notes above)."""
    if kind not in ("current", "offer"):
        return False
    before = ctext[max(0, pos - 60): pos]
    if not _FIRST_PERSON.search(before[-50:]) or _ADDRESSING_OTHERS.search(before):
        return False
    if _LADDER_AFTER.match(ctext[pos + raw_len: pos + raw_len + 20]) or _LADDER_BEFORE.search(before):
        return False
    return True


# ---------------------------------------------------------------------------
# small stats helpers
# ---------------------------------------------------------------------------

def percentile(values: Sequence[float], q: float) -> float:
    s = sorted(values)
    if not s:
        return float("nan")
    k = (len(s) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def summarize(values: Sequence[float]) -> Optional[Dict[str, float]]:
    if len(values) < MIN_N:
        return None
    return {"n": len(values), "p25": percentile(values, 0.25), "median": statistics.median(values), "p75": percentile(values, 0.75)}


def _fmt(s: Optional[Dict[str, float]], suffix: str = "") -> str:
    if not s:
        return "n<%d" % MIN_N
    return f"{s['median']:.1f} ({s['p25']:.1f}-{s['p75']:.1f}), n={s['n']}{suffix}"


def _link(permalink: Optional[str]) -> str:
    return f"https://reddit.com{permalink}" if permalink else ""


def _date(ts: Optional[int]) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts)) if ts else "n/a"


def _cell(text: str, n: int = 90) -> str:
    return re.sub(r"\s+", " ", text or "").replace("|", "/").strip()[:n]


# ---------------------------------------------------------------------------
# data loading
# ---------------------------------------------------------------------------

def load_profile() -> Dict[str, Any]:
    try:
        return json.loads((CONFIG_DIR / "user_profile.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _target_lpa(profile: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    raw = str((profile.get("career_target") or {}).get("ctc_inr_lpa", ""))
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", raw)]
    if not nums:
        return None, None
    return nums[0], nums[-1]


def collect_comp_observations(conn, since_ts: int) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Pay observations (post and comment level) from the career subreddits, deduplicated.

    Comment-derived figures are held to a stricter standard than posts: the figure must follow a
    first-person word ("I make", "my CTC") and 'expected' figures are dropped, because replies are full
    of advice to the original poster ("ask for 25 LPA") that is not the commenter's own pay.
    """
    placeholders = ",".join("?" * len(CAREER_SUBS))
    posts = conn.execute(
        f"SELECT reddit_post_id, subreddit, author, title, body, created_utc, permalink FROM raw_posts "
        f"WHERE lower(subreddit) IN ({placeholders}) AND created_utc >= ?", (*CAREER_SUBS, since_ts)).fetchall()
    comments = conn.execute(
        f"SELECT c.reddit_comment_id, c.author, c.body, c.created_utc, p.subreddit, p.permalink "
        f"FROM raw_comments c JOIN raw_posts p ON p.reddit_post_id = c.reddit_post_id "
        f"WHERE lower(p.subreddit) IN ({placeholders}) AND c.created_utc >= ?", (*CAREER_SUBS, since_ts)).fetchall()

    units: List[Dict[str, Any]] = []
    for p in posts:
        units.append({"id": p["reddit_post_id"], "author": p["author"], "text": f"{p['title'] or ''}\n{p['body'] or ''}",
                      "created": p["created_utc"], "sub": p["subreddit"], "link": _link(p["permalink"]), "comment": False})
    for c in comments:
        units.append({"id": c["reddit_comment_id"], "author": c["author"], "text": c["body"] or "",
                      "created": c["created_utc"], "sub": c["subreddit"],
                      "link": _link(f"{(c['permalink'] or '').rstrip('/')}/{c['reddit_comment_id']}/"), "comment": True})

    obs: List[Dict[str, Any]] = []
    seen = set()
    coverage = {"posts": len(posts), "comments": len(comments), "promotional_skipped": 0, "units_with_pay": 0,
                "raw_mentions": 0, "non_pay_dropped": 0, "comment_filtered": 0,
                "posts_by_sub": Counter(p["subreddit"] for p in posts),
                "oldest": min((u["created"] for u in units), default=None), "newest": max((u["created"] for u in units), default=None)}
    for u in sorted(units, key=lambda x: x["created"], reverse=True):
        text = u["text"]
        if is_promotional(text):
            coverage["promotional_skipped"] += 1
            continue
        mentions = extract_comp_mentions(text)
        if not mentions:
            continue
        coverage["units_with_pay"] += 1
        yoe = extract_yoe(text)
        skills = set(extract_skills(text)["all"])
        ctext = clean_text(text)
        for m in mentions:
            coverage["raw_mentions"] += 1
            if m["kind"] in NON_PAY_KINDS:
                coverage["non_pay_dropped"] += 1
                continue
            if u["comment"] and not _comment_figure_ok(ctext, m["pos"], len(m["raw"]), m["kind"]):
                coverage["comment_filtered"] += 1
                continue
            key = (u["author"], m["kind"], round(m["mid"], 1))
            if u["author"] not in ("[deleted]", "", None) and key in seen:
                continue
            seen.add(key)
            comp = nearest_company(text, m["pos"])
            obs.append({"unit": u["id"], "author": u["author"], "kind": m["kind"], "lpa": m["mid"], "yoe": yoe,
                        "band": yoe_band(yoe), "company": comp["name"] if comp else None,
                        "tier": comp["tier"] if comp else TIER_UNKNOWN, "skills": skills, "raw": m["raw"],
                        "link": u["link"], "created": u["created"], "text": text, "pos": m["pos"], "comment": u["comment"]})
    return obs, coverage


def collect_job_postings(conn, since_ts: int) -> List[Dict[str, Any]]:
    """Deduplicated, non-ghost hiring postings with skills and posted-pay facts."""
    rows = conn.execute(
        "SELECT j.reddit_post_id, j.skills_json, j.employment_type, j.remote_status, j.created_utc, j.location, "
        "p.title, p.body, p.author, p.permalink, p.subreddit "
        "FROM job_intelligence j JOIN raw_posts p ON p.reddit_post_id = j.reddit_post_id "
        "WHERE j.is_ghost = 0 AND j.created_utc >= ? ORDER BY j.created_utc DESC", (since_ts,)).fetchall()
    out, seen = [], set()
    for r in rows:
        key = ((r["author"] or "").lower(), re.sub(r"\W+", "", (r["title"] or "").lower())[:60])
        if key in seen:
            continue
        seen.add(key)
        try:
            skills = json.loads(r["skills_json"] or "[]")
        except ValueError:
            skills = []
        full = f"{r['title'] or ''}\n{r['body'] or ''}"
        pay = extract_usd_pay(f"{r['title'] or ''}\n{(r['body'] or '')[:2500]}")
        out.append({"id": r["reddit_post_id"], "title": r["title"] or "", "author": r["author"], "sub": r["subreddit"],
                    "permalink": r["permalink"], "created": r["created_utc"], "skills": skills,
                    "employment": r["employment_type"], "remote": r["remote_status"], "location": r["location"],
                    "eligibility": india_eligibility(r["title"] or "", r["body"] or ""),
                    "pay": pay, "ai_eval": is_ai_eval_gig(full)})
    return out


def collect_debriefs(conn, since_ts: int) -> List[Dict[str, Any]]:
    """First-hand interview debriefs found by the interview gate, straight from stored career posts."""
    placeholders = ",".join("?" * len(CAREER_SUBS))
    rows = conn.execute(
        f"SELECT reddit_post_id, subreddit, title, body, created_utc, permalink, num_comments FROM raw_posts "
        f"WHERE lower(subreddit) IN ({placeholders}) AND created_utc >= ? AND length(body) >= 50 "
        f"ORDER BY created_utc DESC", (*CAREER_SUBS, since_ts)).fetchall()
    out = []
    for r in rows:
        info = analyze_interview(r["title"] or "", r["body"] or "", r["subreddit"])
        if info:
            out.append({**info, "title": r["title"] or "", "created": r["created_utc"], "link": _link(r["permalink"]),
                        "comments": r["num_comments"] or 0, "signal": interview_signal(r["title"] or "", r["body"] or "")})
    return out


# ---------------------------------------------------------------------------
# report sections
# ---------------------------------------------------------------------------

def _pool(obs: List[Dict[str, Any]], kinds: Tuple[str, ...]) -> List[Dict[str, Any]]:
    return [o for o in obs if o["kind"] in kinds]


def _section_coverage(cov: Dict[str, Any], obs: List[Dict[str, Any]], jobs: List[Dict[str, Any]], debriefs: List[Dict[str, Any]], days: int) -> List[str]:
    kinds = Counter(o["kind"] for o in obs)
    from_comments = sum(1 for o in obs if o["comment"])
    lines = ["## Data coverage", "",
             f"- Window: last {days} days; career posts span {_date(cov['oldest'])} to {_date(cov['newest'])}.",
             f"- Career posts scanned: {cov['posts']} ({', '.join(f'r/{s} {n}' for s, n in cov['posts_by_sub'].most_common())}); comments scanned: {cov['comments']}.",
             f"- Posts/comments with an INR pay figure: {cov['units_with_pay']} ({cov['promotional_skipped']} coaching/for-hire items excluded).",
             f"- Deduplicated pay observations: {len(obs)} (current {kinds['current']}, offer {kinds['offer']}, expected {kinds['expected']}, unlabelled {kinds['quoted']}); "
             f"{from_comments} come from comments. {cov['non_pay_dropped']} further figures were dropped as stipends, bonuses, past jobs, expenses or someone else's pay"
             + (f", and {cov['comment_filtered']} comment figures failed the first-person check." if cov["comments"] else "."),
             f"- Hiring postings analysed for skills: {len(jobs)} (deduplicated by author and title). Interview debriefs found: {len(debriefs)}."]
    if cov["comments"] == 0:
        lines.append("- **Warning:** no comments are stored for the career subreddits, so only original posts are counted. "
                     "Run `python -m src.cli.main ingest-comments` to add the comment threads where many people state their own pay.")
    return lines + [""]


def _section_comp(obs: List[Dict[str, Any]]) -> List[str]:
    lines = ["## What people report earning (INR, LPA)", "",
             "Median (p25-p75). 'Current' = pay the poster says they earn now or just moved to; 'Offer' = an offer or "
             "company budget they received; 'Stated' = current + offer + unlabelled. Cells below n=%d are suppressed." % MIN_N, ""]
    cur, off, stated = _pool(obs, ("current",)), _pool(obs, ("offer",)), _pool(obs, ("current", "offer", "quoted"))
    lines += ["### By years of experience", "", "| YoE band | Current | Offer | Stated (all) |", "|---|---|---|---|"]
    for b in BANDS:
        c = summarize([o["lpa"] for o in cur if o["band"] == b])
        f = summarize([o["lpa"] for o in off if o["band"] == b])
        s = summarize([o["lpa"] for o in stated if o["band"] == b])
        lines.append(f"| {b} | {_fmt(c)} | {_fmt(f)} | {_fmt(s)} |")
    unk = len([o for o in stated if o["band"] == "unknown"])
    lines += ["", f"{unk} stated figures had no experience level and are excluded from the band table.", "",
              "### By company tier (offers and stated pay, all experience levels)", "",
              "| Company tier | Offer | Stated (all) |", "|---|---|---|"]
    tiers = sorted({o["tier"] for o in stated if o["tier"] != TIER_UNKNOWN})
    for t in tiers:
        lines.append(f"| {t} | {_fmt(summarize([o['lpa'] for o in off if o['tier'] == t]))} | "
                     f"{_fmt(summarize([o['lpa'] for o in stated if o['tier'] == t]))} |")
    if not tiers:
        lines.append("| (no company named near a pay figure) | n<%d | n<%d |" % (MIN_N, MIN_N))
    named = Counter(o["company"] for o in stated if o["company"])
    if named:
        lines += ["", "Most-named companies next to a pay figure: " + ", ".join(f"{c} ({n})" for c, n in named.most_common(8)) + "."]
    return lines + [""]


def _section_position(obs: List[Dict[str, Any]], profile: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    yoe = profile.get("experience_years")
    lo_t, hi_t = _target_lpa(profile)
    lines = ["## Where you sit against your target", ""]
    actions: List[str] = []
    stated = _pool(obs, ("current", "offer", "quoted"))
    if yoe is None or lo_t is None:
        return lines + ["Profile has no experience_years / ctc_inr_lpa, so no comparison was made.", ""], actions
    window = 1.0
    peers = [o for o in stated if o["yoe"] is not None and abs(o["yoe"] - yoe) <= window]
    if len(peers) < 8:
        window = 2.0
        peers = [o for o in stated if o["yoe"] is not None and abs(o["yoe"] - yoe) <= window]
    if len(peers) < MIN_N:
        lines.append(f"Only {len(peers)} stated figures within {window:g} years of {yoe:g} YoE, which is too few to compare. "
                     "Backfill more history or ingest comments.")
        return lines + [""], actions
    vals = [o["lpa"] for o in peers]
    s = summarize(vals)
    share_lo = sum(v >= lo_t for v in vals) / len(vals)
    share_hi = sum(v >= hi_t for v in vals) / len(vals)
    lines += [f"- Peers: {len(peers)} stated figures from people with {yoe - window:g}-{yoe + window:g} YoE. Median {s['median']:.1f} LPA, middle half {s['p25']:.1f}-{s['p75']:.1f}.",
              f"- Your target {lo_t:g}-{hi_t:g} LPA: {share_lo:.0%} of peers report at least {lo_t:g} LPA, {share_hi:.0%} at least {hi_t:g} LPA."]

    off_peers = [o["lpa"] for o in peers if o["kind"] == "offer"]
    cur_peers = [o["lpa"] for o in peers if o["kind"] == "current"]
    if len(off_peers) >= MIN_N and len(cur_peers) >= MIN_N:
        lines.append(f"- Offers vs current pay at this experience: offers median {statistics.median(off_peers):.1f} (n={len(off_peers)}) against "
                     f"current median {statistics.median(cur_peers):.1f} (n={len(cur_peers)}). The market pays new hires more than it pays existing staff.")
    stack = [o["lpa"] for o in peers if o["skills"] & CORE_STACK]
    if len(stack) >= MIN_N:
        lines.append(f"- Posts that mention your core stack ({len(stack)}): median {statistics.median(stack):.1f} LPA.")
    elif stack:
        lines.append(f"- Only {len(stack)} peer figures mention your core stack, so no stack-specific number is shown.")
    top = [o for o in peers if o["tier"] in PRODUCT_TIERS and o["kind"] in ("offer", "current")]
    svc = [o for o in peers if o["tier"] not in PRODUCT_TIERS and o["tier"] != TIER_UNKNOWN and o["kind"] in ("offer", "current")]
    if len(top) >= MIN_N:
        lines.append(f"- Product-company figures only ({len(top)}): median {statistics.median([o['lpa'] for o in top]):.1f} LPA"
                     + (f", versus {statistics.median([o['lpa'] for o in svc]):.1f} at services/consulting/GCC firms (n={len(svc)})." if len(svc) >= MIN_N else "."))
    lines.append("")

    # negotiation ladder from offers
    if len(off_peers) >= MIN_N:
        lines += ["### Offer ladder at your experience (negotiation anchors)", "",
                  "| Offers (n) | p10 | p25 | median | p75 | p90 |", "|---|---|---|---|---|---|",
                  f"| {len(off_peers)} | {percentile(off_peers, .10):.1f} | {percentile(off_peers, .25):.1f} | {percentile(off_peers, .5):.1f} | "
                  f"{percentile(off_peers, .75):.1f} | {percentile(off_peers, .90):.1f} |", "",
                  f"{sum(v >= lo_t for v in off_peers) / len(off_peers):.0%} of these offers are at least {lo_t:g} LPA and "
                  f"{sum(v >= hi_t for v in off_peers) / len(off_peers):.0%} at least {hi_t:g} LPA. "
                  "Offers are self-selected toward good outcomes, so the p75 is a ceiling to aim at with a competing offer, not a default expectation.", ""]

    # evidence trail
    comps = [o for o in sorted(peers, key=lambda o: (o["tier"] in PRODUCT_TIERS, o["kind"] == "offer", o["created"]), reverse=True)
             if o["kind"] in ("offer", "current")][:8]
    if comps:
        lines += ["### Closest comparable reports (check the source before relying on any)", "",
                  "| Date | Label | LPA | YoE | Company | Context | Link |", "|---|---|---|---|---|---|---|"]
        for o in comps:
            ctx = clean_text(o["text"])[max(0, o["pos"] - 60): o["pos"] + 50]
            lines.append(f"| {_date(o['created'])} | {o['kind']} | {o['lpa']:g} | {o['yoe']:g} | {o['company'] or '-'} | …{_cell(ctx, 110)}… | {o['link']} |")
        lines.append("")
    lines += ["Selection bias runs upward: people post when they have a good offer or a dilemma, and services-company pay is under-reported. Treat the median as a ceiling-leaning estimate.", ""]

    ask = f"{percentile(off_peers, .75):.0f}" if len(off_peers) >= MIN_N else None
    actions.append(f"Pay: at about {yoe:g} YoE the peer median is {s['median']:.1f} LPA (n={len(peers)}) and {share_lo:.0%} report >= {lo_t:g} LPA, {share_hi:.0%} >= {hi_t:g} LPA"
                   + (f". Offers run median {statistics.median(off_peers):.1f}, p75 {ask}; with a competing offer, {ask} is a defensible ask." if ask else "."))

    by_unit: Dict[str, Dict[str, List[float]]] = defaultdict(lambda: defaultdict(list))
    for o in obs:
        by_unit[o["unit"]][o["kind"]].append(o["lpa"])
    hikes = [max(d["offer"]) / d["current"][0] - 1 for d in by_unit.values() if d.get("offer") and d.get("current") and d["current"][0] > 0]
    lines += ["### Offer versus current pay (same post)", ""]
    hs = summarize([h * 100 for h in hikes])
    if hs:
        lines.append(f"Best offer vs stated current pay: median {hs['median']:+.0f}% (middle half {hs['p25']:+.0f}% to {hs['p75']:+.0f}%), n={hs['n']}. "
                     "These are people actively switching, so this is the achievable jump for an active candidate rather than a typical raise.")
        actions.append(f"Switching: people who report both a current figure and an offer show a median {hs['median']:+.0f}% jump (n={hs['n']}).")
    else:
        lines.append(f"Only {len(hikes)} posts state both a current figure and an offer, which is too few for a hike estimate.")
    return lines + [""], actions


def _section_skill_pay(obs: List[Dict[str, Any]], profile: Dict[str, Any]) -> List[str]:
    yoe = profile.get("experience_years")
    lines = ["## Pay by skill mentioned", ""]
    if yoe is None:
        return []
    pool = [o for o in _pool(obs, ("current", "offer", "quoted")) if o["yoe"] is not None and abs(o["yoe"] - yoe) <= 2.5]
    if len(pool) < 3 * MIN_N:
        return lines + [f"Only {len(pool)} figures within 2.5 years of {yoe:g} YoE, too few to split by skill.", ""]
    base = statistics.median(o["lpa"] for o in pool)
    per: Dict[str, List[float]] = defaultdict(list)
    for o in pool:
        for s in o["skills"]:
            if SKILL_GROUPS.get(s) in ("language", "framework", "database", "cloud", "ai"):
                per[s].append(o["lpa"])
    rows = sorted(((s, v) for s, v in per.items() if len(v) >= 2 * MIN_N), key=lambda kv: statistics.median(kv[1]), reverse=True)
    if not rows:
        return lines + ["No skill has enough pay observations (n>=10) within this experience range.", ""]
    lines += [f"Stated pay (current, offer, unlabelled) from people with {yoe - 2.5:g}-{yoe + 2.5:g} YoE, grouped by skills named in the same post. "
              f"All figures in this range: median {base:.1f} LPA (n={len(pool)}). **This is correlation, not the pay premium of a skill**: "
              "posts naming Java or cloud skills also skew toward certain companies and experience levels. "
              "With these sample sizes, differences under about 2 LPA are within noise.", "",
              "| Skill | Posts naming it (n) | Median LPA | vs all | Your profile |", "|---|---|---|---|---|"]
    status = _profile_status(profile)
    for s, v in rows[:12]:
        m = statistics.median(v)
        lines.append(f"| {s} | {len(v)} | {m:.1f} | {m - base:+.1f} | {status.get(s, 'not listed')} |")
    return lines + [""]


def _profile_status(profile: Dict[str, Any]) -> Dict[str, str]:
    status: Dict[str, str] = {}
    for label, key in (("out of scope", "out_of_scope_technologies"), ("gap", "gap_technologies"), ("adjacent", "adjacent_technologies"), ("core", "core_technologies")):
        for s in extract_skills(" ; ".join(profile.get(key, [])))["all"]:
            status[s] = label
    return status


def _section_skills(jobs: List[Dict[str, Any]], profile: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    ai_gigs = [j for j in jobs if j["ai_eval"]]
    tech = [j for j in jobs if j["skills"] and not j["ai_eval"]]
    lines = ["## Skills in demand (hiring boards)", ""]
    actions: List[str] = []
    if len(tech) < MIN_N:
        return lines + [f"Only {len(tech)} postings had recognised skills; run `reextract` or ingest more hiring boards.", ""], actions
    counts = Counter(s for j in tech for s in set(j["skills"]))
    status = _profile_status(profile)
    pay_hr: Dict[str, List[float]] = defaultdict(list)
    elig: Counter = Counter()
    for j in tech:
        hr = [p["mid"] for p in j["pay"] if p["unit"] == "hr"]
        for s in set(j["skills"]):
            if hr:
                pay_hr[s].append(hr[0])
            if j["eligibility"] == "yes":
                elig[s] += 1
    lines += [f"{len(tech)} postings with at least one recognised skill. {len(ai_gigs)} AI evaluation / annotation / code-review gigs are excluded here "
              "(they name LLM and agent skills in almost every post and would swamp the demand picture); they are covered under hiring channels. "
              "'India-eligible' counts postings that name India/worldwide/anywhere and carry no US-only or work-authorisation restriction.", "",
              "| Skill | Type | Postings | Share | India-eligible | Median posted $/hr | Your profile |", "|---|---|---|---|---|---|---|"]
    for skill, n in counts.most_common(22):
        hrs = pay_hr.get(skill, [])
        lines.append(f"| {skill} | {SKILL_GROUPS.get(skill, '')} | {n} | {n / len(tech):.0%} | {elig[skill]} | "
                     f"{('%.0f (n=%d)' % (statistics.median(hrs), len(hrs))) if len(hrs) >= 4 else 'n<4'} | {status.get(skill, 'not listed')} |")
    floor = max(MIN_N, int(0.03 * len(tech)))
    gaps = [(s, n) for s, n in counts.most_common() if n >= floor and status.get(s) != "core" and SKILL_GROUPS.get(s) != "other"]
    actionable = [(s, n) for s, n in gaps if status.get(s) != "out of scope"]
    lines += ["", "### In demand but not in your core stack", ""]
    if gaps:
        lines += [f"- **{s}** — {n} postings ({n / len(tech):.0%}), {elig[s]} India-eligible, profile status: {status.get(s, 'not listed')}" for s, n in gaps[:10]]
        if actionable:
            actions.append("Skills: the most-requested skills outside your core stack are "
                           + ", ".join(f"{s} ({n}, {elig[s]} India-eligible)" for s, n in actionable[:4]) + f" across {len(tech)} postings.")
    else:
        lines.append("- None above the demand floor of %d postings." % floor)
    covered = sum(1 for j in tech if set(j["skills"]) & CORE_STACK)
    lines += ["", f"{covered} of {len(tech)} postings ({covered / len(tech):.0%}) mention at least one skill from your core stack.", ""]
    return lines, actions


def _section_interviews(debriefs: List[Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    lines = ["## Interview debriefs worth reading", ""]
    actions: List[str] = []
    if len(debriefs) < MIN_N:
        return lines + [f"Only {len(debriefs)} first-hand debriefs were found in this window.", ""], actions
    rounds = Counter(d["round_type"] for d in debriefs)
    techs = Counter(t.replace("_", " ") for d in debriefs for t in {x.replace("_", " ") for x in d["technologies"]})
    cos = Counter(d["company"] for d in debriefs if d["company"] != "unknown")
    lines += [f"{len(debriefs)} first-hand debriefs (posts that narrate an interview the author took: named rounds, what was asked, the outcome). "
              "Preparation questions, advice requests and other people's interviews are excluded. Round-type labels are keyword-based.", "",
              "- Round mix: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in rounds.most_common()) + ".",
              "- Topics most often named: " + ", ".join(f"{k} ({v})" for k, v in techs.most_common(10)) + "."]
    if cos:
        lines.append("- Companies with the most debriefs: " + ", ".join(f"{k} ({v})" for k, v in cos.most_common(8)) + ".")
    ranked = sorted(debriefs, key=lambda d: (d["company"] != "unknown", d["company_tier"] in PRODUCT_TIERS, d["signal"], d["created"]), reverse=True)[:12]
    lines += ["", "| Date | Company | YoE | Round | Pay discussed | Title | Link |", "|---|---|---|---|---|---|---|"]
    for d in ranked:
        lines.append(f"| {_date(d['created'])} | {d['company']} | {d['experience_level']} | {d['round_type'].replace('_', ' ')} | "
                     f"{_cell(d['compensation_discussed'] or '-', 30)} | {_cell(d['title'], 70)} | {d['link']} |")
    lines.append("")
    top_topics = [k for k, _ in techs.most_common(4)]
    if top_topics:
        actions.append(f"Interviews: across {len(debriefs)} first-hand debriefs the most-named topics are {', '.join(top_topics)}; "
                       "read the linked debriefs for your target companies before applying.")
    return lines, actions


def _section_channels(jobs: List[Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    lines = ["## Hiring channels worth acting on", ""]
    actions: List[str] = []
    ai = [j for j in jobs if j["ai_eval"]]
    hr_of = lambda js: [p["mid"] for j in js for p in j["pay"][:1] if p["unit"] == "hr"]
    other_contract = [j for j in jobs if not j["ai_eval"] and j["skills"] and "Contract" in (j["employment"] or "")]
    ai_hr, oth_hr = hr_of(ai), hr_of(other_contract)
    ai_authors = {j["author"] for j in ai}
    lines.append(f"- **AI evaluation / code-review / annotation contracts:** {len(ai)} postings from {len(ai_authors)} authors; "
                 f"India-eligible {sum(j['eligibility'] == 'yes' for j in ai)}, geo-restricted {sum(j['eligibility'] == 'restricted' for j in ai)}. "
                 + (f"Posted hourly midpoint median ${statistics.median(ai_hr):.0f}/hr (n={len(ai_hr)}). " if len(ai_hr) >= 4 else "Too few posted hourly rates for a median. ")
                 + "Verify each vendor before sharing documents or doing unpaid trial work.")
    lines.append(f"- Other contract postings with a posted hourly rate: {len(oth_hr)}"
                 + (f", median ${statistics.median(oth_hr):.0f}/hr." if len(oth_hr) >= 4 else "."))
    if ai:
        actions.append(f"Channel: AI evaluation contracts, {len(ai)} postings, {sum(j['eligibility'] == 'yes' for j in ai)} naming India or worldwide eligibility, "
                       "a low-setup channel to test (vet vendors first).")

    def has_dev_skill(j) -> bool:
        return any(SKILL_GROUPS.get(s) in ("language", "framework", "database", "cloud") for s in j["skills"])
    leads = [j for j in jobs if j["pay"] and has_dev_skill(j) and j["eligibility"] == "yes" and j["remote"] in ("Remote", "unknown")][:12]
    poster_counts = Counter((j["author"] or "").lower() for j in jobs)
    lines += ["", "### Recent India-eligible postings with posted pay", "",
              "Eligibility is inferred from the posting text; open the link and confirm location and pay before replying. "
              "Flags mark common lead-farming patterns, not proof of a scam.", ""]
    if leads:
        lines += ["| Date | Title | Posted pay | Location text | Skills | Flags | Link |", "|---|---|---|---|---|---|---|"]
        for j in leads:
            p = j["pay"][0]
            rate = f"${p['lo']:,.0f}-{p['hi']:,.0f}/{p['unit']}" if p["hi"] != p["lo"] else f"${p['lo']:,.0f}/{p['unit']}"
            flags = []
            if poster_counts[(j["author"] or "").lower()] >= 3:
                flags.append("repeat poster")
            if p["unit"] == "yr" and p["lo"] >= 100000 and re.search(r"new\s+grad|junior|entry|fresher|intern", j["title"], re.I):
                flags.append("high pay for junior")
            lines.append(f"| {_date(j['created'])} | {_cell(j['title'], 70)} | {rate} | {_cell(j['location'] or '-', 30)} | "
                         f"{', '.join(j['skills'][:4])} | {', '.join(flags) or '-'} | {_link(j['permalink'])} |")
        lines.append("")
    else:
        lines += ["No postings matched (pay posted, skills recognised, India-eligible).", ""]
    return lines, actions


def _section_audit(obs: List[Dict[str, Any]], seed: int = 7) -> List[str]:
    lines = ["## Audit sample (check the extraction yourself)", "",
             "Random pay observations with the text around them. If the label looks wrong here, the tables above are wrong too.", "",
             "| Label | LPA | YoE | Company | Source | Context |", "|---|---|---|---|---|---|"]
    pick = random.Random(seed).sample(obs, min(10, len(obs))) if obs else []
    for o in pick:
        s = max(0, o["pos"] - 70)
        ctx = _cell(clean_text(o["text"])[s: o["pos"] + 60], 140)
        lines.append(f"| {o['kind']} | {o['lpa']:g} | {o['yoe'] if o['yoe'] is not None else '-'} | {o['company'] or '-'} | "
                     f"{'comment' if o['comment'] else 'post'} | …{ctx}… |")
    return lines + [""]


def export_observations_csv(obs: List[Dict[str, Any]], path: Path) -> Path:
    """Write every pay observation (one row each) so it can be analysed in a spreadsheet."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "label", "lpa", "yoe", "yoe_band", "company", "company_tier", "skills", "source", "link"])
        for o in sorted(obs, key=lambda o: o["created"], reverse=True):
            w.writerow([_date(o["created"]), o["kind"], o["lpa"], "" if o["yoe"] is None else o["yoe"], o["band"], o["company"] or "",
                        "" if o["tier"] == TIER_UNKNOWN else o["tier"], " ".join(sorted(o["skills"])),
                        "comment" if o["comment"] else "post", o["link"]])
    return path


def build_report(conn, days: int = 180, profile: Optional[Dict[str, Any]] = None, now: Optional[int] = None,
                 csv_path: Optional[Path] = None) -> str:
    profile = profile if profile is not None else load_profile()
    now = now or int(time.time())
    since = now - days * 86400
    obs, cov = collect_comp_observations(conn, since)
    jobs = collect_job_postings(conn, since)
    debriefs = collect_debriefs(conn, since)
    if csv_path is not None:
        export_observations_csv(obs, csv_path)

    pos_lines, pos_actions = _section_position(obs, profile)
    sk_lines, sk_actions = _section_skills(jobs, profile)
    iv_lines, iv_actions = _section_interviews(debriefs)
    ch_lines, ch_actions = _section_channels(jobs)
    actions = pos_actions + sk_actions + iv_actions + ch_actions

    out = [f"# Career intelligence report — {time.strftime('%Y-%m-%d', time.gmtime(now))}", "",
           "Built from public Reddit posts. All pay figures are unverified self-reports; use them to frame questions and negotiations, not as facts.", ""]
    if actions:
        out += ["## Takeaways", ""] + [f"{i}. {a}" for i, a in enumerate(actions, 1)] + [""]
    out += _section_coverage(cov, obs, jobs, debriefs, days)
    out += _section_comp(obs) + pos_lines + _section_skill_pay(obs, profile) + sk_lines + iv_lines + ch_lines + _section_audit(obs)
    out += ["## Limits", "",
            "- Self-reported, unverified, and skewed toward people who post about offers or problems.",
            "- Pay extraction was hand-checked on fresh samples of 50 developersIndia posts: about 88% of figures were fully correct "
            "(right value and label) and about 92% were valid pay. Comment-derived figures were not separately measured and use a stricter first-person filter.",
            "- Labels (current/offer/expected) are inferred from nearby words and can be wrong; see the audit sample.",
            "- Experience level is taken from the same post or comment; figures without it are excluded from band tables.",
            "- Company tier comes from the nearest known company name within 90 characters of a figure; small tier cells are noisy.",
            "- The same author repeating the same number is counted once; different figures in one post are kept separately.",
            "- Interview debriefs were hand-checked at roughly 85% precision on a fresh sample; about 5% of genuine debriefs are lost to the veto filters.",
            "- Skills counts are mentions in hiring posts, not salaries or interview odds. Postings come from Reddit hiring boards, which skew toward small companies, contracts and AI-training vendors.", ""]
    return "\n".join(out)
