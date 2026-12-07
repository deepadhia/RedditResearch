"""Lead scoring: find posts where someone is actually seeking developer work this profile can take.

Built after hand-judging the older classifier: of its 13 DM_NOW leads only 2 were genuine, and its
RESEARCH_FIRST tier was ~5% genuine (mostly sellers, product promos and research questions). Genuine
leads are rare, so this module is deliberately strict and explains every decision with reasons.

Tiers:
  A     explicit hiring intent + developer role + fits the stack or posts pay + reachable from India.
  B     explicit hiring intent but needs vetting or has weak fit (AI-training vendors, unknown pay or stack).
  NEED  an owner/developer asking for someone to fix or build a specific thing (small-gig lead).
  C     everything else (sellers, roundups, promos, research questions, restricted geography, unpaid).
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from src.intelligence.extractors import SKILL_GROUPS, extract_comp_mentions, extract_job_facts, extract_skills
from src.intelligence.lead_enrichment import thread_cell

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"
HIRING_SUBS = ("developers_hire", "hiredev", "forhire", "fullstackdevelopers", "javascriptjobs", "remotejs",
               "webdeveloperjobs", "pythonjobs", "hireaideveloper")
NEED_SUBS = ("smallbusiness", "saas", "n8n", "automation", "micro_saas", "ecommerce", "shopify", "msp", "vibecoding",
             "lovable", "replit", "entrepreneur", "b2b_sales", "logistics", "quickbooks", "bookkeeping", "zapier", "nocode")

_HIRING_INTENT = re.compile(
    r"(\[\s*(?:hiring|hire|we'?re\s+hiring|job|paid\s+gig)\s*\]|^\W*hiring\b|\bwe(?:'re|\s+are)\s+(?:hiring|looking\s+for|seeking)\b|"
    r"\bnow\s+hiring\b|\bhiring:?\s+(?:a|an|for)\b|\blooking\s+to\s+hire\b|"
    r"\blooking\s+for\s+(?:a|an|\d+)?\s*(?:\w+[\s,/-]+){0,4}(?:developers?|engineers?|programmers?|freelancers?|devs?|contractors?)\b|"
    r"\bneed(?:ed)?\s+(?:a|an)?\s*(?:\w+[\s,/-]+){0,4}(?:developers?|engineers?|programmers?|freelancers?)\b|"
    r"\bseeking\s+(?:a|an)?\s*(?:\w+[\s,/-]+){0,4}(?:developers?|engineers?)\b)", re.I)
_SELLER = re.compile(
    r"(\[\s*for\s*hire\s*\]|\bfor\s+hire\b|\bi'?m\s+available\b|\bi\s+am\s+available\b|\bavailable\s+for\s+(?:work|freelance|hire|projects)\b|"
    r"\bopen\s+to\s+(?:work|projects|new|freelance|commissions?)\b|\bhire\s+me\b|\bmy\s+services\b|\bi\s+(?:can|will)\s+(?:help|build|fix|create|design|develop|do)\b|"
    r"\bi\s+help\s+\w+|\bi\s+offer\b|\blooking\s+for\s+(?:freelance|clients|work|projects|opportunities|gigs)\b|\bopen\s+for\s+commission|"
    r"\bdm\s+me\s+for\b|\bportfolio\b|\bcommissions?\b|\bi'?m\s+an?\s+(?:\w+[\s,/-]+){0,3}(?:developer|engineer|designer|freelancer)\b|"
    r"\bi\s+am\s+an?\s+(?:\w+[\s,/-]+){0,3}(?:developer|engineer|designer|freelancer)\b)", re.I)
_ROUNDUP = re.compile(
    r"(\b(?:list|roundup|round-up|collection|compilation)\s+of\b|\b\d+\s+(?:remote\s+)?(?:\w+\s+){0,2}jobs\b|omnijobs|"
    r"\bi\s+(?:made|put\s+together|compiled|curated)\s+a\s+list\b|\bjob\s+board\b|\bjobs\s+(?:that|which)\s+list\b|"
    r"\bjobs\s+(?:across|in|from)\b|\b(?:python|data|web|remote|developer)\s+(?:&\s+\w+\s+)?jobs\b)", re.I)
_PLATFORM_PITCH = re.compile(
    r"(talent\s+(?:matching|marketplace)|\bmarketplace\b|\bi\s+do\s+talent\b|you\s+don'?t\s+apply|developerbay|"
    r"\bfounder\s+of\s+\w+\s*\(|\bwe\s+connect\s+(?:you|developers|companies)\b)", re.I)
_UNPAID = re.compile(
    r"\b(?:volunteers?|unpaid|interns?|internship|equity[- ]only|rev(?:enue)?[- ]share|sweat\s+equity|"
    r"(?:looking\s+for|seeking|need(?:ed)?|want(?:ed)?)\s+(?:an?\s+)?(?:tech(?:nical)?\s+)?co-?founders?|co-?founder\s+(?:role|wanted|needed|position)|"
    r"collaborat\w+\s+on\s+(?:future|my)|future\s+(?:app\s+)?projects?|for\s+exposure|free\s+(?:work|website)|"
    r"equity\s+role|co-?develop\w*|side\s+project|hobby|passion\s+project|equity\s+(?:stake|share|compensation)\s+only|"
    # "It's equity based" reached tier A on 2026-12-02
    r"equity[\s-]*(?:based|basis)|paid\s+(?:in|with)\s+equity|work\s+for\s+equity)\b", re.I)
_DEV_ROLE = re.compile(
    r"\b(?:developers?|engineers?|programmers?|devs?|backend|front-?end|full[- ]?stack|software|devops|sre|python|node(?:\.?js)?|"
    r"react|typescript|javascript|api|integration|automation|n8n|web\s*app|saas)\b", re.I)
# someone looking for a job, not offering one: "Looking for Full Stack Developer Opportunities", "[Hiring/Job Seeking]"
_SEEKER = re.compile(
    r"(\blooking\s+for\s+(?:an?\s+)?(?:\w+[\s,/&-]+){0,8}(?:opportunit\w+|jobs?|roles?|positions?|work|gigs?|employment|openings?)\b|"
    r"\bjob[\s-]*seek\w*\b|\bopen\s+to\s+(?:work|opportunit\w+)\b|\bseeking\s+(?:a\s+)?(?:job|role|position|opportunit\w+)\b|"
    r"\bworking\s+from\s+india\b.*\b(?:role|job)\b|\bavailable\s+(?:immediately|now)\b)", re.I)
# the title must name a developer-type role noun; broad keywords like "python" or "n8n" alone are not enough
_ROLE_NOUN = re.compile(r"\b(?:developers?|engineers?|programmers?|devs?|architects?|devops|sre|freelancers?|coders?)\b", re.I)
_NON_DEV_ENGINEER = re.compile(
    r"\b(?:industrial|mechanical|civil|electrical|chemical|sales|support|customer|resume|content|audio|network\s+field)\s+engineers?\b|"
    r"\b(?:resume|cv|testers?|beta\s+testers?|qa\s+testers?|data\s+entry|transcription|writers?|editors?|designers?|"
    r"cold\s+call\w*|marketing|virtual\s+assistants?|seo|social\s+media|lead\s+gen\w*)\b", re.I)
_OUT_OF_SCOPE_TITLE = re.compile(
    r"\b(?:flutter|swift(?:ui)?|ios|android|kotlin|unity|unreal|blender|c\+\+|embedded|firmware|game|rpg|image\s+processing|"
    r"computer\s+vision|camera|mobile\s+app|mobile\s+dev)\b", re.I)
_LANGUAGE_REQ = re.compile(r"\b(?:german|french|spanish|dutch|italian|arabic|portuguese|japanese|korean)[\s-]*(?:speaking|speaker|fluent|native)\b|"
                           r"\bnative\s+(?:german|french|spanish|dutch|english)\b", re.I)
_QUESTION_TITLE = re.compile(r"\?\s*$|\bany\s+advice\b|\badvice\b\s*\??$|^\s*(?:how|what|do|does|should|is|are|can)\b", re.I)
_PIPELINE_PITCH = re.compile(r"\bfreelancer\s+network\b|\bi\s+handle\s+client\s+acquisition\b|\bjoin\s+my\s+(?:team|network)\b", re.I)
_VENDOR = re.compile(r"\b(?:micro1|mercor|outlier|alignerr|turing\.com|data\s*annotation|openings:\s*\d{2,}|ai\s+talent\s+network)\b", re.I)
_MARKETPLACE = re.compile(r"\b(?:lemon\.io|remotive\.com|toptal|arc\.dev|upwork|freelancer\.com|apply\s+here\s+on)\b", re.I)
_EARLY_STAGE = re.compile(r"\b(?:pre-?seed|equity|unpaid|volunteer|contribut\w+\s+to|help\s+us\s+build\s+(?:the\s+)?(?:mvp|product)|bootstrapped\s+and\s+can'?t)\b", re.I)
_TESTING_ASK = re.compile(r"\b(?:to\s+test\s+(?:my|our|a|the)|test\s+(?:my|our)\s+\w+|beta\s+test\w*|early\s+adopters?|honest\s+feedback|try\s+out\s+my)\b", re.I)
# founders asking for feedback ("looking for developer feedback", "I'm building X") are not hiring, even though "looking for ... developer" matches
_FEEDBACK_ASK = re.compile(r"\b(?:feedback|opinions?|thoughts|perspective|validation|market\s+research|survey)\b", re.I)
_FOUNDER_PITCH = re.compile(r"\b(?:i'?m|i\s+am)\s+(?:a\s+)?(?:solo\s+)?(?:founder|building)\b|\bsolo\s+founder\b|\bhey\s+founders\b|\bsecured\s+(?:the\s+)?licen[sc]\w+\b", re.I)
_EXPLICIT_HIRE_TAG = re.compile(r"\[\s*(?:hiring|hire|we'?re\s+hiring|paid\s+gig|job)\s*\]", re.I)
_PROFIT_SHARE = re.compile(r"\bprofit[\s-]*share\b|\bpay\s+(?:after|on)\s+(?:revenue|profit)\b|\bno\s+upfront\s+pay", re.I)
_SHADY = re.compile(r"\b(?:cannabis|weed|peptides?|casino|betting|adult|nsfw|crypto\s+signals?|forex\s+signals?)\b", re.I)
# an owner/developer asking for someone to fix or build something specific (small-gig lead)
_NEED_HELP = re.compile(
    r"(\blooking\s+for\s+(?:someone|somebody|a\s+(?:freelancer|developer|consultant|dev|expert|engineer))\b|"
    r"\bneed\s+(?:someone|somebody|a\s+(?:freelancer|developer|consultant|dev|expert))\b|\bwho\s+can\s+(?:build|fix|set\s*up|help\s+(?:me\s+)?(?:build|fix|set))\b|"
    r"\b(?:willing|ready)\s+to\s+pay\b|\bmy\s+budget\b|\bhire\s+(?:someone|a\s+(?:developer|freelancer|consultant))\b|"
    r"\bcan\s+anyone\s+(?:help|fix|build)\b|\bany(?:one)?\s+(?:recommend|know)\s+(?:a\s+)?(?:developer|freelancer|dev|consultant)\b|"
    r"\bwould\s+pay\s+(?:someone|for)\b|\bpaid\s+(?:help|gig|project|fix)\b)", re.I)
_TECH_ASK = re.compile(
    r"\b(?:api|apis|integration|integrate|automat\w+|workflow|bot|script|scrap\w+|backend|back-end|database|supabase|stripe|webhooks?|n8n|"
    r"zapier|code|coding|plugin|extension|crm|dashboard|deploy\w*|bug|server|migrat\w+|audit|security|shopify\s+app|chatbot|whatsapp|"
    r"python|node|react|typescript|javascript|saas|app)\b", re.I)
_OWN_PROBLEM = re.compile(r"\b(?:my|our)\s+(?:business|store|shop|company|site|website|app|workflow|automation|bot|api|integration|team)\b|\bwe\s+(?:run|use|have|moved|built)\b", re.I)
_PROMO_OPENING = re.compile(
    r"(\bi\s+built\b|\bi\s+made\b|\bi'?m\s+building\b|\bcheck\s+(?:it\s+)?out\b|\btry\s+it\s+free\b|\bdisclaimer\b|\bwe'?re\s+(?:\w+\s+){0,2}(?:agency|studio)\b|"
    r"\bi'?m\s+(?:the\s+)?(?:ceo|founder|co-?founder)\b|\bour\s+(?:product|platform|tool)\b|\bi\s+(?:run|have)\s+an?\s+agency\b|\bwe\s+(?:build|create|offer)\b|"
    # "I've built an Agentic software..." / "Selling my ..." slipped through on 2026-11-30
    r"\b(?:i|we)(?:'ve|\s+have)\s+(?:built|made|created|developed|launched)\s+(?:an?\s+|my\s+|our\s+)?(?:\w+\s+){0,3}"
    r"(?:apps?|tools?|software|platform|saas|products?|agents?|bots?|extensions?|plugins?|startup)\b|\bselling\s+(?:my|our)\b|"
    # "We help businesses source toys ... from India & China" (a sourcing agency's pitch, 2026-12-02)
    r"\bwe\s+help\s+(?:\w+\s+){0,3}(?:businesses|brands|companies|stores|founders|teams|clients|importers|sellers|retailers|startups)\b)", re.I)


# Fit gates (added 2026-12-02). A hand read of the 2026-11-30 digest found the A tier answered "is this real hiring?" but not
# "does it fit this profile?": only ~5 of 22 A leads suited a 3-YoE remote Node/Python backend developer. The rest asked for 5-10+
# years, were DevOps/ML/.NET roles, paid below target or were on-site. Such posts stay visible in B with a "fit:" flag.
_SENIOR_TITLE = re.compile(r"\b(?:senior|sr\.?|lead|principal|staff|head\s+of|architect|cto|vp\s+of)\b", re.I)
# the title's main stack is one this profile does not work in
_FOREIGN_STACK_TITLE = re.compile(
    r"(?:(?<!\w)(?:asp)?\.net\b|\bc#|\bphp\b|\blaravel\b|\bwordpress\b|\bcraft\s*cms\b|\bdrupal\b|\bmagento\b|\bruby\b|\brails\b|"
    r"\bjava\b(?!\s*script)|\bspring\s*boot\b|\bgolang\b|\bgo\s+(?:developer|engineer|backend)\b|\brust\b|\belixir\b|\bscala\b|"
    r"\bsalesforce\b|\breact\s+native\b|\bwebflow\b|\bbubble\b|\bservicenow\b|\bsap\b)", re.I)
# a role other than backend/full-stack application work
_OFF_ROLE_TITLE = re.compile(
    r"\b(?:devops|sre|site\s+reliability|data\s+engineers?|ml\s+engineers?|machine\s+learning|ai\s*/\s*ml|data\s+scientists?|"
    r"ai\s+engineers?|llm\s+engineers?|ai\s+agent|cloud\s+engineers?|platform\s+engineers?|qa\s+engineers?)\b", re.I)
# terms that put the title back in this profile's lane even when a foreign stack or off-role term also appears
_CORE_TITLE = re.compile(
    r"\b(?:node(?:\.?js)?|typescript|javascript|python|fastapi|django|flask|react(?!\s+native)|next\.?js|express|mern|backend|back-end|"
    r"full[- ]?stack|api)\b", re.I)
# work the profile lists as out of scope, described in the body rather than the title ("a Python developer to build a cricket
# bot" whose body asks for FFmpeg, OCR and computer vision); two distinct terms are needed so a passing mention does not count
_OUT_OF_SCOPE_BODY = re.compile(
    r"\b(?:computer\s+vision|ocr|video\s+(?:processing|analysis)|image\s+(?:processing|recognition)|object\s+detection|opencv|yolo|ffmpeg|"
    r"pytorch|tensorflow|model\s+training|fine-?tun\w+|embedded|firmware|unity|unreal)\b", re.I)
_USD_INR = 87.0  # rough conversion used only for the pay floor


def profile_fit() -> Dict[str, Any]:
    """Experience, pay floor and work-mode preferences from config/user_profile.json, with an optional `lead_fit` override block."""
    try:
        prof = json.loads((CONFIG_DIR / "user_profile.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prof = {}
    target = prof.get("career_target", {})
    m = re.search(r"(\d+(?:\.\d+)?)", str(target.get("ctc_inr_lpa", "")))
    target_lpa = float(m.group(1)) if m else 15.0
    min_lpa = round(target_lpa * 0.8, 1)  # a little under the low end of the target band
    fit = {
        "yoe": float(prof.get("experience_years", 3)),
        "min_inr_lpa": min_lpa,
        "min_usd_month": round(min_lpa * 100000 / 12 / _USD_INR),
        "min_usd_hour": 12.0,
        "min_usd_year": round(min_lpa * 100000 / _USD_INR),
        "remote_only": "remote" in str(target.get("remote_preference", "")).lower(),
        "max_age_days": 21,
    }
    fit.update(prof.get("lead_fit", {}))
    return fit


def _min_years(required: str) -> Optional[float]:
    m = re.match(r"\s*(\d{1,2})", required or "")
    return float(m.group(1)) if m else None


def fit_misses(title: str, facts: Dict[str, Any], fit: Dict[str, Any], body: str = "") -> List[str]:
    """Reasons a genuine hiring post does not suit this profile (empty list = fits)."""
    misses: List[str] = []
    oos = sorted({re.sub(r"\s+", " ", m.lower()) for m in _OUT_OF_SCOPE_BODY.findall(f"{title}\n{body[:2500]}")})
    if len(oos) >= 2:
        misses.append("needs " + ", ".join(oos[:3]) + " (outside your scope)")
    yoe = fit["yoe"]
    need = _min_years(facts.get("experience_required", ""))
    if need is not None and need > yoe + 1:
        misses.append(f"asks {facts['experience_required']} (you have {yoe:g})")
    elif need is None and _SENIOR_TITLE.search(title) and yoe < 5:
        misses.append("senior/lead title, no experience range stated")
    # the other direction: "new grads (max 2 years out of school)" is not for someone with 3 years
    cap = re.search(r"\b(?:max(?:imum)?|up\s+to|at\s+most|no\s+more\s+than)\s+(\d{1,2})\s+(?:yrs?|years?)\b|\b(\d{1,2})\s+(?:yrs?|years?)\s+or\s+less\b",
                    f"{title}\n{body[:1500]}", re.I)
    if cap and float(cap.group(1) or cap.group(2)) < yoe:
        misses.append(f"for up to {cap.group(1) or cap.group(2)} years' experience (you have {yoe:g})")
    elif re.search(r"\bnew[\s-]+grads?\b|\bfreshers?\b|\bentry[\s-]+level\b", title, re.I) and yoe >= 2:
        misses.append("new-grad / entry-level role")
    core = bool(_CORE_TITLE.search(title))
    m = _FOREIGN_STACK_TITLE.search(title)
    if m and not core:
        misses.append(f"main stack is {m.group(0).strip()}, not yours")
    m = _OFF_ROLE_TITLE.search(title)
    if m and not core:
        misses.append(f"{m.group(0).strip()} role, not backend/full-stack")
    pay, unit = facts.get("compensation"), facts.get("currency") or ""
    floor = {"INR LPA": fit["min_inr_lpa"], "USD/mo": fit["min_usd_month"], "USD/hr": fit["min_usd_hour"], "USD/yr": fit["min_usd_year"]}.get(unit)
    if pay is not None and floor is not None and pay < floor:
        misses.append(f"pay {pay:g} {unit} is below your floor ({floor:g})")
    if fit.get("remote_only") and facts.get("remote_status") in ("On-site", "Hybrid"):
        misses.append(f"{facts['remote_status'].lower()}, you prefer remote")
    return misses


_INR_MONTH_PREFIX = re.compile(r"(?:₹|rs\.?|inr)\s*(\d[\d,]*(?:\.\d+)?\s?k?)\s*(?:/|per\s+|a\s+)?\s*(?:month|mo\b|pm\b)", re.I)
_INR_MONTH_SUFFIX = re.compile(r"(\d[\d,]*(?:\.\d+)?\s?k?)\s*(?:inr|rs\.?|rupees?)\s*(?:/|per\s+|a\s+)?\s*(?:month|mo\b|pm\b)", re.I)


def _very_low_inr_monthly(text: str, ceiling: float = 40000.0) -> bool:
    """True if the post states a monthly rupee amount at or below `ceiling` (about 4.8 LPA).

    The shared pay parser ignores figures under 1.5 LPA to keep stipends out of the statistics, so
    "5k INR per month" is invisible there; for lead scoring that is exactly the signal to catch.
    """
    for rx in (_INR_MONTH_PREFIX, _INR_MONTH_SUFFIX):
        for m in rx.finditer(text):
            raw = m.group(1).lower().replace(",", "").replace(" ", "")
            try:
                value = float(raw[:-1]) * 1000 if raw.endswith("k") else float(raw)
            except ValueError:
                continue
            if 0 < value <= ceiling:
                return True
    return False


_NEGATED = re.compile(r"\b(?:no|not|without|never|non)[\s-]+(?:\w+[\s-]+)?$", re.I)


def _unpaid_or_junior(text: str) -> bool:
    """True if the post asks for unpaid/intern/volunteer work. 'No interns or beginners' is the opposite, so it is ignored."""
    for m in _UNPAID.finditer(text):
        if not _NEGATED.search(text[max(0, m.start() - 16): m.start()]):
            return True
    return False


def profile_stack() -> set:
    """Canonical skill names the user lists as core or adjacent (from config/user_profile.json)."""
    try:
        prof = json.loads((CONFIG_DIR / "user_profile.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prof = {}
    names = " ; ".join(prof.get("core_technologies", []) + prof.get("adjacent_technologies", []))
    return {s for s in extract_skills(names)["all"] if SKILL_GROUPS.get(s) in ("language", "framework", "database", "cloud", "automation", "payments", "ai")}


def score_post(title: str, body: str, *, repeat_poster: bool = False, stack: Optional[set] = None, subreddit: str = "",
               fit: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Score one post. Returns tier, reasons (why), flags (risks) and the extracted facts."""
    # curly quotes would hide "I'm available" from the seller patterns
    title, body = (title or "").replace("’", "'"), (body or "").replace("’", "'")
    stack = stack if stack is not None else profile_stack()
    head = f"{title}\n{body[:500]}"
    full = f"{title}\n{body[:2500]}"
    sub = subreddit.lower()
    reasons: List[str] = []
    flags: List[str] = []
    facts = extract_job_facts(title, body)
    skills = set(facts["skills"])
    overlap = sorted(skills & stack)

    def result(tier: str) -> Dict[str, Any]:
        return {"tier": tier, "reasons": reasons, "flags": flags, "facts": facts, "overlap": overlap,
                "score": (3 if tier == "A" else 2 if tier == "B" else 1 if tier == "NEED" else 0)
                         + (1 if facts["compensation"] else 0) + 0.5 * min(len(overlap), 3)}

    if _SELLER.search(head):
        return {**result("C"), "reasons": ["seller / for-hire self-promotion"]}
    if _ROUNDUP.search(head):
        return {**result("C"), "reasons": ["job roundup / aggregator"]}
    if _PLATFORM_PITCH.search(full) or _PIPELINE_PITCH.search(full):
        return {**result("C"), "reasons": ["recruiting platform, marketplace or freelancer-network pitch"]}
    if _QUESTION_TITLE.search(title) and not re.search(r"\[\s*(?:hiring|hire)\s*\]", title, re.I):
        return {**result("C"), "reasons": ["a question or advice request, not a hiring post"]}
    if _LANGUAGE_REQ.search(full):
        return {**result("C"), "reasons": ["requires a specific spoken language"]}
    if _SHADY.search(full):
        return {**result("C"), "reasons": ["adult/gambling/peptide-type request"]}

    if _SEEKER.search(title) or _SEEKER.search(head[:250]):
        return {**result("C"), "reasons": ["job seeker, not a hiring post"]}
    intent = bool(_HIRING_INTENT.search(head))
    # the developer role must be a role noun in the title; a stray "developers" later in the body is not enough
    if intent and (not _ROLE_NOUN.search(title) or _NON_DEV_ENGINEER.search(title)):
        return {**result("C"), "reasons": ["hiring, but the title does not name a developer-type role"]}
    if intent and _OUT_OF_SCOPE_TITLE.search(title) and not (skills & stack):
        return {**result("C"), "reasons": ["role is outside your stack (mobile/embedded/game)"]}
    if intent and _PROFIT_SHARE.search(full):
        return {**result("C"), "reasons": ["profit-share / no upfront pay"]}
    # without an explicit [Hiring] tag, a founder asking for feedback or pitching their product is not a job post
    if intent and not _EXPLICIT_HIRE_TAG.search(title) and (_FEEDBACK_ASK.search(title) or _FOUNDER_PITCH.search(head)):
        return {**result("C"), "reasons": ["a founder asking for feedback or pitching a product, not hiring"]}
    if intent and len(re.findall(r"developers?", head, re.I)) >= 5:
        return {**result("C"), "reasons": ["generic multi-role recruiter blast"]}
    if intent and _TESTING_ASK.search(head):
        return {**result("C"), "reasons": ["asks people to test or try a product, not to do paid work"]}

    if intent:
        reasons.append("explicit hiring intent")
        if _unpaid_or_junior(full):
            return {**result("C"), "reasons": reasons + ["unpaid / intern / volunteer / equity-only"]}
        elig = facts["india_eligibility"]
        # an on-site/hybrid role whose text never mentions India or an Indian city is not reachable from India
        if (elig != "yes" and facts["remote_status"] in ("On-site", "Hybrid")
                and not re.search(r"\b(?:india|bangalore|bengaluru|hyderabad|pune|mumbai|delhi|ncr|gurgaon|gurugram|noida|chennai|kolkata)\b", full, re.I)):
            elig = "restricted"
        if elig == "restricted":
            return {**result("C"), "reasons": reasons + ["geo-restricted (US-only, on-site abroad or work-authorisation)"]}
        if repeat_poster:
            flags.append("repeat poster")
        vendor = bool(facts["ai_eval_gig"] or _VENDOR.search(full))
        if vendor:
            flags.append("AI-training vendor: vet before sharing documents")
        marketplace = bool(_MARKETPLACE.search(full))
        if marketplace:
            flags.append("marketplace listing: apply through the platform, not a direct client")
        early = bool(_EARLY_STAGE.search(full) and not facts["compensation"])
        if early:
            flags.append("early-stage / pay unclear")
        pay, unit = facts["compensation"], (facts["currency"] or "")
        low_pay = bool(pay is not None and (
            (unit == "INR LPA" and pay < 6) or (unit == "USD/mo" and pay < 800) or (unit == "USD/hr" and pay < 8) or (unit == "USD/yr" and pay < 12000)))
        low_pay = low_pay or _very_low_inr_monthly(full)
        if low_pay:
            flags.append("low posted pay")
        if elig == "yes":
            reasons.append("India/worldwide eligible")
        else:
            flags.append("location not stated")
        if overlap:
            reasons.append("stack overlap: " + ", ".join(overlap[:4]))
        if facts["compensation"]:
            reasons.append(f"posted pay {facts['compensation']:g} {facts['currency']}")
        strong = bool(overlap) or bool(facts["compensation"])
        misses = fit_misses(title, facts, fit if fit is not None else profile_fit(), body)
        flags.extend(f"fit: {m}" for m in misses)
        # an unstated location stays flagged ("location not stated") but does not block A: many real remote posts omit it
        if strong and elig in ("yes", "unknown") and not (vendor or marketplace or early or low_pay or repeat_poster or misses):
            return result("A")
        return result("B")

    # not an explicit hiring post: only the pain/need subreddits can yield a small-gig lead
    if sub in NEED_SUBS or sub in HIRING_SUBS:
        m_need = _NEED_HELP.search(head)
        # the ask must be technical: "someone to audit my Supabase setup" counts, "someone to review my website" does not
        tech_ask = bool(m_need and _TECH_ASK.search(head[m_need.start(): m_need.end() + 140]))
        if (tech_ask and _OWN_PROBLEM.search(full) and not _PROMO_OPENING.search(head)
                and not _unpaid_or_junior(full) and not _SHADY.search(full)):
            reasons.append("asks for someone to build/fix something specific, in their own words")
            if overlap:
                reasons.append("stack overlap: " + ", ".join(overlap[:4]))
            return result("NEED")
    return {**result("C"), "reasons": ["no explicit hiring or help-wanted intent"]}


LIVE_POST_SQL_CLAUSE = (
    "COALESCE(is_ghost, 0) = 0 "
    "AND lower(trim(body)) NOT IN ('[removed]', '[deleted]') "
    "AND lower(trim(title)) NOT IN ('[deleted by user]', '[removed by reddit]', '[deleted]', '[removed]')"
)


def is_stale_zero_engagement(
    created_utc: Any,
    score: Any,
    num_comments: Any,
    now_ts: int,
    min_age_seconds: int = 86400,
) -> bool:
    """Return True when a post >=24h old still has <=0 score and 0 comments (typical Reddit auto-removal)."""
    age = now_ts - int(created_utc or 0)
    return age >= min_age_seconds and int(score or 0) <= 0 and int(num_comments or 0) <= 0


def score_leads(conn, since_ts: int, subs: Optional[Sequence[str]] = None, min_len: int = 40,
                now_ts: Optional[int] = None) -> List[Dict[str, Any]]:
    """Score every stored post in the lead subreddits since `since_ts`; returns non-C leads, best first."""
    subs = [s.lower() for s in (subs or (HIRING_SUBS + NEED_SUBS))]
    ph = ",".join("?" * len(subs))
    now_ts = now_ts or int(time.time())
    rows = conn.execute(
        f"SELECT reddit_post_id, subreddit, author, title, body, created_utc, permalink, score, num_comments FROM raw_posts "
        f"WHERE lower(subreddit) IN ({ph}) AND created_utc >= ? AND length(body) >= ? AND {LIVE_POST_SQL_CLAUSE} ORDER BY created_utc DESC",
        (*subs, since_ts, min_len)).fetchall()
    key = lambda r: ((r["author"] or "").lower(), re.sub(r"\W+", "", (r["title"] or "").lower())[:28])
    # "repeat poster" = three or more *different* posts by one author; the same post cross-posted to two subs is not spam
    rows = [r for r in rows if not is_stale_zero_engagement(r["created_utc"], r["score"], r["num_comments"], now_ts)]
    author_posts = Counter(a for a, _ in {key(r) for r in rows})
    stack, fit = profile_stack(), profile_fit()
    out, seen = [], set()
    for r in rows:
        k = key(r)
        if k in seen:
            continue
        seen.add(k)
        res = score_post(r["title"], r["body"], repeat_poster=author_posts[(r["author"] or "").lower()] >= 3,
                         stack=stack, subreddit=r["subreddit"], fit=fit)
        if res["tier"] == "C":
            continue
        # first replies win: a hiring post older than the cutoff is not "reply first" any more
        age = (now_ts - int(r["created_utc"] or now_ts)) / 86400
        if res["tier"] == "A" and age > fit["max_age_days"]:
            res = {**res, "tier": "B", "score": res["score"] - 1, "flags": res["flags"] + [f"{int(age)} days old: probably stale"]}
        out.append({**res, "id": r["reddit_post_id"], "title": r["title"], "sub": r["subreddit"], "author": r["author"],
                    "created": r["created_utc"], "comments": r["num_comments"] or 0,
                    "link": f"https://reddit.com{r['permalink']}" if r["permalink"] else ""})
    order = {"A": 0, "B": 1, "NEED": 2}
    out.sort(key=lambda x: (order[x["tier"]], -x["score"], -x["created"]))
    return out


def _cell(text: str, n: int = 80) -> str:
    return re.sub(r"\s+", " ", text or "").replace("|", "/").strip()[:n]


def build_leads_digest(leads: List[Dict[str, Any]], days: int, now: Optional[int] = None, new_ids: Optional[set] = None) -> str:
    """Markdown digest of scored leads, grouped by tier, each with the reasons and risks behind its tier."""
    now = now or int(time.time())
    date = lambda ts: time.strftime("%Y-%m-%d", time.gmtime(ts))
    counts = Counter(l["tier"] for l in leads)
    out = [f"# Lead digest — {date(now)}", "",
           f"Posts from the last {days} days in the hiring and need-help subreddits, scored by explicit rules (`src/intelligence/lead_scoring.py`). "
           f"Found: {counts['A']} A, {counts['B']} B, {counts['NEED']} NEED. Genuine leads are rare, so the rest were rejected on purpose: "
           "sellers, job seekers, roundups, non-developer roles, unreachable locations, unpaid asks and product promotions.", "",
           "- **A** — explicit hiring intent, a developer role in the title, your stack or posted pay, nothing that blocks India, and it fits you: "
           "experience you have, backend/full-stack in your stack, pay at or above your floor, remote, posted in the last 3 weeks. Reply first.",
           "- **B** — hiring intent but needs vetting or misses on fit (AI-training vendors, repeat posters, no stated stack or pay; `fit:` flags say "
           "what does not match you). Read before replying.",
           "- **NEED** — someone asking for a specific technical fix in their own words (small gig).",
           "", "Verify every lead at its source: location, pay and the poster are inferred from text and can be wrong. "
           "Never share documents or do unpaid trial work before checking the poster.", ""]
    titles = {"A": "## A — reply first", "B": "## B — vet first", "NEED": "## NEED — small technical asks"}
    for t in ("A", "B", "NEED"):
        group = [l for l in leads if l["tier"] == t]
        if not group:
            continue
        out += [titles[t], "", "| Posted | Sub | Title | Pay | Stack match | Why | Thread | Flags | Link |", "|---|---|---|---|---|---|---|---|---|"]
        for l in group:
            f = l["facts"]
            pay = f"{f['compensation']:g} {f['currency']}" if f.get("compensation") else "-"
            badge = "**NEW** " if new_ids and l["id"] in new_ids else ""
            out.append(f"| {badge}{date(l['created'])} | r/{l['sub']} | {_cell(l['title'], 78)} | {pay} | {', '.join(l['overlap'][:4]) or '-'} | "
                       f"{_cell('; '.join(l['reasons']), 70)} | {thread_cell(l)} | {_cell('; '.join(l['flags']), 60) or '-'} | {l['link']} |")
        out.append("")
    if not leads:
        out += ["No leads found in this window."]
    return "\n".join(out)
