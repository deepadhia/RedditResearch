"""Compose the lead digest and the replies document from scored, tracked and enriched leads."""
from __future__ import annotations

import re
import time
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Set

from src.intelligence.lead_scoring import build_leads_digest
from src.intelligence.problem_leads import build_problem_section
from src.intelligence.reply_drafts import LABELS, categorize, draft_application, draft_problem, load_profile
from src.storage import lead_tracking

POST_ID_RX = re.compile(r"/comments/([a-z0-9]+)", re.I)


def parse_post_id(arg: str) -> str:
    """Accept a Reddit post id or URL, or a Hacker News item URL (stored as hn_<id>), and return the stored id."""
    m = POST_ID_RX.search(arg or "")
    if m:
        return m.group(1)
    hn = re.search(r"news\.ycombinator\.com/item\?id=(\d+)", arg or "")
    return f"hn_{hn.group(1)}" if hn else (arg or "").strip()


def _cell(text: str, n: int) -> str:
    return re.sub(r"\s+", " ", text or "").replace("|", "/").strip()[:n]


def followups_section(items: List[Dict[str, Any]]) -> List[str]:
    if not items:
        return []
    out = ["## Follow-ups due", "", "People you already contacted who need a nudge. One short follow-up is fine; after that, let it go.", "",
           "| Days | Status | Lead | What to do | Notes | Link |", "|---|---|---|---|---|---|"]
    for f in items:
        out.append(f"| {f['days']} | {f['status']} | {_cell(f['title'], 70)} | {f['action']} | {_cell(f['notes'], 50) or '-'} | {f['link']} |")
    return out + [""]


def funnel_section(f: Dict[str, Any]) -> List[str]:
    st = f["stages"]
    out = ["## Your outreach funnel", ""]
    if not st["contacted"]:
        return out + ["No outreach logged yet. After you reply to a lead, record it with "
                      "`python -m src.cli.main lead mark <post link or id> CONTACTED` so this digest can learn which kinds of leads answer.", ""]
    pct = lambda x: "n/a" if x is None else f"{x:.0%}"
    out += [f"Contacted {st['contacted']} -> replied {st['replied']} ({pct(f['reply_rate'])}) -> call {st['call']} -> proposal {st['proposal']} -> paid {st['paid']}.", ""]
    if f["by_tier"]:
        out += ["| Lead type | Contacted | Replied | Paid |", "|---|---|---|---|"]
        for key, d in sorted(f["by_tier"].items()):
            out.append(f"| {key.replace(':', ' / ')} | {d['contacted']} | {d['replied']} | {d['paid']} |")
        out.append("")
    if f["revenue"]:
        out += ["Recorded revenue: " + ", ".join(f"{v:,.0f} {k}" for k, v in f["revenue"].items()) + ".", ""]
    if st["contacted"] < 20:
        out += [f"Only {st['contacted']} contacts so far, so these rates say little; they become meaningful around 20.", ""]
    return out


def themes_section(problems: List[Dict[str, Any]], min_score: float = 6.5) -> List[str]:
    """Which kinds of problem keep recurring, by independent authors. Recurring pain is what is worth getting good at or packaging.

    Only top-ranked leads are counted: roughly two thirds of the lower-ranked problem leads are noise, and counting them
    would make the table describe the noise. The title is weighted double because it names the problem more reliably than a snippet.
    """
    groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    counted = [l for l in problems if l.get("score", min_score) >= min_score]
    for l in counted:
        groups[categorize(f"{l['title']} {l['title']} {l.get('snippet', '')}")].append(l)
    rows = sorted(((k, v) for k, v in groups.items() if k != "general"), key=lambda kv: -len(kv[1]))
    if not rows:
        return []
    out = ["## Recurring problems in this window", "",
           f"Counted over the {len(counted)} top-ranked problem leads (score {min_score:g}+), one per post. A theme with several independent authors is something to "
           "get fast at, template, or package as a fixed-scope service. Categories are keyword-based and rough. It is a prompt to test with real conversations, "
           "not proof of demand.", "",
           "| Problem type | Leads | Independent authors | Examples |", "|---|---|---|---|"]
    for k, v in rows:
        authors = {(l.get("author") or "").lower() for l in v}
        ex = "; ".join(_cell(l["title"], 48) for l in v[:2])
        out.append(f"| {LABELS[k]} | {len(v)} | {len(authors)} | {ex} |")
    return out + [""]


def _post(conn, post_id: str) -> Optional[Dict[str, Any]]:
    r = conn.execute("SELECT reddit_post_id AS id, title, body, subreddit, permalink FROM raw_posts WHERE reddit_post_id=?", (post_id,)).fetchone()
    return dict(r) if r else None


def replies_document(conn, hiring: List[Dict[str, Any]], problems: List[Dict[str, Any]], max_each: int = 10,
                     profile: Optional[Dict[str, Any]] = None, now: Optional[int] = None) -> str:
    """Drafts for the strongest hiring (A) and problem leads. Nothing is sent anywhere."""
    profile = profile if profile is not None else load_profile()
    date = time.strftime("%Y-%m-%d", time.gmtime(now or time.time()))
    out = [f"# Reply drafts — {date}", "",
           "Starting points, not finished messages. Edit them, fill the [brackets], and only send what you can stand behind.", "",
           "- **Problem leads:** post the *public reply* first. It helps them and shows you read the post. Send the DM after they respond, or if they invited DMs. "
           "Cold pitches in public threads tend to be ignored or removed.",
           "- **Hiring leads:** send the application message as a DM or as the post asks.",
           "- After replying, record it: `python -m src.cli.main lead mark <link or id> CONTACTED`.", ""]
    n = 0
    for l in [x for x in hiring if x["tier"] == "A"][:max_each]:
        p = _post(conn, l["id"])
        if not p:
            continue
        pay = f"{l['facts']['compensation']:g} {l['facts']['currency']}" if l.get("facts", {}).get("compensation") else None
        d = draft_application(p["title"], p["body"], l.get("overlap", []), pay, profile)
        out += _entry(l, p, d, "Hiring (A)")
        n += 1
    for l in problems[:max_each]:
        p = _post(conn, l["id"])
        if not p:
            continue
        d = draft_problem(p["title"], p["body"], profile)
        out += _entry(l, p, d, f"Problem ({l['tier']}) · {d['label']}")
        n += 1
    if not n:
        out.append("No leads to draft for.")
    return "\n".join(out)


def _entry(lead: Dict[str, Any], post: Dict[str, Any], d: Dict[str, str], kind: str) -> List[str]:
    link = f"https://reddit.com{post['permalink']}" if post.get("permalink") else ""
    out = [f"## {_cell(post['title'], 90)}", "", f"{kind} · r/{post['subreddit']} · id `{post['id']}` · {link}", ""]
    why = "; ".join(lead.get("reasons", []))
    if why:
        out += [f"Why it ranks: {why}", ""]
    flags = "; ".join(lead.get("flags", []))
    if flags:
        out += [f"Check first: {flags}", ""]
    if d["public_reply"]:
        out += ["**Public reply**", "", "```text", d["public_reply"], "```", ""]
    out += ["**DM / application**", "", "```text", d["dm"], "```", ""]
    return out


def compose(conn, hiring: List[Dict[str, Any]], problems: List[Dict[str, Any]], days: int, new_hiring: Set[str], new_problems: Set[str],
            show_all: bool = False, now: Optional[int] = None) -> Dict[str, Any]:
    """Apply tracking and enrichment to scored leads and build both documents. Returns text plus counts for the CLI."""
    now = now or int(time.time())
    statuses = lead_tracking.status_map(conn)
    hidden = Counter()

    def keep(lead: Dict[str, Any]) -> bool:
        if lead.get("solved"):
            hidden["solved"] += 1
            return False
        st = statuses.get(lead["id"], {}).get("status")
        if not show_all and st in lead_tracking.ACTIONED:
            hidden["actioned"] += 1
            return False
        return True

    hiring = [l for l in hiring if keep(l)]
    hiring_ids = {l["id"] for l in hiring}
    # a post that qualifies as an explicit hire should not appear again as a problem lead
    problems = [l for l in problems if l["id"] not in hiring_ids and keep(l)]
    # first replies win, so freshness matters: fresh leads move up, old ones are flagged as probably stale
    for l in hiring + problems:
        age = (now - (l.get("created") or now)) / 86400
        if age <= 2:
            l["score"] = round(l.get("score", 0) + 0.5, 1)
            l["reasons"] = list(l.get("reasons", [])) + ["fresh: replying early matters"]
        elif age > 21 and not any("days old" in f for f in l.get("flags", [])):  # score_leads may already have demoted it
            l["score"] = round(l.get("score", 0) - 1.0, 1)
            l["flags"] = list(l.get("flags", [])) + [f"{int(age)} days old: probably stale"]
    # enrichment changes scores (a live poster and no competing pitches move a lead up), so order again
    tier_order = {"A": 0, "B": 1, "NEED": 2}
    hiring.sort(key=lambda x: (tier_order.get(x["tier"], 9), -x.get("score", 0), -x["created"]))
    problems.sort(key=lambda x: (x["tier"] != "PROBLEM", -x.get("score", 0), -x["created"]))

    counts = Counter(l["tier"] for l in hiring)
    fu = lead_tracking.followups(conn, now)
    new_total = len([l for l in hiring if l["id"] in new_hiring]) + len([l for l in problems if l["id"] in new_problems])
    head = [f"# Lead digest — {time.strftime('%Y-%m-%d', time.gmtime(now))}", "",
            f"**Today:** {counts['A']} A and {counts['B']} B hiring leads, {sum(1 for l in problems if l['tier'] == 'PROBLEM')} PROBLEM and "
            f"{sum(1 for l in problems if l['tier'] == 'WATCH')} WATCH problem leads. {new_total} new since the last run, {len(fu)} follow-ups due."
            + (f" Hidden: {hidden['actioned']} you already actioned, {hidden['solved']} the poster says are solved." if hidden else ""), ""]
    body = followups_section(fu) + funnel_section(lead_tracking.funnel(conn))
    hiring_doc = build_leads_digest(hiring, days, now, new_hiring)
    # drop the generated H1 from the sub-documents; the composed digest has its own header
    hiring_doc = "\n".join(hiring_doc.split("\n")[2:])
    text = "\n".join(head + body) + "\n" + hiring_doc + "\n\n" + build_problem_section(problems, new_ids=new_problems) + "\n\n" + "\n".join(themes_section(problems))
    return {"digest": text, "replies": replies_document(conn, hiring, [l for l in problems if l["tier"] in ("PROBLEM", "WATCH")], now=now),
            "hiring": hiring, "problems": problems, "followups": fu, "hidden": dict(hidden), "new": new_total}
