"""Remote job / contract leads from Hacker News "Who is hiring?" posts, scored for this profile.

A post is only useful if someone in India can actually take it, so location is the first gate: an explicit worldwide /
India / APAC opening makes it eligible, a US/EU/UK/Canada-only remote role is dropped, and a bare "REMOTE" stays as
"check location". The same fit gates as Reddit hiring leads then apply (experience, role, stack, pay floor).

Tiers: A = eligible + your stack + fits; B = eligible but a fit miss, or location unstated; everything else is dropped.
"""
from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from src.adapters.hn_hiring import SUBREDDIT
from src.intelligence.extractors import extract_job_facts
from src.intelligence.lead_scoring import _ROLE_NOUN, _NON_DEV_ENGINEER, fit_misses, profile_fit, profile_stack

_SELF_AD = re.compile(r"^\s*(?:location\s*:|seeking\s+(?:work|freelance\w*|contract\w*))|\bwilling\s+to\s+relocate\s*:|\br[ée]sum[ée]\s*/\s*cv\s*:",
                      re.I | re.M)
_FILLED = re.compile(r"\b(?:has|have)\s+been\s+filled\b|\bno\s+longer\s+(?:hiring|open|accepting)\b|\bposition\s+(?:is\s+)?closed\b", re.I)
_REMOTE = re.compile(r"\bremote\b", re.I)
# "ONSITE (in person, not remote)", "ONSITE (part remote)", "ONSITE (hybrid: remote most of the week)" are not remote roles
_ONSITE = re.compile(r"\b(?:onsite|on-site|in[- ]office|in[- ]person)\b|\bnot\s+remote\b", re.I)
_REMOTE_OPTION = re.compile(r"\b(?:or|/|\+)\s*remote\b|\bremote\s*(?:ok|friendly|first|possible)\b|\b(?:fully|100%)\s+remote\b|^\s*remote\b", re.I)
_GLOBAL = re.compile(
    r"\b(?:worldwide|anywhere|global(?:ly)?|any\s+time\s*zones?|all\s+time\s*zones|india|apac|asia|ist|"
    r"emea\s*(?:or|/|\+|and)\s*apac|remote\s*\(\s*(?:global|worldwide|anywhere|international))\b", re.I)
_REGION = (r"(?:us|usa|u\.s\.?|united\s+states|canada|north\s+america|americas|amer|eu|eea|europe|emea|uk|latam|germany|cet|est|pst|et|pt|"
           r"brazil|mexico|argentina|spain|france|netherlands|poland|portugal|australia|new\s+zealand)")
_RESTRICT_HEADER = re.compile(
    rf"\bremote\s*[\(\-–,:/]?\s*{_REGION}\b|\b{_REGION}[\s-]*(?:only|remote|based)\b|\bremote\s+(?:in|within)\s+(?:the\s+)?{_REGION}\b|"
    rf"\b{_REGION}\s+(?:or\s+{_REGION}\s+)?time\s*zones?\b", re.I)
# "REMOTE (<anything that is not a global term or an employment word>)" names a place, usually not India
_REMOTE_PAREN = re.compile(r"\bremote\s*\(\s*([^)]{2,60})\)", re.I)
_PAREN_GENERIC = re.compile(r"^(?:full[- ]?time|part[- ]?time|contract\w*|optional|preferred|ok|flexible|async\w*|hybrid|first|friendly|\s|,|/)+$", re.I)
_RESTRICT_BODY = re.compile(
    r"\bauthori[sz]ed\s+to\s+work\s+in\s+the\s+(?:us|u\.s\.|united\s+states)|\bus\s+citizens?(?:hip)?\b|\bsecurity\s+clearance\b|"
    rf"\bmust\s+(?:be\s+)?(?:based|located|reside|live)\s+in\s+(?:the\s+)?{_REGION}\b|\b(?:us|u\.s\.)\s+time\s*zones?\b|"
    r"\boverlap\s+with\s+(?:us|est|pst|et|pt|cet)\b|\b(?:us|usa|eu|uk|canada)\s+only\b", re.I)


def eligibility(header: str, body: str) -> str:
    """'yes' (open worldwide / India), 'no' (restricted elsewhere) or 'unknown' (remote, region unstated)."""
    head = f"{header}\n{body[:500]}"
    if _GLOBAL.search(head) and not _RESTRICT_HEADER.search(header):
        return "yes"
    if _RESTRICT_HEADER.search(header) or _RESTRICT_BODY.search(body[:3000]):
        return "no"
    m = _REMOTE_PAREN.search(header)
    if m and not _GLOBAL.search(m.group(1)) and not _PAREN_GENERIC.match(m.group(1)):
        return "no"
    return "unknown"


def is_remote(header: str, body: str) -> bool:
    head = f"{header}\n{body[:300]}"
    if not _REMOTE.search(head):
        return False
    # an on-site role that mentions remote only as "not remote" or "part remote" does not count
    return not (_ONSITE.search(header) and not _REMOTE_OPTION.search(header))


def score_job(title: str, body: str, *, stack: Optional[set] = None, fit: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Tier one HN post: A, B or C, with reasons and flags like the Reddit lead scorer."""
    stack = stack if stack is not None else profile_stack()
    fit = fit if fit is not None else profile_fit()
    head = f"{title}\n{body[:300]}"
    reasons: List[str] = []
    flags: List[str] = []
    facts = extract_job_facts(title, body)
    overlap = sorted(set(facts["skills"]) & stack)

    def out(tier: str, why: Optional[str] = None) -> Dict[str, Any]:
        score = (3 if tier == "A" else 2 if tier == "B" else 0) + 0.5 * min(len(overlap), 4) + (1 if facts["compensation"] else 0)
        return {"tier": tier, "reasons": [why] if why else reasons, "flags": flags, "facts": facts, "overlap": overlap, "score": score}

    if _SELF_AD.search(body[:400]):
        return out("C", "a candidate's self-ad, not a job")
    if _FILLED.search(f"{title} {body[:300]}"):
        return out("C", "position filled")
    if not _ROLE_NOUN.search(head) or _NON_DEV_ENGINEER.search(title):
        return out("C", "no developer role named")
    if not is_remote(title, body):
        return out("C", "not remote")
    elig = eligibility(title, body)
    if elig == "no":
        return out("C", "remote only within US/EU/UK/Canada or needs work authorisation")
    if not overlap:
        return out("C", "no overlap with your stack")
    reasons.append("remote, open worldwide / India" if elig == "yes" else "remote")
    reasons.append("stack overlap: " + ", ".join(overlap[:4]))
    if facts["compensation"]:
        reasons.append(f"posted pay {facts['compensation']:g} {facts['currency']}")
    if elig == "unknown":
        flags.append("location not stated: check before applying")
    misses = fit_misses(title, {**facts, "remote_status": "Remote"}, fit, body)
    flags.extend(f"fit: {m}" for m in misses)
    return out("A" if elig == "yes" and not misses else "B")


def find_job_leads(conn, since_ts: int, now_ts: Optional[int] = None) -> List[Dict[str, Any]]:
    """Score stored HN hiring posts since `since_ts`; returns A and B leads, best first."""
    now_ts = now_ts or int(time.time())
    stack, fit = profile_stack(), profile_fit()
    rows = conn.execute(
        "SELECT reddit_post_id, author, title, body, created_utc, permalink, num_comments FROM raw_posts "
        "WHERE subreddit = ? AND created_utc >= ? AND COALESCE(is_ghost, 0) = 0", (SUBREDDIT, since_ts)).fetchall()
    leads = []
    for r in rows:
        res = score_job(r["title"], r["body"] or "", stack=stack, fit=fit)
        if res["tier"] == "C":
            continue
        age = (now_ts - int(r["created_utc"] or now_ts)) / 86400
        if age > 35:  # monthly threads: last month's posts are still often open, older ones rarely
            res["flags"] = res["flags"] + [f"{int(age)} days old"]
            res["score"] -= 1
        company = re.split(r"\s*[|(]\s*", r["title"] or "")[0][:60]
        leads.append({**res, "id": r["reddit_post_id"], "title": r["title"], "company": company, "sub": SUBREDDIT, "author": r["author"],
                      "created": r["created_utc"], "comments": r["num_comments"] or 0, "link": r["permalink"], "channel": "job"})
    leads.sort(key=lambda x: (x["tier"] != "A", -x["score"], -x["created"]))
    return leads
