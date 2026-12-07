"""Problem leads: real operators describing a concrete problem a developer could fix and be paid for.

Unlike lead_scoring (explicit "I'm hiring" posts), these people never ask to hire. They describe a
manual process, a broken integration or a recurring cost. The method is strict because the pain
subreddits are mostly sellers, vendors "researching" demand, practitioners and consumers asking for
free help. Measured by hand on 60 first-person problem posts: only about 2-5% were genuine.

Authenticity checks (the Reddit equivalent of ghost postings is astroturf and demand-fishing):
  * near-duplicate stories from different authors (a vendor seeding the same pitch),
  * authors who post many times in these subreddits (engagement bait, promoters),
  * researcher / vendor / practitioner / consumer voice instead of an operator.
Nothing here proves willingness to pay; it ranks who is worth a considered, helpful first message.
"""
from __future__ import annotations

import re
import time
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence

from src.intelligence.lead_enrichment import thread_cell
from src.intelligence.lead_scoring import (
    LIVE_POST_SQL_CLAUSE,
    NEED_SUBS,
    _PROMO_OPENING,
    _SELLER,
    _SHADY,
    is_stale_zero_engagement,
)

# Trades subreddits (plumbing, hvac, contractor) were dropped: they are DIY and consumer questions, mostly not software problems.
PROBLEM_SUBS = tuple(sorted(set(NEED_SUBS) | {"realestate", "leadgeneration"}))

_OPERATOR = re.compile(
    r"(\b(?:i|we)\s+(?:run|own|manage|operate|started|have)\s+(?:a|an|my|our)?\s*(?:small\s+|local\s+|family\s+)?(?:\w+\s+){0,3}"
    r"(?:business|company|store|shop|restaurant|clinic|firm|warehouse|brand|practice|team|salon|studio|facility)\b|"
    r"\b(?:my|our)\s+(?:business|company|store|shop|restaurant|clinic|firm|warehouse|brand|practice|salon|facility|operations?|ops|team|customers|orders|inventory)\b|"
    r"\bour\s+(?:\d+|\w+)\s+(?:employees|staff|people|locations|stores)\b|\bwe\s+(?:ship|sell|process|handle|deal\s+with)\b|"
    # employees describe their company's problem without owning it: "finance for a games studio", "I work in ops at ..."
    r"\b(?:my|our)\s+(?:employees|contractors|suppliers|vendors|staff|payroll|invoices|books|accountant|bookkeeper|shipments|subscribers|stock)\b|"
    r"\b(?:finance|ops|operations|accounting|payroll|admin|logistics|hr)\s+(?:for|at)\s+(?:a|an|our|the)\b|"
    r"\bi\s+(?:work|am|handle|manage)\s+(?:in|on|as|the)\s+(?:the\s+)?(?:finance|operations|ops|accounting|payroll|logistics|hr|admin)\b|"
    r"\babout\s+\d+\s+(?:contractors|employees|staff|suppliers|vendors)\b)", re.I)
_DEV_VOICE = re.compile(
    r"(\b(?:i'?m|i\s+am|we'?re|we\s+are)\s+(?:a\s+|an\s+)?(?:\w+\s+){0,5}(?:developers?|engineers?|freelancers?|agency|consultants?|founder\s+of|building)\b|"
    r"\bmy\s+clients?\b|\bour\s+clients?\b|\bfor\s+my\s+clients?\b|\bi\s+(?:build|built|make|made|offer|provide|sell)\b|\bwe\s+(?:build|built|offer|provide)\b|"
    r"\bi\s+run\s+an?\s+(?:\w+\s+)?(?:dev|agency|studio)\b|\bmy\s+(?:agency|saas|startup|product|tool)\b)", re.I)
# more vendor/practitioner voices: SaaS founders describing their own product, agency owners, "services business" pilots
_VENDOR_VOICE = re.compile(
    r"(\b(?:b2b\s+)?saas\s+(?:company|business|startup|founder)\b|\bi\s+run\s+an?\s+(?:b2b\s+)?saas\b|\bagency\s+owners?\b|\bwe\s+digiti[sz]e\b|"
    r"\bmy\s+(?:ai\s+)?(?:startup|saas|app|platform)\b|\bour\s+(?:saas|platform|product)\b|\bpaid\s+pilot\b|\bour\s+(?:clients|customers)['’]?\s+data\b|"
    r"\bour\s+team\s+(?:built|has\s+built|is\s+building|developed)\b|\bwhat\s+we\s+(?:learned|built)\b|\bwe\s+(?:learned|built|are\s+building)\b)", re.I)
_CELEBRATION = re.compile(r"\b(?:first\s+(?:paying\s+)?customer|just\s+launched|we\s+launched|hit\s+\$?\d+k?\s*mrr|finally\s+got|productive\s+procrastination|"
                          # "My brand name checker got 3,492 checks since I posted it here" (2026-12-02)
                          r"since\s+i\s+(?:posted|launched|shared|showed)|i\s+(?:showed|shared|launched|posted)\s+my\s+\w+)\b", re.I)
_TOOL_COMPARISON = re.compile(r"\balternatives?\s+(?:to|for)?\b|\b(?:vs\.?|versus)\b.*\b(?:pricing|plan|tier)s?\b|\bpricing\s+rabbit\s+hole\b|\bbill\s+sent\s+me\b", re.I)
_BUILDER_EVAL = re.compile(
    r"\bevaluating\s+(?:\w+\s+){0,3}(?:builders?|tools?|platforms?)\s+like\b|\bprompt-?built\s+app\b|"
    r"\btransitioned\b[^.\n]{0,60}\bonto\s+(?:a\s+)?(?:prompt-?built\s+app|base44|softr|retool|glide|bubble)\b",
    re.I,
)
# legal / tax / personal / venting topics are not something a developer fixes; two hits (or one in the title) rule a post out
_NON_TECH_TOPIC = re.compile(
    r"\b(?:tax(?:es)?|llc|lawyer|attorney|legal|lease|landlord|visa|loan|insurance|health|anxious|anxiety|overwhelm\w*|venting|vent|depress\w*|divorce|police|"
    r"shoplift\w*|stolen|refund|lawsuit|bankrupt\w*|irs|vat|trademark|incorporat\w+|permits?|licen[sc]e|retire\w*|burn(?:ed|t)?\s*out|marketing|customers?\s+acquisition|"
    r"social\s+media|cold\s+(?:email|call)\w*|sales\s+funnel|hire\s+(?:a\s+)?(?:employee|staff)|line\s+of\s+credit|financing|lenders?|investors?|"
    # ad buying and SEO are growth problems, not something a developer fixes ("~$100/day ad spend ... Meta ads", 2026-12-02)
    r"ad\s+spend|(?:meta|facebook|fb|google|tiktok|instagram)\s+ads|seo|conversion\s+rate|roas)\b", re.I)
# named tools / concrete workflow objects: real operators describe their stack, venters and researchers rarely do
_TOOL_STACK = re.compile(
    r"\b(?:shopify|quickbooks|xero|zapier|airtable|google\s+sheets|excel|stripe|paypal|wise|royal\s+mail|hubspot|salesforce|notion|slack|whatsapp|klaviyo|appstle|"
    r"woocommerce|squarespace|wix|gmail|outlook|shipstation|netsuite|odoo|zoho|bank\s+portal|wire\s+transfers?|payroll|api|csv|erp|pos|3pl|warehouse\s+management)\b", re.I)
# platform-account support problems (flagged, suspended, banned) are fixed by the platform, not by a developer
_PLATFORM_SUPPORT = re.compile(r"\b(?:flagged|suspended|banned|deactivated|account\s+(?:locked|disabled|restricted)|chargebacks?|disputes?)\b", re.I)
_RESEARCH = re.compile(
    r"(\b(?:i'?m|i\s+am|we'?re)\s+(?:currently\s+)?(?:researching|doing\s+(?:some\s+)?research|validating|exploring\s+(?:an?\s+)?(?:idea|opportunit\w+)|"
    r"trying\s+to\s+understand|looking\s+into\s+how)\b|\bnot\s+pitching\b|\bbefore\s+(?:i\s+)?(?:build|building|we\s+build)\b|\bwould\s+love\s+to\s+hear\s+from\b|"
    r"\bwhat'?s\s+(?:one|the\s+one)\s+(?:task|thing|business)\b|\bwhat\s+is\s+the\s+(?:biggest|most)\s+(?:challenge|frustrating)\b|\bsurvey\b|\bhonest\s+feedback\b|"
    r"\bi'?ll\s+start\b|\bwhat\s+would\s+you\s+(?:actually\s+)?pay\b|\bbeen\s+thinking\s+about\b|\bi'?m\s+curious\b|\bcurious\s+(?:how|what|if)\b|"
    r"\basked\s+me\s+to\s+research\b|\b(?:saas|software|business|product|startup)\s+ideas?\b)", re.I)
# content marketing and story posts: a guide, a lesson or a narrative written for an audience, not a problem the poster has now
_CONTENT_TITLE = re.compile(
    r"(^\s*the\s+(?:\w+\s+){0,4}(?:pattern|playbook|framework|guide|lesson|mistake|secret)s?\b|"
    r"^\s*(?:the\s+)?(?:simplest|easiest|best|fastest|cheapest)\s+way\s+to\b|^\s*\d+\s+(?:lessons|things|ways|mistakes|tips|signs)\b|"
    r"\bhow\s+(?:i|we)\s+(?:saved|cut|built|grew|scaled|reduced|automated)\b|\bchanged\s+how\s+i\s+(?:think|see)\b|\bwhat\s+i\s+learned\b)", re.I)
_CONTENT_BODY = re.compile(
    r"\bat\s+my\s+previous\s+(?:company|job|startup)\b|\bmost\s+(?:b2b\s+)?(?:saas\s+)?(?:teams|companies|founders)\s+(?:get|have|face|struggle|hit)\b|"
    r"\bhere'?s\s+(?:what|how)\s+(?:i|we|it|you)\b|\blessons?\s+(?:i|we)\s+learned\b", re.I)
_VENT = re.compile(r"\b(?:more\s+of\s+a\s+vent|(?:mainly|just)\s+(?:here\s+)?(?:to\s+)?vent|need\s+to\s+vent|venting|rant)\b", re.I)
# offering to share or resell a subscription, or shopping for a processor on fees: not work for a developer
_OFFER_OR_PRICE_SHOPPING = re.compile(
    r"\bcost[\s-]*shar\w+|\bsplit\s+(?:the\s+)?(?:annual\s+|monthly\s+)?cost\b|\blooking\s+for\s+\d+\s+(?:other\s+)?people\s+to\s+(?:split|share)\b|"
    r"\b(?:lowest|cheapest)\s+(?:fees|rates|prices?)\b", re.I)
_CONSUMER = re.compile(r"\b(?:free\s+plan|can'?t\s+afford|hobby|passion\s+project|homework|school\s+project|my\s+kids?|for\s+fun|personal\s+project|i'?m\s+a\s+student)\b", re.I)
_QUANTIFIED = re.compile(
    r"(\b\d+\s*(?:\+\s*)?(?:hours?|hrs?)\s*(?:a|per|every|each)\s*(?:week|day|month)\b|\b\d[\d,]*\s*(?:\+\s*)?(?:orders?|invoices?|employees|customers|clients|tickets|leads|shipments|"
    r"sku'?s?|products|locations|trucks|invoices|appointments)\b(?:\s*(?:a|per)\s*(?:day|week|month))?|\$\s?\d[\d,]*(?:\.\d+)?\s*(?:k|/|per|a)?|\b\d+%\s+of\s+(?:our|my)\b)", re.I)
_WORKAROUND = re.compile(r"\b(?:manual(?:ly)?|spreadsheets?|excel|google\s+sheets|copy[\s-]*past\w*|re-?typ\w+|by\s+hand|whatsapp\s+groups?|email\s+back\s+and\s+forth|pen\s+and\s+paper)\b", re.I)
_FAILURE = re.compile(r"\b(?:keeps?\s+(?:breaking|failing)|breaks?|broken|fails?|failing|errors?|doesn'?t\s+(?:sync|work|match)|out\s+of\s+sync|duplicates?|mismatch\w*|slips?\s+through)\b", re.I)
_FIX_AREA = re.compile(
    r"\b(?:integrat\w+|sync\w*|automat(?:e|es|ing|ion)|invoic\w+|inventory|reconcil\w+|reports?|reporting|dashboards?|api|webhooks?|portal|crm|scrap\w+|import|export|csv|"
    r"workflow|booking|scheduling|quotes?|order\s+management|stripe|payments?|checkout|data\s+entry|tracking|notifications?|alerts?|erp|shopify\s+app|plugin)\b", re.I)
_ASK = re.compile(
    r"\b(?:is\s+there\s+(?:a|an|any)|any(?:one)?\s+(?:know|recommend|have|use)|what(?:'s|\s+is)\s+(?:the\s+)?best|how\s+(?:do|are)\s+you\s+(?:handl|manag|deal)\w*|"
    r"looking\s+for\s+(?:a\s+)?(?:tool|software|solution|app|way|someone|help)|need\s+(?:a\s+)?(?:tool|software|solution|way|someone|help)|any\s+(?:tool|software|app|solution)s?|"
    r"how\s+(?:can|do|should)\s+(?:i|we)|what\s+(?:are\s+)?(?:my|our)\s+options|is\s+it\s+worth)\b", re.I)
_SPEND = re.compile(
    r"(\b(?:we|i)\s+(?:currently\s+)?(?:pay|paying|spend|spending|use|using)\b[^.\n]{0,80}\$|\b(?:budget|willing\s+to\s+pay|would\s+pay|happy\s+to\s+pay|ready\s+to\s+pay)\b|"
    r"\$\s?\d[\d,]*\s*(?:/|per)\s*(?:month|mo|year|yr)\b|\bpaying\s+(?:someone|a\s+freelancer|an\s+agency)\b|\bquoted\s+\$)", re.I)
_URGENT = re.compile(
    r"\b(?:urgent(?:ly)?|asap|business[- ]critical|production\s+(?:app|site|system)|(?:has|have)\s+been\s+(?:down|unavailable)|is\s+down|outage|"
    r"can'?t\s+(?:ship|invoice|take\s+orders|process\s+orders)|deadline|going\s+live|launch(?:ing)?\s+(?:next|in)\b|before\s+q[1-4])\b", re.I)
_ENGAGEMENT_BAIT = re.compile(r"^(?:what|which|who|how\s+many|do\s+you|anyone\s+else)\b.*\?\s*$|\bwhat'?s\s+one\b|\bunpopular\s+opinion\b", re.I)
_STOP = frozenset("the a an and or of to in for on with my our we i is are was be it this that at as by from but have has had not so if you your they their what how all can more most do does just very about into than then them there here out up".split())


def _words(text: str, n: int = 700) -> set:
    return {w for w in re.findall(r"[a-z]{3,}", (text or "").lower()[:n]) if w not in _STOP}


def duplicate_stories(rows: Sequence[Dict[str, Any]], threshold: float = 0.33) -> Dict[str, str]:
    """Map post id -> id of another author's near-identical story (vendors seeding one pitch under many accounts).

    Two posts by different authors count as the same story when their word sets overlap strongly, or when they
    overlap moderately AND share at least two rare words (a made-up product name such as "anvita" appearing in
    both is a far stronger signal than any amount of shared everyday vocabulary).
    """
    sigs = {r["id"]: _words(f"{r['title']} {r['body']}") for r in rows}
    by_word: Dict[str, List[str]] = defaultdict(list)
    for pid, ws in sigs.items():
        for w in ws:
            by_word[w].append(pid)
    author = {r["id"]: (r["author"] or "").lower() for r in rows}
    out: Dict[str, str] = {}
    for pid, ws in sigs.items():
        if len(ws) < 12 or not author[pid]:
            continue
        counts: Counter = Counter()
        rare_shared: Counter = Counter()
        for w in ws:
            posts = by_word[w]
            if len(posts) <= 40:  # very common words carry no signal
                counts.update(posts)
            if 2 <= len(posts) <= 3 and len(w) >= 5:
                rare_shared.update(posts)
        for other, _ in counts.most_common(10):
            if other == pid or author[other] == author[pid]:
                continue
            # `counts` only ranks candidates; the similarity itself must use every word, common ones included
            union = len(ws | sigs[other])
            jac = len(ws & sigs[other]) / union if union else 0.0
            if jac >= threshold or (jac >= 0.2 and rare_shared[other] >= 2):
                out[pid] = other
                break
    return out


def merge_crossposts(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One row per (author, title): the same post in two subreddits is one lead. Keeps the copy with the most comments and
    records the other subreddits in `crossposted` (the 2026-11-30 digest listed a Cratejoy fee post twice)."""
    groups: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        author = (r.get("author") or "").lower()
        anon = author in ("", "[deleted]", "automoderator")
        groups[r["id"] if anon else (author, re.sub(r"\W+", "", (r.get("title") or "").lower())[:40])].append(r)
    out = []
    for group in groups.values():
        keep = max(group, key=lambda r: r.get("num_comments") or 0)
        keep["crossposted"] = sorted({g["subreddit"] for g in group if g is not keep and g["subreddit"] != keep["subreddit"]})
        out.append(keep)
    return out


def score_problem(title: str, body: str, *, comments: int = 0, author_posts: int = 1, duplicate_of: Optional[str] = None,
                  subreddit: str = "") -> Dict[str, Any]:
    """Score one post as a problem lead. Returns tier PROBLEM / WATCH / C with reasons, flags and a numeric score."""
    title, body = (title or "").replace("’", "'"), (body or "").replace("’", "'")
    head, full = f"{title}\n{body[:400]}", f"{title}\n{body[:2500]}"
    reasons: List[str] = []
    flags: List[str] = []

    def out(tier: str, score: float = 0.0, why: Optional[str] = None) -> Dict[str, Any]:
        return {"tier": tier, "score": round(score, 1), "reasons": ([why] if why else reasons), "flags": flags}

    if _SELLER.search(head) or _PROMO_OPENING.search(head):
        return out("C", 0, "seller / promotion")
    if _SHADY.search(full):
        return out("C", 0, "adult/gambling/peptide-type request")
    if _DEV_VOICE.search(head) or _VENDOR_VOICE.search(head) or _VENDOR_VOICE.search(body[:700]):
        return out("C", 0, "poster is a developer/agency/vendor, not a buyer")
    if _CELEBRATION.search(head):
        return out("C", 0, "a launch/milestone post, not a problem")
    if _TOOL_COMPARISON.search(title) or _BUILDER_EVAL.search(full):
        return out("C", 0, "comparing existing SaaS tools, not asking for custom work")
    if _PLATFORM_SUPPORT.search(head):
        return out("C", 0, "a platform account/support problem, fixed by the platform")
    if _RESEARCH.search(head) or _RESEARCH.search(body[:600]):
        return out("C", 0, "researching or validating demand rather than describing their own problem")
    if _CONSUMER.search(full):
        return out("C", 0, "hobby / consumer / free-tier support request")
    if _CONTENT_TITLE.search(title) or _CONTENT_BODY.search(body[:600]):
        return out("C", 0, "a guide, lesson or story written for an audience, not a current problem")
    if _VENT.search(head):
        return out("C", 0, "venting, not asking for a fix")
    if _OFFER_OR_PRICE_SHOPPING.search(full):
        return out("C", 0, "sharing a subscription or shopping for a vendor on price")
    if duplicate_of:
        return out("C", 0, "near-duplicate of another author's post (likely seeded demand)")
    if author_posts >= 6:
        return out("C", 0, "author posts heavily in these subreddits (promoter or engagement bait)")
    if _ENGAGEMENT_BAIT.search(title) and not _OPERATOR.search(body[:500]):
        return out("C", 0, "generic engagement question")
    if _NON_TECH_TOPIC.search(title) or len(_NON_TECH_TOPIC.findall(full)) >= 2:
        return out("C", 0, "legal / tax / personal / marketing topic, not a developer-fixable problem")

    score = 0.0
    tools = {t.lower() for t in _TOOL_STACK.findall(full)}
    if len(tools) >= 2:
        score += 2
        reasons.append("names its tool stack: " + ", ".join(sorted(tools)[:4]))
    elif tools:
        score += 1
    operator = bool(_OPERATOR.search(full))
    if operator:
        score += 2
        reasons.append("speaks as the operator of a business")
    quantified = _QUANTIFIED.findall(full)
    if quantified:
        score += 2
        reasons.append("quantified: " + ", ".join(sorted({re.sub(r'\s+', ' ', q if isinstance(q, str) else q[0]).strip() for q in quantified}))[:60])
    workaround = bool(_WORKAROUND.search(full))
    failure = bool(_FAILURE.search(full))
    if workaround:
        score += 1
        reasons.append("describes a manual workaround")
    if failure:
        score += 1
        reasons.append("something keeps failing")
    fix = _FIX_AREA.findall(full)
    if fix:
        score += 2
        reasons.append("fixable area: " + ", ".join(sorted({f.lower() for f in fix})[:4]))
    if _ASK.search(full):
        score += 1
        reasons.append("asks for a tool, method or someone")
    if _SPEND.search(full):
        score += 2
        reasons.append("mentions spend or budget")
    if _URGENT.search(full):
        score += 2
        reasons.append("urgent / business-critical")
    if comments >= 2:
        score += 0.5
    else:
        flags.append("no replies yet")
    if len(body) < 250:
        score -= 1
        flags.append("short post")

    # the top tier needs actual pain evidence: a manual workaround or something failing, not just a mention of "automation"
    if operator and fix and (workaround or failure) and score >= 6:
        return out("PROBLEM", score)
    if operator and fix and score >= 4:
        return out("WATCH", score)
    return out("C", score, "no concrete operator problem a developer could fix")


def find_problem_leads(conn, since_ts: int, subs: Optional[Sequence[str]] = None, min_len: int = 200) -> List[Dict[str, Any]]:
    """Score recent posts in the pain subreddits; returns PROBLEM and WATCH leads, best first."""
    subs = [s.lower() for s in (subs or PROBLEM_SUBS)]
    ph = ",".join("?" * len(subs))
    now_ts = int(time.time())
    rows = conn.execute(
        f"SELECT reddit_post_id AS id, subreddit, author, title, body, created_utc, permalink, score, num_comments FROM raw_posts "
        f"WHERE lower(subreddit) IN ({ph}) AND created_utc >= ? AND length(body) >= ? AND {LIVE_POST_SQL_CLAUSE} ORDER BY created_utc DESC",
        (*subs, since_ts, min_len)).fetchall()
    rows = [dict(r) for r in rows if not is_stale_zero_engagement(r["created_utc"], r["score"], r["num_comments"], now_ts)]
    rows = merge_crossposts(rows)
    post_counts = Counter((r["author"] or "").lower() for r in conn.execute(
        f"SELECT author FROM raw_posts WHERE lower(subreddit) IN ({ph})", subs).fetchall())
    dups = duplicate_stories(rows)
    leads = []
    for r in rows:
        res = score_problem(r["title"], r["body"], comments=r["num_comments"] or 0,
                            author_posts=post_counts[(r["author"] or "").lower()], duplicate_of=dups.get(r["id"]), subreddit=r["subreddit"])
        if res["tier"] == "C":
            continue
        if r.get("crossposted"):
            res["flags"] = res["flags"] + ["also posted in " + ", ".join(f"r/{s}" for s in r["crossposted"])]
        snippet = re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]\([^)]*\)|https?://\S+|&#x200B;", "", r["body"] or "")).strip()[:230]
        leads.append({**res, "id": r["id"], "title": r["title"], "sub": r["subreddit"], "author": r["author"], "created": r["created_utc"],
                      "comments": r["num_comments"] or 0, "snippet": snippet,
                      "link": f"https://reddit.com{r['permalink']}" if r["permalink"] else ""})
    leads.sort(key=lambda x: (x["tier"] != "PROBLEM", -x["score"], -x["created"]))
    return leads


def build_problem_section(leads: List[Dict[str, Any]], max_watch: int = 25, new_ids: Optional[set] = None) -> str:
    """Markdown section for the lead digest: operators describing a problem a developer could fix."""
    date = lambda ts: time.strftime("%Y-%m-%d", time.gmtime(ts))
    cell = lambda t, n: re.sub(r"\s+", " ", t or "").replace("|", "/").strip()[:n]
    problem = [l for l in leads if l["tier"] == "PROBLEM"]
    watch = [l for l in leads if l["tier"] == "WATCH"][:max_watch]
    out = ["## Problem leads — real operators with a fixable problem (they did not ask to hire)", "",
           "People describing a manual process, broken integration or recurring cost in their own business. They never wrote \"hiring\", so the first message "
           "should be a helpful, specific reply, not a pitch. Reddit pain subreddits are mostly sellers, vendors researching demand, practitioners and "
           "people asking for free advice; this filter removes those (including near-identical stories posted from different accounts, which are "
           "usually a vendor seeding demand). Measured by hand, about half of the PROBLEM tier and a quarter of the top WATCH rows were genuine; "
           "nothing here proves willingness to pay.", ""]
    for title, group in (("### PROBLEM (strongest)", problem), (f"### WATCH (top {max_watch})", watch)):
        if not group:
            continue
        out += [title, "", "| Posted | Sub | Title | What they said | Why it ranks | Thread | Flags | Link |", "|---|---|---|---|---|---|---|---|"]
        for l in group:
            badge = "**NEW** " if new_ids and l["id"] in new_ids else ""
            out.append(f"| {badge}{date(l['created'])} | r/{l['sub']} | {cell(l['title'], 70)} | {cell(l['snippet'], 200)} | "
                       f"{cell('; '.join(l['reasons']), 90)} | {thread_cell(l)} | {cell('; '.join(l['flags']), 60) or '-'} | {l['link']} |")
        out.append("")
    if not problem and not watch:
        out.append("No problem leads found in this window.")
    return "\n".join(out)
