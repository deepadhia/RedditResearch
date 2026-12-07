"""Partner leads: businesses that already have clients and need someone to build for them.

Why: the 2026-12-03 research (reports/ai_earning_research_2026-12-03.md) found that cold-pitching small businesses one by one
is the most common failure story, while one company that already serves many clients (an agency, a consultant, a software
vendor) can supply ongoing work. Reading the "looking for a developer / partner" posts in r/AiAutomations, r/AI_Agents, r/n8n
and r/SaaS by hand, they fall into kinds that need different handling:

  PARTNER  a consultant, agency or white-label partner that has clients and needs a paid builder
           ("ongoing paid client work", "a white-label agency partner provides ongoing projects", "your project rate")
  FOUNDER  a founder with paying customers whose product needs a developer (often vibe-coded code that "doesn't really work")
  NEW      someone starting an agency who will "handle client acquisition" but has no clients yet: ask before building anything
  C        not paid work: commission-only, revenue split, equity / co-founder, a sales partner who wants your product, learning
           buddies, people testing a tool or recruiting interviewees, and sellers
"""
from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from src.intelligence.lead_scoring import _SELLER, _UNPAID, HIRING_SUBS, LIVE_POST_SQL_CLAUSE, NEED_SUBS
from src.storage.lead_tracking import post_link

# r/AiAutomations and r/AI_Agents are where agencies look for builders; they are not in the other lead lists
PARTNER_SUBS = tuple(dict.fromkeys(("aiautomations", "ai_agents") + tuple(NEED_SUBS) + tuple(HIRING_SUBS)))

# who they want: a developer, or a technical specialist (not a marketer, closer or "expert" in ads)
_BUILDER = (r"(?:(?:full[\s-]?stack|backend|software|web|ai|automation|n8n|make|zapier|voice\s+ai|integration|api|python|node(?:\.?js)?|"
            r"agentic|llm|crm|saas)\s+(?:developers?|engineers?|devs?|builders?|specialists?|experts?|freelancers?|contractors?|"
            r"coders?|programmers?)|developers?|engineers?|programmers?|coders?|devs?|dev(?:elopment)?\s+(?:agency|shop|team|studio))")
# the poster is the one looking: in the title ("Looking for an automation specialist") or in their own words in the opening
_LOOKING_TITLE = re.compile(r"^\W*(?:\[?\s*hiring\s*\]?|looking\s+for|seeking|need(?:ed)?|searching\s+for|want\s+to\s+hire)\b[^?\n]{0,60}?\b" + _BUILDER + r"\b", re.I)
_LOOKING_SELF = re.compile(r"\b(?:i'?m|i\s+am|we'?re|we\s+are|i|we)\s+(?:currently\s+|now\s+|actively\s+)?(?:looking|seeking|hiring|searching|"
                           r"need|want\s+to\s+(?:hire|work\s+with|build\s+a\s+network\s+of))\b[^.?\n]{0,60}?\b" + _BUILDER + r"\b", re.I)
_HAS_CLIENTS = re.compile(
    r"\b(?:(?:my|our)\s+(?:existing\s+|current\s+)?(?:clients?|customers?|client\s+base)|client\s+(?:work|projects?)|paid\s+client|"
    r"white[\s-]?label|agency\s+partner|network\s+of\s+(?:developers|freelancers|builders)|ongoing\s+(?:projects?|work)|steady\s+(?:flow|stream)\s+of\s+(?:projects?|work)|overflow|"
    r"(?:consulting|consultancy|automation|marketing|web|dev(?:elopment)?)\s+(?:company|business|firm|agency)|"
    r"i\s+(?:run|own)\s+an?\s+(?:\w+\s+){0,2}(?:agency|consultancy|studio|company|firm|business)|"
    r"we(?:'re|\s+are)\s+an?\s+(?:\w+\s+){0,2}(?:agency|consultancy|studio|company|firm))\b", re.I)
_FOUNDER = re.compile(r"\b(?:my|our)\s+(?:saas|app|product|platform|startup|tool)\b|"
                      r"(?:^|[.!?\n]\s*|\b(?:i|we)\s+(?:have\s+)?)(?:built|launched|made)\s+an?\s+(?:\w+\s+){0,2}(?:saas|app|product|platform|tool)\b",
                      re.I | re.M)
# "Need a reality check", "Looking for advice", "...the efforts are compounding": the post is about the poster, not a job
_STORY_TITLE = re.compile(r"\b(?:advice|guidance|feedback|thoughts|opinions?)\b", re.I)
# reflective posts, even when the title says "need" ("Need a reality check on my next move (10 years of dev...)")
_REFLECTION_TITLE = re.compile(r"\b(?:reality\s+check|my\s+next\s+move|story|journey|lessons?|compounding|what\s+i\s+learned|ama)\b|"
                               r"^\W*how\s+(?:i|we)\b", re.I)
_YEARS = re.compile(r"\b(\d{1,2})\s*\+?\s*(?:years|yrs)(?:\s+of)?\s+(?:[\w-]+\s+){0,3}(?:experience|exp)\b", re.I)
_TRACTION = re.compile(r"\b(?:\d+\s+(?:paying\s+)?(?:customers|clients|users|subscribers)|paying\s+(?:customers|users)|mrr|revenue|"
                       r"product[\s-]market\s+fit|already\s+(?:have|got)\s+(?:\d+\s+)?(?:customers|clients|users))\b", re.I)
_NEW_AGENCY = re.compile(r"\b(?:starting|just\s+started|launching|building|setting\s+up)\s+(?:a|an|my)\s+(?:small\s+)?(?:\w+\s+){0,2}"
                         r"(?:agency|business|consultancy)|\bi(?:'ll|\s+will)\s+(?:handle|do|bring)\s+(?:the\s+)?(?:client\s+acquisition|"
                         r"sales|selling|clients)\b", re.I)
_TECH = re.compile(r"\b(?:n8n|make\.com|zapier|apis?|ai\s+agents?|agentic|llms?|openai|claude|automations?|python|node(?:\.?js)?|"
                   r"typescript|crm|integrations?|voice\s+agents?|chatbots?|backend|webhooks?|supabase|postgres|database|web\s+app|"
                   r"saas|vibe[\s-]*cod\w*)\b", re.I)
_PAID = re.compile(r"\$\s?\d|₹\s?\d|\b(?:paid|rate|rates|budget|per\s+(?:project|hour)|hourly|retainer|long[\s-]term|ongoing|"
                   r"invoice|compensat\w+|salary)\b", re.I)
# not paid work for a builder
_NOT_PAID = re.compile(
    r"\bcommission[\s-]*(?:only|based)\b|\brevenue[\s-]*split\w*|\bprofit[\s-]*shar\w+|\b(?:50/50|60/40|70/30)\b|"
    r"\bsales\s+partners?\b|\byou\s+(?:have|bring|build)\s+(?:the|a)\s+(?:product|tech)\b|\bi(?:'ll|\s+will)\s+do\s+the\s+selling\b|"
    r"\blearn(?:ing)?\s+(?:together|as\s+we\s+go)\b|\baccountability\b|\bmentor\b|\bbounce\s+ideas\b|"
    r"\b(?:to\s+)?test\s+(?:a|my|our)\s+(?:tool|portal|product|app)\b|\bgive\s+(?:me\s+)?(?:honest\s+)?feedback\b|"
    r"\binterview\s+(?:and|for|you)\b|\bdesign\s+partners?\b|\bno\s+budget\b|\bunpaid\b|\bpercentage[\s-]*(?:based|of)\b|"
    r"\byou\s+keep\s+\d+\s*%|\bsplit\s+(?:the\s+)?(?:profits?|revenue)\b", re.I)
# a developer offering themselves to agencies ("If you run a digital agency... you handle the client, I'll handle the development")
_OFFERING = re.compile(r"\byou\s+handle\s+the\s+client\w*|\bi(?:'ll|\s+will)\s+handle\s+(?:the\s+)?(?:complete\s+|all\s+(?:the\s+)?)?"
                       r"(?:\w+\s+)?(?:development|build\w*|tech\w*)\b|\bif\s+you\s+(?:run|own|are)\s+an?\s+(?:\w+\s+){0,2}agency\b|"
                       r"^\s*portfolio\s*:", re.I | re.M)
# the work is mainly visual site building, not backend
_SITE_BUILDER = re.compile(r"\b(?:website\s+designers?|web\s+designers?|wordpress|webflow|framer|wix|squarespace|elementor)\b", re.I)
_REGION = re.compile(r"\b(?:us|usa|uk|eu|europe(?:an)?|germany|german|canada|australia|nyc|new\s+york|london)[\s-]*(?:based|only|clients?|"
                     r"businesses|company|time\s*zones?)\b|\bprefer\s+(?:european|us|uk)\b|\bin\s+(?:nyc|new\s+york|london|berlin)\b", re.I)


def score_partner(title: str, body: str, yoe: int = 3) -> Dict[str, Any]:
    """Tier (PARTNER / FOUNDER / NEW / C), score, reasons and flags for one post. `yoe` is your years of experience."""
    body = re.sub(r"[*_`#>]+", "", body or "")  # markdown emphasis splits phrases ("network of **developers**")
    text = f"{title}\n{body}".replace("’", "'")
    head = text[:1500]
    out = lambda tier, score=0, reasons=(), flags=(): {"tier": tier, "score": score, "reasons": list(reasons), "flags": list(flags)}
    if _SELLER.search(title or "") or re.search(r"\[\s*for\s*hire\s*\]", text, re.I):
        return out("C", reasons=["seller"])
    m = _NOT_PAID.search(text[:2500]) or _UNPAID.search(text[:2500])
    if m:
        return out("C", reasons=[f"not paid work (\"{m.group(0).strip()}\")"])
    m = _OFFERING.search(text[:2500])
    if m:
        return out("C", reasons=[f"a developer offering services (\"{m.group(0).strip()}\")"])
    opening = f"{title}\n{(body or '')[:400]}".replace("’", "'")
    titled = _LOOKING_TITLE.search(title or "")
    if not (titled or _LOOKING_SELF.search(opening)):
        return out("C", reasons=["not looking for a builder"])
    if _REFLECTION_TITLE.search(title or "") or (not titled and _STORY_TITLE.search(title or "")):
        return out("C", reasons=["asks for advice or tells a story"])
    if not _TECH.search(text[:3000]):
        return out("C", reasons=["no technical work named"])
    reasons, flags, score = [], [], 0
    clients, founder, new = _HAS_CLIENTS.search(text[:3000]), _FOUNDER.search(head) and _TRACTION.search(text[:3000]), _NEW_AGENCY.search(text[:3000])
    if clients and not new:
        tier, score = "PARTNER", 3
        reasons.append(f"has clients (\"{clients.group(0).strip()}\")")
    elif founder:
        tier, score = "FOUNDER", 3
        reasons.append(f"founder with traction (\"{_TRACTION.search(text[:3000]).group(0)}\")")
    elif new or clients:
        tier, score = "NEW", 1
        reasons.append("new agency" + (f" (\"{new.group(0).strip()}\")" if new else ""))
        flags.append("no clients mentioned yet: ask how many paying clients they have before building anything")
    else:
        return out("C", reasons=["no sign of clients or paying customers"])
    if _PAID.search(text[:3000]):
        score += 1
        reasons.append("mentions pay / ongoing work")
    else:
        flags.append("pay not stated: ask for the rate or budget first")
    stack = sorted({t.lower() for t in _TECH.findall(text[:3000])})[:6]
    reasons.append("work: " + ", ".join(stack))
    r = _REGION.search(text[:3000])
    if r:
        flags.append(f"location preference (\"{r.group(0).strip()}\")")
        score -= 1
    sites = sorted({s.lower() for s in _SITE_BUILDER.findall(text[:3000])})
    if len(sites) >= 2:
        flags.append(f"mainly website design ({', '.join(sites[:3])}), not backend work: reply only if you do this")
        score -= 3
    asked = [int(y) for y in _YEARS.findall(text[:3000])]
    if asked and min(asked) > yoe + 1:
        flags.append(f"asks for {min(asked)}+ years of experience")
        score -= 2
    return out(tier, score, reasons, flags)


def find_partner_leads(conn, since_ts: int, now_ts: Optional[int] = None, subs=None) -> List[Dict[str, Any]]:
    """PARTNER, FOUNDER and NEW leads posted since `since_ts`, best first."""
    from src.intelligence.reply_drafts import load_profile
    now_ts = now_ts or int(time.time())
    yoe = int(load_profile().get("experience_years") or 3)
    subs = [s.lower() for s in (subs or PARTNER_SUBS)]
    rows = conn.execute(
        f"SELECT reddit_post_id, subreddit, author, title, body, created_utc, permalink, num_comments FROM raw_posts "
        f"WHERE lower(subreddit) IN ({','.join('?' * len(subs))}) AND created_utc >= ? AND length(body) >= 80 AND {LIVE_POST_SQL_CLAUSE}",
        (*subs, since_ts)).fetchall()
    leads = []
    for r in rows:
        res = score_partner(r["title"], r["body"], yoe=yoe)
        if res["tier"] == "C":
            continue
        leads.append({**res, "id": r["reddit_post_id"], "title": r["title"], "sub": r["subreddit"], "author": r["author"],
                      "created": r["created_utc"], "comments": r["num_comments"] or 0, "link": post_link(r["permalink"]), "channel": "partner"})
    order = {"PARTNER": 0, "FOUNDER": 1, "NEW": 2}
    # score first (a flagged off-stack PARTNER should not outrank an on-stack NEW agency), then tier, then newest
    leads.sort(key=lambda l: (-l["score"], order[l["tier"]], -l["created"]))
    return leads
