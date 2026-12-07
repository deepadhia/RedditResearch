"""The daily queue: a short, mixed list of the best actions for today, each with a ready draft.

Built because the bottleneck was never finding leads but acting on them (0 outreach in the first weeks of this repo).
It pulls from every channel that measured as worth time on 2026-12-02/03 and caps the list to what fits the daily time
budget (`daily_minutes` in config/user_profile.json, about 6 minutes an action):

  warm     people you already know (`contact add`): the 2026-12-03 research found every credible developer income story got its
           first client through a relationship, so they come first in the rotation
  job      remote roles open to India: Hacker News "Who is hiring" A tier, then Reddit hiring A tier
  partner  agencies / consultants with clients who need a paid builder, and founders with customers who need a developer
  service  operators with a fixable problem that matches one of your fixed-price offers (config/offers.json)
  ai_eval  AI training / code-review contracts (fast cash; vet the vendor first)

Follow-ups due come first. A lead you have skipped on three earlier days is retired so the list stays fresh.
"""
from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from src.intelligence.job_leads import find_job_leads
from src.intelligence.lead_scoring import _ROLE_NOUN, score_leads
from src.intelligence.offers import AI_EVAL_CHECKLIST, is_ai_eval, load_offers, match_offer, offer_line
from src.intelligence.problem_leads import find_problem_leads
from src.intelligence.partner_leads import find_partner_leads
from src.intelligence.reply_drafts import draft_application, draft_partner, draft_problem, load_profile
from src.storage import lead_tracking, ledger, warm_network

MINUTES_PER_ACTION = 6
ROTATION = ("warm", "job", "partner", "service", "job", "warm", "ai_eval", "partner", "job", "service")
# Reddit's spam filters restrict accounts that send many similar messages; a few careful actions a day is the safe pace
DEFAULT_REDDIT_ACTIONS = 3
# the post says how to respond: follow that instead of a DM
_CONTACT_RULE = re.compile(
    r"\b(?:no\s+dms?|don'?t\s+dm|do\s+not\s+dm|no\s+private\s+messages|comment\s+below|reply\s+(?:here|below)|apply\s+(?:via|through|at|here|using)|"
    r"email\s+(?:me|us)\s+(?:at|with)|send\s+(?:your\s+)?(?:cv|resume|portfolio)\s+to|fill\s+(?:out\s+)?(?:the|this)\s+form)\b", re.I)
SAFETY_NOTE = ("Reddit safety: first messages carry no links (offer to share your GitHub instead); every message is edited to the post, never "
               "pasted twice; no more than a few Reddit actions a day; follow each post's own instructions (\"no DMs\", \"email us\").")


def is_reddit(lead_id: str) -> bool:
    """Reddit ids never contain "_"; Hacker News (hn_) and warm-contact (warm_) leads do not count toward the Reddit allowance."""
    return "_" not in lead_id


def _pay(facts: Dict[str, Any]) -> Optional[str]:
    return f"{facts['compensation']:g} {facts['currency']}" if facts.get("compensation") else None


def _hn_role(title: str) -> str:
    parts = [p.strip() for p in re.split(r"\s*\|\s*", title or "") if p.strip()]
    for p in parts[1:]:
        if _ROLE_NOUN.search(p):
            return p[:70]
    return parts[1][:70] if len(parts) > 1 else "engineering"


def gather(conn, now: int) -> Dict[str, List[Dict[str, Any]]]:
    """Candidates per channel, best first, with posts' bodies attached for drafting."""
    hn = [l for l in find_job_leads(conn, now - 45 * 86400, now_ts=now) if l["tier"] == "A"]
    hiring = score_leads(conn, now - 30 * 86400, now_ts=now)
    reddit = sorted(({**l, "channel": "job"} for l in hiring if l["tier"] == "A"), key=lambda x: (-x["score"], -x["created"]))
    # the two sources score on different scales, so alternate them instead of sorting one list
    jobs = [l for pair in zip(hn, reddit) for l in pair] + hn[len(reddit):] + reddit[len(hn):]
    ai = [{**l, "channel": "ai_eval"} for l in hiring if l["tier"] == "B" and is_ai_eval(l)]
    offers = load_offers()
    service = []
    for l in find_problem_leads(conn, now - 21 * 86400):
        if l["tier"] != "PROBLEM":
            continue
        body = _body(conn, l["id"])
        offer = match_offer(l["title"], body, offers)
        if offer:
            service.append({**l, "channel": "service", "offer": offer})
    partner = find_partner_leads(conn, now - 30 * 86400, now_ts=now)
    warm = [{"id": c["id"], "channel": "warm", "title": c["name"] + (f" ({c['org']})" if c["org"] else ""), "sub": warm_network.SUBREDDIT,
             "created": c["added_at"], "link": c["reach"], "contact": c, "flags": [],
             "reasons": [x for x in (c["relation"], c["note"]) if x]}
            for c in warm_network.contacts(conn) if not c.get("status")]
    return {"warm": warm, "job": jobs, "partner": partner, "service": service, "ai_eval": ai}


def _body(conn, lead_id: str) -> str:
    row = conn.execute("SELECT body FROM raw_posts WHERE reddit_post_id=?", (lead_id,)).fetchone()
    return (row[0] if row else "") or ""


def build(conn, now: Optional[int] = None, minutes: Optional[int] = None, max_skips: int = 3, check_live: bool = True,
          fetch=None) -> Dict[str, Any]:
    """Pick today's actions. Returns {'followups', 'items', 'day', 'slots', 'pool', 'removed'} (pool = candidates left per channel).

    With `check_live`, Reddit candidates are re-checked against the archive's second crawl and removed/deleted ones are
    dropped (see liveness.py); `fetch` replaces the network call in tests.
    """
    from src.intelligence import liveness

    now = now or int(time.time())
    profile = load_profile()
    minutes = minutes or int(profile.get("daily_minutes", 30))
    slots = max(1, minutes // MINUTES_PER_ACTION)
    reddit_cap = int(profile.get("reddit_actions_per_day", DEFAULT_REDDIT_ACTIONS))
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    lead_tracking.ensure_tables(conn)
    ledger.ensure_tables(conn)
    statuses = lead_tracking.status_map(conn)
    skipped = ledger.times_shown(conn, day)
    fu = lead_tracking.followups(conn, now)[: max(1, slots // 2)]
    taken = {f["id"] for f in fu}

    pools = gather(conn, now)
    for ch in ROTATION:  # a channel with nothing to offer is simply skipped
        pools.setdefault(ch, [])
    for ch, pool in pools.items():
        pools[ch] = [l for l in pool if l["id"] not in taken and statuses.get(l["id"], {}).get("status") not in lead_tracking.ACTIONED
                     and skipped.get(l["id"], 0) < max_skips and not l.get("solved")]
    removed = 0
    if check_live:
        # only the front of each pool can reach today's list, so only those are checked (one batched request)
        front = [l["id"] for p in pools.values() for l in p[:25]]
        status = liveness.check(conn, front, now, **({"fetch": fetch} if fetch else {}))
        for ch, pool in pools.items():
            kept = []
            for l in pool:
                st = status.get(l["id"])
                if st in ("removed", "deleted"):
                    removed += 1
                    continue
                if st == "unverified":
                    l["flags"] = list(l.get("flags", [])) + ["too new to confirm it is still up: open it before replying"]
                elif st == "unknown":
                    l["flags"] = list(l.get("flags", [])) + ["could not check whether it is still up"]
                kept.append(l)
            pools[ch] = kept
    restricted = liveness.restricted_subreddits(conn)
    items: List[Dict[str, Any]] = []
    seen = set(taken)
    budget = slots - len(fu)
    reddit_used = sum(1 for f in fu if is_reddit(f["id"]))
    while budget > 0 and any(pools.values()):
        progressed = False
        for ch in ROTATION:
            if budget <= 0:
                break
            pool = pools[ch]
            pool[:] = [l for l in pool if l["id"] not in seen]
            # once today's Reddit allowance is used, only Hacker News leads can be taken; Reddit ones stay in reserve
            pick = next((i for i, l in enumerate(pool) if reddit_used < reddit_cap or not is_reddit(l["id"])), None)
            if pick is not None:
                lead = pool.pop(pick)
                seen.add(lead["id"])
                if is_reddit(lead["id"]):
                    reddit_used += 1
                items.append(lead)
                budget -= 1
                progressed = True
        if not progressed:
            break
    for it in items:
        body = _body(conn, it["id"])
        m = _CONTACT_RULE.search(body)
        if m:
            it["flags"] = list(it.get("flags", [])) + [f"the post says \"{m.group(0)}\": respond the way it asks"]
        sub = (it.get("sub") or "").lower()
        if sub in restricted:
            it["flags"] = list(it.get("flags", [])) + [f"r/{it['sub']} auto-removes comments from new or low-karma accounts"]
        it["draft"] = draft_for(conn, it, profile)
    return {"followups": fu, "items": items, "day": day, "slots": slots, "minutes": minutes, "removed": removed,
            "reddit_cap": reddit_cap, "pool": {ch: len(p) for ch, p in pools.items()},
            "warm_total": len(warm_network.contacts(conn))}


def draft_for(conn, lead: Dict[str, Any], profile: Dict[str, Any]) -> Dict[str, str]:
    if lead["channel"] == "warm":
        return warm_network.draft_warm(lead["contact"], profile)
    body = _body(conn, lead["id"])
    if lead["channel"] == "partner":
        return draft_partner(lead["title"], body, lead["tier"], profile)
    if lead["channel"] == "service":
        d = draft_problem(lead["title"], body, profile)
        d["dm"] = d["dm"].replace(" If it helps I can look", f" {offer_line(lead['offer'])} If it helps I can look")
        return d
    if lead["id"].startswith("hn_"):
        d = draft_application(lead["title"], body, lead.get("overlap", []), _pay(lead.get("facts", {})), profile,
                              company=lead.get("company"), role=_hn_role(lead["title"]))
    else:
        d = draft_application(lead["title"], body, lead.get("overlap", []), _pay(lead.get("facts", {})), profile)
        # Reddit's filters treat links in a first DM from a small account as spam
        d["dm"] = d["dm"].replace("[GitHub / portfolio link]", "Happy to share my GitHub and past work if useful.")
    if lead["channel"] == "ai_eval":
        d["checklist"] = AI_EVAL_CHECKLIST
    return d


_LABEL = {"warm": "Someone you know", "job": "Remote job / contract", "partner": "Agency / founder needs a builder",
          "service": "Service offer", "ai_eval": "AI-eval / code-review gig"}
_HOW = {"warm": "Message them the way you normally talk (WhatsApp, LinkedIn, email). Rewrite the draft in your own words; never paste the "
                "same text to two people. You are asking about a problem, not selling.",
        "partner": "Reply the way the post asks (DM or comment). Agree a small paid first project before building anything.",
        "job": "Apply where the post says (email or link in the post); paste the message below and adjust the bracketed parts.",
        "service": "Post the public reply in the thread first (no pitch). If they answer, send the DM.",
        "ai_eval": "Vet the vendor with the checklist, then apply with the message below."}


def render(q: Dict[str, Any], scoreboard: List[str]) -> str:
    """Markdown for reports/today_<date>.md."""
    out = [f"# Today — {q['day']}", "",
           f"{len(q['followups']) + len(q['items'])} actions for about {q['minutes']} minutes. Do them in order, log each one, then log your time.",
           "", f"> {SAFETY_NOTE} Today's Reddit allowance: {q.get('reddit_cap', DEFAULT_REDDIT_ACTIONS)}."
           + (f" {q['removed']} leads were dropped because Reddit has since removed or deleted them." if q.get("removed") else ""), ""]
    out += scoreboard
    if not q.get("warm_total"):
        out += ["## Add people you know", "",
                "Your warm list is empty, and it is the channel most likely to land a first client. Add 20 people who own or work at a "
                "business with a manual, repetitive process (past colleagues and managers, friends' and family businesses, past clients):", "",
                "```text", 'python -m src.cli.main contact add "Name" --relation "ex-colleague" --org "Company" --reach "WhatsApp" --note "runs ops"',
                "python -m src.cli.main contact import contacts.csv   # columns: name, relation, org, reach, note", "```", ""]
    if q["followups"]:
        out += ["## Follow-ups first", ""]
        for f in q["followups"]:
            out += [f"- **{f['title'][:90]}** ({f['status']}, {f['days']} days) — {f['action']}  ", f"  {f['link']}", ""]
    for n, it in enumerate(q["items"], 1):
        d = it["draft"]
        when = time.strftime("%Y-%m-%d", time.gmtime(it["created"]))
        warm = it["channel"] == "warm"
        out += [f"## {n}. {_LABEL[it['channel']]}: {it['title'][:110]}", "",
                f"- **{'Reach' if warm else 'Link'}:** {it['link'] or '-'}", f"- **{'Added' if warm else 'Posted'}:** {when}",
                f"- **Why:** {'; '.join(it.get('reasons', []))[:220] or '-'}",
                f"- **Watch out:** {'; '.join(it.get('flags', []))[:220] or '-'}"]
        if it["channel"] == "service":
            o = it["offer"]
            out.append(f"- **Your offer:** {o['name']} (${o['price_usd'][0]:,}–${o['price_usd'][1]:,}, {o['days']})")
        out += ["", _HOW[it["channel"]], ""]
        if d.get("checklist"):
            out += [f"> {d['checklist']}", ""]
        if d.get("public_reply"):
            out += ["**Public reply:**", "", "```text", d["public_reply"], "```", ""]
        out += ["**Message:**" if not d.get("public_reply") else "**DM (after they reply):**", "", "```text", d["dm"], "```", "",
                f"After sending: `python -m src.cli.main lead mark {it['id']} CONTACTED`", ""]
    if not q["items"] and not q["followups"]:
        out += ["Nothing new worth your time today. Run `python -m src.cli.main today --fetch` to pull fresh posts.", ""]
    left = ", ".join(f"{v} {k}" for k, v in q["pool"].items())
    out += ["---", "", f"More in reserve: {left}. Skip a lead three days running and it is retired; reject it now with "
            "`python -m src.cli.main lead mark <id> REJECTED`.", "",
            "When done: `python -m src.cli.main log time 0.5 --channel job` (hours, and the channel you spent them on). "
            "Got paid? `python -m src.cli.main log income 25000 --currency INR --lead <id>`."]
    return "\n".join(out)
