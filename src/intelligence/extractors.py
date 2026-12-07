"""Shared deterministic extractors for compensation, experience, companies, skills and geography.

Every function is pure (text in, plain data out) so the job engine, interview engine,
market command and career report all read the same facts. Extraction is conservative:
when a value cannot be tied to a unit, a role or a plausible range it is dropped rather
than guessed. Nothing here proves a number is true; these are self-reported Reddit claims.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Text normalisation
# ---------------------------------------------------------------------------

_MD_NOISE = re.compile(r"[*_`\\]|&amp;|&gt;|&lt;")


def clean_text(text: Optional[str]) -> str:
    """Strip markdown emphasis/escapes so '**9 LPA**' and '\\~38 LPA' parse like plain text."""
    if not text:
        return ""
    t = _MD_NOISE.sub("", text)
    t = t.replace("~", " ").replace("–", "-").replace("—", "-").replace("−", "-")
    t = t.replace("₹", " ₹").replace("\xa0", " ")
    return t


# ---------------------------------------------------------------------------
# Promotional / non-experience content
# ---------------------------------------------------------------------------

_PROMO = re.compile(
    r"(assured\s+placement|placement\s+(?:assistance|guarantee|support)|guaranteed\s+(?:job|placement)|"
    r"\benroll\b|\bbootcamp\b|\bcohort\b|join\s+(?:our|my)\s+(?:course|program|community|batch)|"
    r"\bpaid\s+(?:course|mentorship)\b|\bmentorship\s+program\b|\bresume\s+review\s+service|"
    r"\[\s*for\s*hire\s*\]|\bfor\s+hire\b|\bdm\s+me\s+for\b|\bwhatsapp\b.{0,20}\bgroup\b|"
    r"\bdiscount\b|\buse\s+code\b|\breferral\s+(?:code|link)\b|\bsell(?:ing)?\s+(?:referral|referrals)\b)",
    re.I,
)


def is_promotional(text: str) -> bool:
    """Coaching ads, for-hire posts and referral sales: never evidence of market pay."""
    return bool(_PROMO.search(text or ""))


# ---------------------------------------------------------------------------
# Compensation (INR, LPA)
# ---------------------------------------------------------------------------

_NUM = r"(\d{1,3}(?:\.\d{1,2})?)"
_LPA_RE = re.compile(
    r"(?<![\w.])(?:₹\s?|rs\.?\s?|inr\s?)?" + _NUM +
    r"\s?\+?\s?(?:(?:-+>?|to|→)\s?(?:₹\s?)?" + _NUM + r"\s?\+?\s?)?"
    r"(lpa|l\.p\.a|lakhs?|lacs?|lakh|l)(?![a-z0-9])",
    re.I,
)
_CRORE_RE = re.compile(r"(?<![\w.])(?:₹\s?)?(\d{1,2}(?:\.\d{1,2})?)\s?(?:cr|crores?)(?![a-z])", re.I)
_INR_MONTHLY_RE = re.compile(
    r"(?<![\w.])(?:₹\s?|rs\.?\s?|inr\s?)(\d{1,3}(?:,\d{2,3})+|\d{2,3}k|\d{4,6})\s?(?:/|per\s)?\s?(?:month|mo|pm|m)\b",
    re.I,
)
_COMP_WORDS = re.compile(
    r"\b(ctc|salary|package|lpa|offer|offered|pay|pays|paying|paid|hike|fixed|variable|compensation|income|earning|"
    r"earn|stipend|base|raise|in-hand|take[- ]home|counter|budget|total|comp|tc|negotiat\w*)\b",
    re.I,
)

# keyword families used to label what a number *is*
_EXPECTED = re.compile(
    r"(expect\w*|ask(?:ed|ing)\s+for|request(?:ed|ing)|negotiat\w*|target\w*|"
    r"want(?:s|ed|ing)?\s+(?:to\s+(?:earn|make|get|reach|switch|move|cross|hit|touch)|a\s+(?:salary|ctc|package)|[₹\d])|"
    r"looking\s+for|hoping|desired|demand(?:ed|ing)?|counter(?:ed)?(?:\s+with)?|aim(?:ing)?\s+(?:for|at)|"
    r"reach(?:ing)?|cross(?:ing)?|upskill\s+for|prepar\w+\s+for|switch(?:ing)?\s+to|should\s+i\s+ask|deserve)",
    re.I,
)
_OFFER = re.compile(
    r"(offer(?:ed|ing|s)?|received|got|budget|package\s+of|they(?:'re|\s+are)?\s+(?:giving|paying)|"
    r"matching|hr\s+(?:said|mentioned)|can\s+go\s+up\s+to|selected|(?:came|come)\s+back\s+with|"
    r"(?:gave|giving)\s+me|agreed\s+(?:to|for))",
    re.I,
)
_CURRENT = re.compile(
    r"(current(?:ly)?|present|my\s+(?:ctc|salary|pay|package)|earning|drawing|making|right\s+now|"
    r"i(?:'m|\s+am)\s+(?:on|at|with|making|drawing|earning)|"
    r"on\s+(?:a\s+)?(?:salary|ctc)|at\s+(?:a\s+)?(?:ctc|salary)|i\s+(?:get|earn)|currently\s+at|fixed\s+ctc|salary\s+is|"
    r"joined|moved\s+to|switched\s+to|now\s+at|working\s+(?:at|for|in|with|as))",
    re.I,
)
_MONTHLY_AFTER = re.compile(
    r"^\s*(?:lakhs?|lacs?|l)?\s*(?:(?:/|per\s+|a\s+|each\s+)?\s*(?:month|monthly|mo\b|pm\b)|(?:home|in[- ]hand|take[- ]home)\b)", re.I)
_MONTHLY_BEFORE = re.compile(r"monthly\s*(?:salary|income|pay|ctc|take-?home|in-?hand)?(?:\W+(?:of|is|was|around|approx\w*|about|roughly|nearly|currently))*\W*$", re.I)
_PAST = re.compile(
    r"((?:last|previous|earlier|prior|former|old)\s+(?:job|company|employer|ctc|salary|pay|role|package|org)|used\s+to|"
    r"was\s+(?:earning|making|getting|paid|drawing|on)|earned|\bex-|back\s+then|at\s+my\s+(?:last|previous)|"
    r"(?:up|down|hiked|raised|moved|jumped)\s+from|previously|prev\.?\s+(?:ctc|salary)|"
    r"started\s+(?:with|at|from)|\b20\d\d\s*[:\-]\s*(?:ctc\s*)?(?:₹\s*)?$)",
    re.I,
)
# "switch from X to Y": X is the poster's level, Y is a target. "went from X to Y": X is history, Y is the level now.
_HISTORY_VERB = r"(?:went|grew|grown|increased|jumped|moved|rose|raised|hiked|climbed|got\s+hiked)"
_FROM_BEFORE = re.compile(r"(?:\b(" + _HISTORY_VERB + r")\s+)?\bfrom\s*₹?\s*$", re.I)
_TO_BEFORE = re.compile(
    r"(?:\b(" + _HISTORY_VERB + r")\s+)?\bfrom\s+₹?\s*\d[\d.,/\-]*\s*(?:lpa|lakhs?|lacs?|l|k)?\s*(?:->|→|to)\s*₹?\s*$", re.I)
_TO_AFTER = re.compile(r"^\s*(?:lpa|lakhs?|lacs?|l)?\s*(?:->|→|to)\s*₹?\s*\d", re.I)
# "my total budget is 3 lakh" for a degree is spending, not pay
_PERSONAL_BUDGET = re.compile(r"\b(?:my|our|total|personal|own)\s+(?:total\s+)?budget\b[^.\n]{0,25}$", re.I)
_BONUS_TAIL = re.compile(r"^[^.\n]{0,30}\b(?:as|for)\s+(?:a\s+|the\s+)?(?:bonus|joining\s+bonus|variable)\b", re.I)
# a difference ("5 lac less", "hike of 3 LPA") is not a salary level
_DELTA_AFTER = re.compile(r"^\s*(?:more|less|lower|higher|below|above|extra|additional|hike|jump|raise|increase|bump|short|difference)\b", re.I)
# "4 LPA -> 6 LPA -> 10 LPA": every step except the last is history, not the poster's level
_ARROW_AFTER = re.compile(r"^\s*(?:\([^)]{0,20}\)\s*)?(?:→|->|=>|➡)")
# "currently holding Cognizant 4 LPA offer": a figure immediately followed by 'offer' is an offer
_OFFER_ADJ = re.compile(r"^\W*(?:job\s+|written\s+|verbal\s+)?offer(?!\s*(?::|\d|in\s+hand))", re.I)
# "suppose someone is earning 50-60 LPA": a hypothetical person, not the poster
_HYPOTHETICAL = re.compile(r"(?:someone|somebody|anyone|suppose|assume|imagine|let'?s\s+say)\b[^.\n]{0,70}$", re.I)
_DELTA_BEFORE = re.compile(
    r"(?:(?:hike|jump|raise|increase|bump|difference|gap|diff|extra|additional)\s*(?:of|by|is|:|=)?|"
    r"(?:up|down)\s+by|(?:reduc|cut|slash|drop|lower|increas|rais|hik)\w*\s+(?:\w+\s+){0,3}by)\s*$", re.I)
_STIPEND = re.compile(r"\b(stipend|intern(?:ship)?)\b", re.I)
# a figure that is a pay *component* (bonus, relocation...) or a non-pay expense is not salary
_COMPONENT_AFTER = re.compile(
    r"^\s*(?:per\s+annum\s+)?(?:as\s+)?(?:relocation|joining|signing|sign[- ]on|retention|variable|bonus|esops?|rsus?|unvested|vested|"
    r"performance|insurance|gratuity|incentives?|perks?)", re.I)
_COMPONENT_BEFORE = re.compile(
    r"(?:bonus|variable|relocation|joining|signing|retention|esops?|rsus?|stocks?|equity|incentive)\s*(?:/\s*\w+\s*)?(?:of|:|-|is|=|worth)?\s*$", re.I)
_EXPENSE = re.compile(
    r"\b(?:expenses?|medical|loans?|emi|rent|fees?|tuition|debt|spent|spend(?:s|ing)?|savings|bills?|deposit|premium|investment|"
    r"costs?|costing|borrow\w*|owes?|owed|bond|penalty|portfolio|net\s?worth|corpus|invested)\b", re.I)
# pay kinds that must never enter market statistics
NON_PAY_KINDS = ("stipend", "other", "past", "component", "delta")
# pay that belongs to someone other than the poster must not enter the market sample
_THIRD_PARTY = re.compile(
    r"\b(wife|husband|spouse|partner|girlfriend|boyfriend|father|dad|mother|mom|brother|sister|friend|"
    r"colleague|coworker|cousin|roommate|team\s?mate|batchmate|junior|senior\s+of\s+mine|he|she|his|her|he's|she's)(?:'s)?\b[^.\n]{0,40}$",
    re.I,
)


def _kind_for(before: str, after: str) -> str:
    """Label a pay figure as current / offer / expected / quoted using nearby words.

    The closest keyword before the figure wins; a short look-ahead handles titles such as
    '30L SDE-2 offer'. A bare 'CTC' or 'package' with no role word is 'quoted'.
    """
    if _THIRD_PARTY.search(before[-70:]) or _HYPOTHETICAL.search(before[-95:]):
        return "other"
    if _ARROW_AFTER.match(after):
        return "past"
    fm = _FROM_BEFORE.search(before)
    if fm and _TO_AFTER.match(after):
        return "past" if fm.group(1) else "current"
    tm = _TO_BEFORE.search(before)
    if tm:
        return "current" if tm.group(1) else "expected"
    best_pos, best_kind = -1, None
    for kind, rx in (("past", _PAST), ("expected", _EXPECTED), ("offer", _OFFER), ("current", _CURRENT)):
        # a target/ask only counts when it sits right next to the figure, not a sentence earlier
        window = before[-60:] if kind in ("expected", "past") else before
        offset = len(before) - len(window)
        for m in rx.finditer(window):
            if m.end() + offset > best_pos:
                best_pos, best_kind = m.end() + offset, kind
    if best_kind in (None, "current") and _OFFER_ADJ.match(after):
        return "offer"
    if best_kind:
        return best_kind
    ahead = after[:40]
    # look-ahead is for "30L SDE-2 offer" style titles; a later "expectation" is not a label for this figure
    for kind, rx in (("offer", _OFFER), ("current", _CURRENT)):
        if rx.search(ahead):
            return kind
    return "quoted"


def _in_range(v: float) -> bool:
    return 1.5 <= v <= 250.0


def extract_comp_mentions(text: Optional[str]) -> List[Dict[str, Any]]:
    """Return INR pay mentions as {lo, hi, mid, kind, raw, pos}. Values are LPA (lakh per annum).

    Ambiguous bare 'L' / 'lakh' figures are kept only when a pay word appears within 120
    characters, so '5 lakh users' or '2 L of water' are not read as salaries.
    """
    t = clean_text(text)
    if not t:
        return []
    found: List[Dict[str, Any]] = []
    used: List[Tuple[int, int]] = []

    def window_ok(s: int, e: int) -> bool:
        return bool(_COMP_WORDS.search(t[max(0, s - 120): e + 120]))

    def overlaps(s: int, e: int) -> bool:
        return any(s < ue and e > us for us, ue in used)

    def push(s: int, e: int, lo: float, hi: float, raw: str):
        before = t[max(0, s - 90): s]
        after = t[e: e + 60]
        kind = _kind_for(before, after)
        ctx = t[max(0, s - 60): e + 60]
        if _STIPEND.search(ctx):
            kind = "stipend"
        elif (_COMPONENT_AFTER.search(t[e: e + 25]) or _COMPONENT_BEFORE.search(t[max(0, s - 30): s])
              or _BONUS_TAIL.search(t[e: e + 45])):
            kind = "component"
        elif _PERSONAL_BUDGET.search(t[max(0, s - 45): s]):
            kind = "other"
        elif _DELTA_AFTER.search(t[e: e + 16]) or _DELTA_BEFORE.search(t[max(0, s - 22): s]):
            kind = "delta"
        elif _EXPENSE.search(t[max(0, s - 35): s]) or _EXPENSE.search(t[e: e + 20]):
            kind = "other"
        found.append({"lo": lo, "hi": hi, "mid": round((lo + hi) / 2, 2), "kind": kind, "raw": raw.strip(), "pos": s})
        used.append((s, e))

    for m in _LPA_RE.finditer(t):
        unit = m.group(3).lower()
        strict_unit = unit in ("lpa", "l.p.a")
        monthly = (not strict_unit) and bool(
            _MONTHLY_AFTER.match(t[m.end(): m.end() + 18]) or _MONTHLY_BEFORE.search(t[max(0, m.start() - 50): m.start()]))
        if not strict_unit and not monthly and not window_ok(m.start(), m.end()):
            continue
        lo = float(m.group(1))
        hi = float(m.group(2)) if m.group(2) else lo
        if hi < lo:
            lo, hi = hi, lo
        if monthly:  # '2.95 lakh monthly' is a monthly figure, not LPA
            lo, hi = lo * 12, hi * 12
        if _in_range(lo) and _in_range(hi) and hi <= lo * 3:
            push(m.start(), m.end(), lo, hi, m.group(0))

    for m in _CRORE_RE.finditer(t):
        if overlaps(m.start(), m.end()) or not window_ok(m.start(), m.end()):
            continue
        v = float(m.group(1)) * 100.0
        if _in_range(v) and v <= 400:
            push(m.start(), m.end(), v, v, m.group(0))

    for m in _INR_MONTHLY_RE.finditer(t):
        if overlaps(m.start(), m.end()):
            continue
        raw = m.group(1).lower().replace(",", "")
        monthly = float(raw[:-1]) * 1000 if raw.endswith("k") else float(raw)
        lpa = monthly * 12 / 100000.0
        if _in_range(lpa):
            push(m.start(), m.end(), round(lpa, 2), round(lpa, 2), m.group(0))

    found.sort(key=lambda d: d["pos"])
    return found


# ---------------------------------------------------------------------------
# Compensation (USD / other posted rates, for hiring posts)
# ---------------------------------------------------------------------------

_USD_RE = re.compile(
    r"(?<![\w])\$\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(k)?\s?\+?\s?"
    r"(?:(?:-|to)\s?\$?\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(k)?\s?\+?\s?)?"
    r"(?:usd\s?)?(?:\(?\s?(?:/|per\s|an?\s)\s?(hr|hour|h|month|mo|monthly|yr|year|annum|week|wk|day)\b|"
    r"(hourly|monthly|annually|yearly)\b|(base)\b)?",
    re.I,
)
_UNIT_MAP = {
    "hr": "hr", "hour": "hr", "h": "hr", "hourly": "hr",
    "month": "mo", "mo": "mo", "monthly": "mo",
    "yr": "yr", "year": "yr", "annum": "yr", "annually": "yr", "yearly": "yr", "base": "yr",
    "week": "wk", "wk": "wk", "day": "day",
}


def extract_usd_pay(text: Optional[str]) -> List[Dict[str, Any]]:
    """Return USD pay mentions as {lo, hi, mid, unit} with unit in hr/mo/yr/wk/day.

    A figure with no explicit unit is kept only when it carries a 'k' suffix or is >= 20000
    (then yearly). Per-clip/per-task prices and unit-less small numbers are dropped.
    """
    t = clean_text(text)
    out: List[Dict[str, Any]] = []
    for m in _USD_RE.finditer(t):
        def val(num: str, k: Optional[str]) -> float:
            v = float(num.replace(",", ""))
            return v * 1000 if k else v
        lo = val(m.group(1), m.group(2))
        # '$100-150k' : the k on the high end applies to both ends
        hi_raw, hi_k = m.group(3), m.group(4)
        hi = val(hi_raw, hi_k) if hi_raw else lo
        if hi_raw and hi_k and not m.group(2) and lo < 1000 <= hi:
            lo *= 1000
        unit_raw = (m.group(5) or m.group(6) or m.group(7) or "").lower()
        unit = _UNIT_MAP.get(unit_raw)
        tail = t[m.end(): m.end() + 14].lower()
        if not unit:
            if re.match(r"\s*(?:per|/|a|an|each)\s+(?:clip|video|task|post|article|word|project|lead|call|approved)", tail):
                continue
            if hi >= 20000 or m.group(2) or m.group(4):
                unit = "yr"
            else:
                continue
        if hi < lo:
            lo, hi = hi, lo
        plausible = {"hr": (5, 600), "mo": (300, 60000), "yr": (5000, 2000000), "wk": (50, 15000), "day": (20, 5000)}[unit]
        if not (plausible[0] <= lo and hi <= plausible[1]):
            continue
        out.append({"lo": lo, "hi": hi, "mid": (lo + hi) / 2, "unit": unit, "raw": m.group(0).strip()})
    return out


# ---------------------------------------------------------------------------
# Years of experience
# ---------------------------------------------------------------------------

_YOE_PATTERNS = [
    re.compile(r"(?<![\w.])(\d{1,2}(?:\.\d)?)\s?\+?\s?(?:yoe|y\.o\.e)\b", re.I),
    re.compile(r"(?<![\w.])(\d{1,2}(?:\.\d)?)\s?\+?\s?(?:yrs?|years?)'?\s+(?:of\s+)?(?:total\s+|relevant\s+|work\s+|professional\s+|industry\s+|software\s+|backend\s+)?exp", re.I),
    re.compile(r"\b(?:yoe|experience|exp)\s*(?:of|:|-|is|=)?\s*(\d{1,2}(?:\.\d)?)\s?\+?\s?(?:yrs?|years?)?\b", re.I),
    re.compile(r"\b(?:having|have|with|around|about|almost|nearly)\s+(\d{1,2}(?:\.\d)?)\s?\+?\s?(?:yrs?|years?)\b(?!\s+(?:gap|break|old|ago))", re.I),
]
_FRESHER = re.compile(r"\b(fresher|fresh\s+graduate|new\s+grad|campus\s+(?:placement|hire)|0\s?yoe|final\s+year)\b", re.I)


def extract_yoe(text: Optional[str]) -> Optional[float]:
    """First plausible years-of-experience figure (0-30), else 0.0 for fresher cues, else None."""
    t = clean_text(text)
    best: Optional[Tuple[int, float]] = None
    for rx in _YOE_PATTERNS:
        for m in rx.finditer(t):
            v = float(m.group(1))
            if 0 <= v <= 30 and (best is None or m.start() < best[0]):
                best = (m.start(), v)
    if best is not None:
        return best[1]
    if _FRESHER.search(t):
        return 0.0
    return None


def yoe_band(yoe: Optional[float]) -> str:
    if yoe is None:
        return "unknown"
    if yoe < 1:
        return "0-1"
    if yoe < 3:
        return "1-3"
    if yoe < 5:
        return "3-5"
    if yoe < 8:
        return "5-8"
    if yoe < 12:
        return "8-12"
    return "12+"


# ---------------------------------------------------------------------------
# Companies and tiers
# ---------------------------------------------------------------------------

TIER_TOP = "Big tech / top product & fintech"
TIER_STARTUP = "Indian product startup / unicorn"
TIER_SERVICES = "IT services / consulting"
TIER_GCC = "Banks / GCC / large MNC"
TIER_UNKNOWN = "Unspecified"

_COMPANIES: List[Tuple[str, str, str, int]] = [
    # (regex, canonical name, tier, re flags)
    (r"google|alphabet", "Google", TIER_TOP, re.I), (r"amazon|aws team", "Amazon", TIER_TOP, re.I),
    (r"microsoft", "Microsoft", TIER_TOP, re.I), (r"Meta(?:\s+Platforms)?|Facebook", "Meta", TIER_TOP, 0),
    (r"Apple", "Apple", TIER_TOP, 0), (r"netflix", "Netflix", TIER_TOP, re.I),
    (r"adobe", "Adobe", TIER_TOP, re.I), (r"atlassian", "Atlassian", TIER_TOP, re.I),
    (r"uber", "Uber", TIER_TOP, re.I), (r"nike", "Nike", TIER_TOP, re.I), (r"expedia", "Expedia", TIER_TOP, re.I),
    (r"servicenow", "ServiceNow", TIER_TOP, re.I), (r"okta", "Okta", TIER_TOP, re.I), (r"teradata", "Teradata", TIER_TOP, re.I),
    (r"optum", "Optum", TIER_GCC, re.I), (r"medtronic", "Medtronic", TIER_GCC, re.I),
    (r"salesforce", "Salesforce", TIER_TOP, re.I), (r"oracle", "Oracle", TIER_TOP, re.I),
    (r"nvidia", "Nvidia", TIER_TOP, re.I), (r"intuit", "Intuit", TIER_TOP, re.I),
    (r"paypal", "PayPal", TIER_TOP, re.I), (r"walmart", "Walmart", TIER_TOP, re.I),
    (r"goldman(?:\s+sachs)?", "Goldman Sachs", TIER_TOP, re.I), (r"d\.?\s?e\.?\s?shaw", "DE Shaw", TIER_TOP, re.I),
    (r"tower\s+research", "Tower Research", TIER_TOP, re.I), (r"rubrik", "Rubrik", TIER_TOP, re.I),
    (r"nutanix", "Nutanix", TIER_TOP, re.I), (r"Visa", "Visa", TIER_TOP, 0), (r"mastercard", "Mastercard", TIER_TOP, re.I),
    (r"razorpay", "Razorpay", TIER_STARTUP, re.I), (r"swiggy", "Swiggy", TIER_STARTUP, re.I),
    (r"zomato|eternal", "Zomato", TIER_STARTUP, re.I), (r"flipkart", "Flipkart", TIER_STARTUP, re.I),
    (r"phonepe", "PhonePe", TIER_STARTUP, re.I), (r"zepto", "Zepto", TIER_STARTUP, re.I),
    (r"CRED", "CRED", TIER_STARTUP, 0), (r"paytm", "Paytm", TIER_STARTUP, re.I),
    (r"meesho", "Meesho", TIER_STARTUP, re.I), (r"groww", "Groww", TIER_STARTUP, re.I),
    (r"myntra", "Myntra", TIER_STARTUP, re.I), (r"dream\s?11", "Dream11", TIER_STARTUP, re.I),
    (r"juspay", "Juspay", TIER_STARTUP, re.I), (r"postman", "Postman", TIER_STARTUP, re.I),
    (r"freshworks", "Freshworks", TIER_STARTUP, re.I), (r"zoho", "Zoho", TIER_STARTUP, re.I),
    (r"browserstack", "BrowserStack", TIER_STARTUP, re.I), (r"snabbit", "Snabbit", TIER_STARTUP, re.I),
    (r"sprinklr", "Sprinklr", TIER_STARTUP, re.I), (r"Ola(?:\s+Electric|\s+Krutrim)?", "Ola", TIER_STARTUP, 0),
    (r"cars24", "Cars24", TIER_STARTUP, re.I), (r"urban\s?company", "Urban Company", TIER_STARTUP, re.I),
    (r"tcs|tata\s+consultancy", "TCS", TIER_SERVICES, re.I), (r"infosys", "Infosys", TIER_SERVICES, re.I),
    (r"wipro", "Wipro", TIER_SERVICES, re.I), (r"cognizant", "Cognizant", TIER_SERVICES, re.I),
    (r"accenture", "Accenture", TIER_SERVICES, re.I), (r"hcl(?:tech)?", "HCL", TIER_SERVICES, re.I),
    (r"capgemini", "Capgemini", TIER_SERVICES, re.I), (r"ltimindtree|lti\b|mindtree", "LTIMindtree", TIER_SERVICES, re.I),
    (r"tech\s?mahindra|techm", "Tech Mahindra", TIER_SERVICES, re.I), (r"mphasis", "Mphasis", TIER_SERVICES, re.I),
    (r"Persistent(?:\s+Systems)?", "Persistent", TIER_SERVICES, 0), (r"deloitte", "Deloitte", TIER_SERVICES, re.I),
    (r"pwc|pricewaterhouse", "PwC", TIER_SERVICES, re.I), (r"kpmg", "KPMG", TIER_SERVICES, re.I),
    (r"EY|Ernst", "EY", TIER_SERVICES, 0), (r"ZS(?:\s+Associates)?", "ZS", TIER_SERVICES, 0),
    (r"IBM", "IBM", TIER_SERVICES, 0), (r"genpact", "Genpact", TIER_SERVICES, re.I),
    (r"atos", "Atos", TIER_SERVICES, re.I), (r"nagarro", "Nagarro", TIER_SERVICES, re.I),
    (r"epam", "EPAM", TIER_SERVICES, re.I), (r"thoughtworks", "Thoughtworks", TIER_SERVICES, re.I),
    (r"gartner", "Gartner", TIER_SERVICES, re.I), (r"netgear", "Netgear", TIER_GCC, re.I),
    (r"wells\s+fargo", "Wells Fargo", TIER_GCC, re.I), (r"jp\s?morgan|jpmc", "JPMorgan", TIER_GCC, re.I),
    (r"barclays", "Barclays", TIER_GCC, re.I), (r"morgan\s+stanley", "Morgan Stanley", TIER_GCC, re.I),
    (r"Citi(?:bank|group)?", "Citi", TIER_GCC, 0), (r"hsbc", "HSBC", TIER_GCC, re.I),
    (r"american\s+express|amex", "American Express", TIER_GCC, re.I), (r"deutsche\s+bank", "Deutsche Bank", TIER_GCC, re.I),
    (r"UBS", "UBS", TIER_GCC, 0), (r"siemens", "Siemens", TIER_GCC, re.I), (r"cisco", "Cisco", TIER_GCC, re.I),
    (r"Dell", "Dell", TIER_GCC, 0), (r"vmware|broadcom", "VMware/Broadcom", TIER_GCC, re.I),
]
# Deliberately absent: LinkedIn (almost always the job platform in these posts) and SAP (almost always a skill/module).
_COMPANY_RX = [(re.compile(r"(?<![\w])(?:" + rx + r")(?![\w])", fl), name, tier) for rx, name, tier, fl in _COMPANIES]
# Names that are also common nouns or tools: ignored when the surrounding words show the other meaning.
_AMBIGUOUS_CONTEXT = {
    "Oracle": re.compile(r"\b(?:pl/?sql|database|db|apex|stack|spring\s?boot|java|sql|weblogic|mysql|postgres|skills?)\b", re.I),
    "Visa": re.compile(r"\b(?:sponsorship|process|stamping|interview|application|rejection|issue|status|appointment)\b", re.I),
    "Amazon": re.compile(r"\b(?:forest|prime\s+video\s+gift|vouchers?|coupons?|gift\s+cards?|affiliate)\b", re.I),
    "Google": re.compile(r"\b(?:search(?:ed|ing)?|sheets?|forms?|colab|maps?|drive|docs?|meet|play\s+store|chrome|gemini)\b", re.I),
    "Meta": re.compile(r"\b(?:ads|data|tags?|programming|analysis|learning)\b", re.I),
}


def find_companies(text: Optional[str], all_occurrences: bool = False) -> List[Dict[str, Any]]:
    """Known companies in text as {name, tier, pos}, ordered by position.

    By default one hit per company (its first valid mention). With `all_occurrences` every mention is
    returned, which `nearest_company` needs so a later mention next to a pay figure is not missed.
    """
    t = clean_text(text)
    hits = []
    for rx, name, tier in _COMPANY_RX:
        for m in rx.finditer(t):
            amb = _AMBIGUOUS_CONTEXT.get(name)
            if amb and amb.search(t[max(0, m.start() - 30): m.end() + 30]):
                continue
            hits.append({"name": name, "tier": tier, "pos": m.start()})
            if not all_occurrences:
                break
    hits.sort(key=lambda h: h["pos"])
    return hits


def nearest_company(text: str, pos: int, radius: int = 50) -> Optional[Dict[str, Any]]:
    """Known company closest to a character position, within `radius` characters.

    The radius is tight on purpose: a company named a paragraph away is usually a different offer
    or an unrelated mention, and a wrong tier is worse than no tier.
    """
    t = clean_text(text)
    best, best_d = None, radius + 1
    for h in find_companies(t, all_occurrences=True):
        # "Company - 20 LPA" is the usual layout, so a name before the figure beats an equally near one after it
        d = abs(h["pos"] - pos) + (0 if h["pos"] <= pos else 15)
        if d < best_d:
            best, best_d = h, d
    return best


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------

# canonical name -> (group, regex). Canonical names keep the original job_engine vocabulary
# ('node', 'react', 'postgres', ...) so existing skill filters keep working.
_SKILL_SPECS: List[Tuple[str, str, str]] = [
    ("python", "language", r"python"), ("javascript", "language", r"javascript|\bjs\b|ecmascript"),
    ("typescript", "language", r"typescript"), ("java", "language", r"java(?!\s?script)"),
    ("go", "language", r"golang|\bgo\s+(?:developer|engineer|backend|lang)"), ("rust", "language", r"\brust\b"),
    ("dotnet", "language", r"\.net\b|dotnet|asp\.net|c#"), ("php", "language", r"\bphp\b"),
    ("ruby", "language", r"ruby(?:\s+on\s+rails)?|\brails\b"), ("kotlin", "language", r"kotlin"),
    ("node", "framework", r"node(?:\.?js)?"), ("express", "framework", r"express(?:\.?js)?"),
    ("nestjs", "framework", r"nest\.?js"), ("nextjs", "framework", r"next\.?js"),
    ("react", "framework", r"react(?:\.?js)?(?!\s+native)"), ("react_native", "framework", r"react\s+native"),
    ("vue", "framework", r"vue(?:\.?js)?"), ("angular", "framework", r"angular"),
    ("django", "framework", r"django"), ("fastapi", "framework", r"fastapi"), ("flask", "framework", r"flask"),
    ("spring", "framework", r"spring(?:\s?boot)?"), ("laravel", "framework", r"laravel"),
    ("postgres", "database", r"postgres(?:ql)?"), ("mysql", "database", r"mysql"),
    ("mongodb", "database", r"mongo(?:db)?"), ("redis", "database", r"redis"),
    ("sql", "database", r"\bsql\b"), ("elasticsearch", "database", r"elastic\s?search|opensearch"),
    ("dynamodb", "database", r"dynamo\s?db"), ("supabase", "database", r"supabase"), ("firebase", "database", r"firebase"),
    ("aws", "cloud", r"\baws\b|amazon\s+web\s+services"), ("gcp", "cloud", r"\bgcp\b|google\s+cloud"),
    ("azure", "cloud", r"azure"), ("docker", "cloud", r"docker"), ("kubernetes", "cloud", r"kubernetes|\bk8s\b"),
    ("terraform", "cloud", r"terraform"), ("cicd", "cloud", r"ci\s?/\s?cd|github\s+actions|jenkins"),
    ("kafka", "cloud", r"kafka"), ("linux", "cloud", r"linux"),
    ("llm", "ai", r"\bllms?\b|large\s+language\s+model|generative\s+ai|\bgen\s?ai\b|openai|\bgpt\b|anthropic|claude"),
    ("langchain", "ai", r"langchain|langgraph|llamaindex"), ("rag", "ai", r"\brag\b|vector\s+(?:db|database|search)|embeddings?"),
    ("ai_agents", "ai", r"ai\s+agents?|agentic"), ("ml", "ai", r"machine\s+learning|\bml\b|pytorch|tensorflow"),
    ("n8n", "automation", r"n8n"), ("zapier", "automation", r"zapier"), ("make_com", "automation", r"make\.com|integromat"),
    ("playwright", "automation", r"playwright|puppeteer|selenium"), ("scraping", "automation", r"scrap(?:e|er|ing)"),
    ("stripe", "payments", r"stripe"), ("razorpay", "payments", r"razorpay"), ("webhooks", "payments", r"webhooks?"),
    ("graphql", "other", r"graphql"), ("rest_api", "other", r"rest(?:ful)?\s+apis?|api\s+(?:development|integrations?|design)"),
    ("microservices", "other", r"microservices?"), ("websockets", "other", r"websockets?"),
    ("shopify", "other", r"shopify"), ("wordpress", "other", r"wordpress"),
    ("system_design", "other", r"system\s+design|\bhld\b|\blld\b"), ("dsa", "other", r"\bdsa\b|data\s+structures"),
]
_SKILL_RX = [(name, group, re.compile(r"(?<![\w.])(?:" + rx + r")(?![\w])", re.I)) for name, group, rx in _SKILL_SPECS]
SKILL_GROUPS: Dict[str, str] = {name: group for name, group, _ in _SKILL_SPECS}


def extract_skills(text: Optional[str]) -> Dict[str, List[str]]:
    """Skills grouped by type: {'all': [...], 'language': [...], 'framework': [...], ...}."""
    t = clean_text(text)
    out: Dict[str, List[str]] = {"all": []}
    for name, group, rx in _SKILL_RX:
        if rx.search(t):
            out["all"].append(name)
            out.setdefault(group, []).append(name)
    return out


# ---------------------------------------------------------------------------
# Hiring-post facts: employment, remote, geography, India eligibility
# ---------------------------------------------------------------------------

_CITIES = r"bangalore|bengaluru|hyderabad|pune|mumbai|delhi|ncr|gurgaon|gurugram|noida|chennai|kolkata|ahmedabad|jaipur|kochi"
_GEO_OPEN = re.compile(
    r"(worldwide|anywhere|global(?:ly)?|any\s+(?:time\s?zone|country|location)|work\s+from\s+anywhere|"
    r"\bindia\b|\bapac\b|asia|south\s+asia|latam.{0,30}africa|emerging\s+markets)",
    re.I,
)
_GEO_RESTRICT = re.compile(
    r"(\bus[\s-]?only\b|\bus[\s-]?based\b|\busa\s+only\b|must\s+(?:be\s+)?(?:located|based|reside|live)\s+in|"
    r"authori[sz]ed\s+to\s+work\s+in\s+the\s+(?:us|u\.s\.|uk|eu)|work\s+authori[sz]ation|us\s+citizens?|"
    r"(?:remote|hybrid|on-?site)\s*(?:\(|,|-)?\s*(?:us|usa|u\.s\.|uk|canada|eu)\b(?!.{0,15}(?:india|worldwide|anywhere))|"
    r"\bremote\s+\(?(?:us|usa)\b|\bus\s+or\s+canada\b|\bus/canada\b|\beu\s+only\b|\buk\s+only\b|"
    r"\b(?:est|pst|cst)\s+(?:hours|timezone|time\s+zone)\b|"
    r"\bremot[eo]\s+latam\b|\blatam\s+only\b|\[\s*(?:europe|eu|uk|canada|latam)\s*\]|\beurope\s+only\b|\bremote\s*[-—]?\s*europe\b)",
    re.I,
)
# "Olympia, WA" / "TX, MD, SC": US state codes after a comma. 'IN' is left out because it also reads as India.
_US_STATE = re.compile(
    r"(?:,|\()\s*(?:A[LKZR]|C[AOT]|D[EC]|FL|GA|HI|I[ADL]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\b(?!\w)")
_US_PLACE = re.compile(
    r"\b(?:nyc|sf|san\s+francisco|new\s+york|seattle|austin|boston|chicago|los\s+angeles|denver|bay\s+area|silicon\s+valley|"
    r"palo\s+alto|atlanta|miami|dallas|houston|washington\s+dc|americas|north\s+america|latam\s+only)\b", re.I)
_LOC_TAG = re.compile(r"\[\s*(?:hiring|hire)\s*\]\s*(?:\[\s*([^\]]{2,60})\s*\]|\(\s*([^)]{2,60})\s*\))", re.I)
_BRACKET_ANY = re.compile(r"\[\s*([^\]]{2,50})\s*\]")


def extract_employment_type(text: str) -> str:
    t = text.lower()
    if re.search(r"full[\s-]?time", t) and not re.search(r"part[\s-]?time", t):
        return "Full-time"
    if re.search(r"\b(contract|freelance|project[\s-]based|per\s+hour|/hr|hourly)\b", t):
        return "Contract / Freelance"
    if re.search(r"part[\s-]?time", t):
        return "Part-time"
    if re.search(r"full[\s-]?time", t):
        return "Full-time"
    return "unknown"


def extract_remote_status(text: str) -> str:
    t = text.lower()
    if re.search(r"\bremote\b|work\s+from\s+home|\bwfh\b|fully\s+distributed", t) and not re.search(r"\bnot\s+remote\b|no\s+remote", t):
        return "Remote"
    if "hybrid" in t:
        return "Hybrid"
    if re.search(r"on[\s-]?site|in[\s-]?office|onsite", t):
        return "On-site"
    return "unknown"


def extract_location(title: str, body: str) -> str:
    """Location text from title brackets first, then known city/region names; 'unknown' if none."""
    m = _LOC_TAG.search(title or "")
    if m:
        return (m.group(1) or m.group(2)).strip()[:60]
    for b in _BRACKET_ANY.findall(title or ""):
        if re.search(r"remote|india|us|usa|uk|eu|canada|worldwide|" + _CITIES, b, re.I) and not re.match(r"\s*(hiring|hire|for hire)\s*$", b, re.I):
            return b.strip()[:60]
    t = f"{title}\n{(body or '')[:1500]}"
    m = re.search(r"\b(" + _CITIES + r")\b", t, re.I)
    if m:
        return m.group(1).title()
    if re.search(r"\bindia\b", t, re.I):
        return "India"
    return "unknown"


def india_eligibility(title: str, body: str) -> str:
    """'yes' (India/worldwide named), 'restricted' (geo/work-authorisation limit), or 'unknown'.

    Heuristic over the title and the first 1500 characters of the body. An explicit
    restriction wins over a stray mention of 'India' elsewhere, unless the title itself names India.
    """
    title = title or ""
    head = f"{title}\n{(body or '')[:1500]}"
    if re.search(r"\bindia\b", title, re.I):
        return "yes"
    if _GEO_RESTRICT.search(head):
        return "restricted"
    # a US state code or US city in the title or opening, with no India/worldwide wording, means a US role
    if (_US_STATE.search(head[:400]) or _US_PLACE.search(head[:400])) and not re.search(r"\b(?:india|worldwide|anywhere|global)\b", head[:400], re.I):
        return "restricted"
    if _GEO_OPEN.search(head):
        return "yes"
    return "unknown"


_AI_EVAL = re.compile(
    r"(ai\s+(?:code\s+)?(?:review|evaluat\w*|train\w*)|code\s+review(?:er)?s?\s+for\s+ai|rlhf|llm\s+(?:evaluat\w*|train\w*)|"
    r"data\s+annotat\w*|model\s+evaluat\w*|agentic\s+coding|ai\s+(?:data\s+)?trainer|human\s+feedback)",
    re.I,
)


def is_ai_eval_gig(text: str) -> bool:
    """AI evaluation / code-review / data-annotation contract postings (a distinct hiring channel)."""
    return bool(_AI_EVAL.search(text or ""))


def infer_company_type(text: str) -> str:
    t = text.lower()
    if is_ai_eval_gig(t):
        return "ai_training_vendor"
    if re.search(r"\b(staffing|recruit(?:er|ing|ment)\s+(?:agency|firm)|on\s+behalf\s+of\s+(?:our\s+)?client)\b", t):
        return "recruiter"
    if re.search(r"\b(agency|consultancy|software\s+house)\b", t):
        return "agency"
    if re.search(r"\b(startup|start-up|seed|series\s+[a-c]|founding|early[\s-]stage|yc\b)", t):
        return "startup"
    return "unknown"


def extract_job_facts(title: str, body: str) -> Dict[str, Any]:
    """One structured record for a hiring post, used to fill job_intelligence."""
    title = title or ""
    body = body or ""
    full = f"{title}\n{body}"
    skills = extract_skills(full)
    usd = extract_usd_pay(f"{title}\n{body[:2500]}")
    inr = [c for c in extract_comp_mentions(f"{title}\n{body[:2500]}") if c["kind"] not in NON_PAY_KINDS]
    comp_value: Optional[float] = None
    comp_unit: Optional[str] = None
    if usd:
        pick = max(usd, key=lambda d: d["hi"] if d["unit"] == usd[0]["unit"] else 0)
        comp_value, comp_unit = round(pick["mid"], 2), f"USD/{pick['unit']}"
    elif inr:
        comp_value, comp_unit = inr[0]["mid"], "INR LPA"
    yoe_req = None
    m = re.search(r"(\d{1,2})\s?\+\s?(?:yrs?|years?|yoe)|(\d{1,2})\s?-\s?(\d{1,2})\s?(?:yrs?|years?|yoe)|(\d{1,2})\s?(?:yrs?|years?)\s+(?:of\s+)?exp", full, re.I)
    if m:
        if m.group(1):
            yoe_req = f"{m.group(1)}+ yrs"
        elif m.group(2):
            yoe_req = f"{m.group(2)}-{m.group(3)} yrs"
        else:
            yoe_req = f"{m.group(4)}+ yrs"
    location = extract_location(title, body)
    elig = india_eligibility(title, body)
    remote = extract_remote_status(full)
    if (elig == "unknown" and remote != "Remote" and location not in ("unknown", "India") and not re.search(_CITIES, location, re.I)
            and not re.search(r"\b(?:online|remote|worldwide|anywhere|global|flexible|virtual|wfh|distributed)\b", location, re.I)):
        elig = "restricted"  # on-site/hybrid role in a named non-Indian location ("(Online)" is not a place)
    if elig == "yes" and location == "unknown":
        location = "Worldwide/India-eligible"
    elif elig == "restricted" and "restrict" not in location.lower():
        location = f"{location} (geo-restricted)" if location != "unknown" else "geo-restricted"
    return {
        "employment_type": extract_employment_type(full),
        "remote_status": remote,
        "location": location,
        "india_eligibility": elig,
        "experience_required": yoe_req or "unknown",
        "compensation": comp_value,
        "currency": comp_unit,
        "skills": skills.get("all", []),
        "frameworks": skills.get("language", []) + skills.get("framework", []),
        "cloud": skills.get("cloud", []),
        "databases": skills.get("database", []),
        "ai": skills.get("ai", []),
        "automation": skills.get("automation", []) + skills.get("payments", []),
        "company_type": infer_company_type(full),
        "ai_eval_gig": is_ai_eval_gig(full),
    }


# ---------------------------------------------------------------------------
# Interview experiences
# ---------------------------------------------------------------------------

# Cues that the author is narrating an interview they took (past tense, named rounds, who asked what).
_INTERVIEW_STRONG = re.compile(
    r"(\binterview\s+(?:experience|exp|debrief|journey|story)\b|"
    r"\b(?:round|r)\s?[1-5]\b|\b(?:first|second|third|fourth|fifth|final|technical|managerial|hr|machine\s+coding|system\s+design|dsa|coding|culture\s+fit)\s+round\b|"
    r"\b(?:they|he|she|interviewer|hr|panel|manager|recruiter)\s+(?:then\s+|also\s+|even\s+|suddenly\s+)?(?:asked|gave|told|said|rejected|grilled|wanted|ghosted)\b|"
    r"\b(?:was|were)\s+asked\b|\basked\s+me\b|\bquestions?\s+(?:was|were|asked)\b|\bq\s?[1-9][:.)]|"
    r"\bi\s+(?:was\s+|got\s+)?(?:asked|rejected|cleared|attended|appeared|faced|gave|bombed|failed|selected|ghosted)\b|"
    r"\b(?:result|verdict|outcome|feedback)\s*[:\-]|\bgot\s+rejected\b|\brejected\s+(?:after|in|at)\b)",
    re.I,
)
# Language of someone asking for help or preparing, not reporting back. Checked on the title and opening only.
_INTERVIEW_REQUEST_HARD = re.compile(
    r"(\bwhat\s+(?:to|should\s+i|can\s+i)\s+expect\b|\bhow\s+(?:to|do\s+i|should\s+i)\s+(?:prepare|crack|clear|answer|approach)\b|"
    r"\bupcoming\b|\bcoming\s+up\b|\bpreparing\s+for\b|\bprepare\s+for\b|\btomorrow\b|"
    r"\bi\s+have\s+(?:my|an?)\s+(?:final\s+|first\s+|next\s+)?(?:\w+\s+)?(?:round|interview)\b|"
    r"\bwhat\s+(?:questions|topics)\b|\btopics\s+to\s+(?:be\s+)?prepar|\bnext\s+round\b|\bhaving\s+an?\s+interview\b|"
    r"\bconduct(?:ed|ing)\b|\bmock\s+interview\b|\binterviewing\s+(?:\w+\s+){0,3}(?:developers|candidates|engineers)\b|"
    r"\b(?:a\s+|my\s+)?(?:coworker|colleague|friend)\b)",
    re.I,
)
# Softer cues of someone asking for help. They only veto a post whose narrative signal is weak, because real
# debriefs often end with "any advice?" or mention "scheduled".
_INTERVIEW_REQUEST_SOFT = re.compile(
    r"(\banyone\b|\bhave\s+you\b|\bany\s+(?:tips|insights|suggestions|advice|guidance)\b|\b(?:tips|insights)\b|"
    r"\bwhat\s+(?:kind|type|all)\b|\bscheduled\b|\bplease\s+(?:guide|help|suggest)\b|\bguid(?:e|ance)\s+me\b|"
    r"\bneed\s+(?:help|guidance|tips|advice|suggestions?)\b|\bcan\s+(?:you|someone)\s+(?:share|tell|help)\b|"
    r"\bcould\s+you\s+(?:please\s+)?share\b|\bin\s+(?:\d+\s+|a\s+few\s+)?(?:hours?|days?)\b|\bnext\s+week\b|"
    r"\bquery\s+regarding\b|\bwould\s+love\s+to\s+(?:hear|know|connect)\b|\bshare\s+(?:ur|your)\s+experience\b)",
    re.I,
)
STRONG_NARRATIVE = 6
_REJECT_RE = re.compile(
    r"(?:rejected|rejection|didn'?t\s+(?:make\s+it|clear)|not\s+selected|failed)[^.\n]{0,40}?"
    r"(?:because|due\s+to|since|as|reason|feedback|said)[^.\n]{0,120}",
    re.I,
)


def interview_signal(title: str, body: str) -> int:
    """Count of first-hand interview-narrative cues (0 means career-advice or ad, not a debrief)."""
    return len(_INTERVIEW_STRONG.findall(f"{title}\n{body or ''}"))


def interview_request(title: str, body: str, signal: Optional[int] = None) -> bool:
    """True when the title or opening reads as a question/preparation request rather than a report.

    Hard cues (what to expect, upcoming, someone else's interview) always count. Soft cues
    (anyone, scheduled, need advice) count only when the narrative signal is below STRONG_NARRATIVE.
    """
    head = f"{title}\n{(body or '')[:250]}"
    if _INTERVIEW_REQUEST_HARD.search(head):
        return True
    if signal is None:
        signal = interview_signal(title, body)
    return signal < STRONG_NARRATIVE and bool(_INTERVIEW_REQUEST_SOFT.search(head))


def extract_interview_facts(title: str, body: str) -> Dict[str, Any]:
    full = f"{title}\n{body or ''}"
    comps = extract_comp_mentions(full)
    comp_parts = []
    seen = set()
    for c in comps:
        if c["kind"] in NON_PAY_KINDS:
            continue
        key = (c["kind"], c["mid"])
        if key in seen:
            continue
        seen.add(key)
        label = c["kind"] if c["kind"] != "quoted" else "stated"
        val = f"{c['lo']:g}-{c['hi']:g}" if c["hi"] != c["lo"] else f"{c['lo']:g}"
        comp_parts.append(f"{label}:{val} LPA")
    yoe = extract_yoe(full)
    # the company in the title is the one the debrief is about; fall back to the body
    companies = find_companies(title) or find_companies(full)
    rej = _REJECT_RE.search(clean_text(full))
    sig = interview_signal(title, body)
    return {
        "yoe": yoe,
        "company": companies[0]["name"] if companies else None,
        "company_tier": companies[0]["tier"] if companies else TIER_UNKNOWN,
        "compensation_discussed": " | ".join(comp_parts[:4]) or None,
        "rejection_reason": rej.group(0).strip()[:200] if rej else None,
        "skills": extract_skills(full).get("all", []),
        "signal": sig,
        "request": interview_request(title, body, sig),
        "promotional": is_promotional(full),
    }
