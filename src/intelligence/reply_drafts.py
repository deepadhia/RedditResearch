"""Reply drafts: a specific, human first message for each lead, built from the post and the user's profile.

Deterministic (no LLM): the post's own words are quoted, the technical tip and the two questions come from the
problem category, and the proof-of-work line comes from config/user_profile.json. Drafts are starting points.
Anything only the user can know is left as a [bracketed placeholder]; nothing is sent anywhere.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"

CATEGORIES: Dict[str, str] = {
    "outage_rescue": r"\b(?:down|outage|crash\w*|production|deploy\w*|not\s+loading|stopped\s+working|broken|urgent|unavailable)\b",
    # manual bank-portal / batch payment work has a different fix from provider-API payment bugs, so it gets its own category
    "payouts_batch": r"\b(?:wire\s+transfers?|bank\s+portal|bank\s+transfers?|payroll|payouts?|beneficiar\w+|contractor\s+payments?|bulk\s+(?:payments?|transfers?)|ach)\b",
    "payments_billing": r"\b(?:stripe|paypal|payments?|billing|invoic\w+|checkout|subscriptions?|refunds?|razorpay|chargebacks?)\b",
    "integration_sync": r"\b(?:sync\w*|integrat\w+|api|webhooks?|connect\w*|zapier|make\.com|n8n|crm|erp|royal\s+mail|shipstation)\b",
    "spreadsheet_to_app": r"\b(?:spreadsheets?|excel|google\s+sheets|csv|copy[\s-]*past\w*|data\s+entry|by\s+hand|manual(?:ly)?)\b",
    "order_inventory": r"\b(?:inventory|orders?|stock|fulfil\w+|shipping|warehouse|3pl|sku'?s?|customs)\b",
    "reporting_dashboards": r"\b(?:reports?|reporting|dashboards?|kpis?|analytics|metrics)\b",
    "automation_workflow": r"\b(?:automat\w+|workflows?|bots?|whatsapp|chatbot|scheduled)\b",
    "scraping_data": r"\b(?:scrap\w+|extract\w*|parse|parsing|pdf|ocr|crawl\w*)\b",
}
LABELS = {"outage_rescue": "Outage / rescue", "payouts_batch": "Batch payouts / manual bank entry", "payments_billing": "Payments & billing", "integration_sync": "Integration & sync",
          "spreadsheet_to_app": "Spreadsheet to proper tool", "order_inventory": "Orders & inventory", "reporting_dashboards": "Reporting & dashboards",
          "automation_workflow": "Automation & workflows", "scraping_data": "Scraping & data extraction", "general": "General"}
_CAT_RX = {k: re.compile(v, re.I) for k, v in CATEGORIES.items()}

TIPS: Dict[str, str] = {
    "outage_rescue": "For an outage the fastest path is usually the deploy logs plus a diff of what changed since the last working release. If you can share the error output (with secrets removed) it normally narrows down quickly.",
    "payouts_batch": "Retyping the same details into a bank portal for every payment is usually automatable: first check whether your bank or payments provider supports a bulk-upload file or an API, because that turns it into one reviewed batch instead of many hand-entered forms.",
    "payments_billing": "With payments the usual culprits are retries creating duplicates and events arriving out of order, so the standard fix is idempotency keys plus storing every provider event before acting on it.",
    "integration_sync": "Sync problems like this usually come down to two things: no shared unique ID to match records across the two systems, and no retry or queue when one side is down or rejects a record.",
    "spreadsheet_to_app": "A good first step is usually not to replace the spreadsheet but to put a small form with validation in front of it, then move the heaviest tab into a database once the columns have stopped changing.",
    "order_inventory": "Cross-channel inventory and order problems are nearly always a single-source-of-truth problem: pick one system as the master and push stock and status from it on a short interval.",
    "reporting_dashboards": "If the numbers already live in two or three tools, the quickest win is a scheduled export into one table with a simple dashboard on top, rather than a new system.",
    "automation_workflow": "Automations that fail silently are usually missing error alerts and retries; a failure notification plus logging each run's input and output makes them debuggable.",
    "scraping_data": "Before building a scraper check whether the source offers an export or API; if not, store the raw pages first so parsing bugs can be fixed without downloading everything again.",
    "general": "",
}
QUESTIONS: Dict[str, List[str]] = {
    "outage_rescue": ["What changed right before it stopped (a deploy, a dependency update, a platform change)?", "Do you still have access to the code and the logs, or only the hosting dashboard?"],
    "payouts_batch": ["Which bank or payments provider do you pay from, and does it offer a bulk-upload file or an API?", "How many payments a month, and what do the failures (wrong details, returned payments) cost you?"],
    "payments_billing": ["Which provider and which step fails or goes out of sync (charge, invoice, payout, reconciliation)?", "Roughly how many transactions a month, and what does a failure cost you today?"],
    "integration_sync": ["Which two systems need to agree, and is there a shared ID (order number, email) in both?", "What happens today when one side is down or a record fails?"],
    "spreadsheet_to_app": ["How many people edit the sheet, and which part causes the errors or the time loss?", "Does anything else (accounting, shipping, a website) depend on the data in it?"],
    "order_inventory": ["Which channels and tools hold orders and stock today, and which one do you trust most?", "How many orders a day, and where does the manual step happen?"],
    "reporting_dashboards": ["Which numbers do you need weekly, and where do they live now?", "Who reads the report and what decision does it drive?"],
    "automation_workflow": ["Which tool runs it today (n8n, Zapier, scripts) and how do you find out when it fails?", "What is the one step you most want taken off your plate?"],
    "scraping_data": ["Which site or document type, and how often does it change?", "Where does the extracted data need to end up (sheet, database, another tool)?"],
    "general": ["What does the process look like today, step by step?", "What would 'fixed' look like for you, and what does the problem cost you now?"],
}


def categorize(text: str) -> str:
    """Best-fit problem category by keyword hits; outage wins ties because urgency changes the first message."""
    hits = {k: len(rx.findall(text or "")) for k, rx in _CAT_RX.items()}
    best = max(hits.items(), key=lambda kv: (kv[1], kv[0] == "outage_rescue"))
    return best[0] if best[1] else "general"


def load_profile() -> Dict[str, Any]:
    try:
        return json.loads((CONFIG_DIR / "user_profile.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def proof_of_work(text: str, profile: Dict[str, Any]) -> Optional[str]:
    """First configured proof-of-work line whose keywords appear in the text (config: profile['proof_of_work'])."""
    for item in profile.get("proof_of_work", []):
        if any(re.search(r"\b" + re.escape(k) + r"\w*", text or "", re.I) for k in item.get("keywords", [])):
            return item.get("line")
    return None


def key_fragment(body: str, limit: int = 95) -> Optional[str]:
    """A short quote from the post's most concrete sentence (a number or a pain word), cut at a word boundary."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)|https?://\S+|&#x200B;|[*_`>#]", r"\1", body or "")
    pain = re.compile(r"\b(?:manual\w*|spreadsheet|eating|keeps?|broken|fails?|bounced|stuck|down|sync|can'?t|doesn'?t|won'?t|wrong|slow|hours?|lost|losing|error\w*)\b", re.I)
    best, best_score = None, 0
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text[:1800]):
        s = re.sub(r"\s+", " ", sentence).strip(" -")
        if 40 <= len(s) <= 220:
            # the most telling sentence is the one with the most numbers and pain words, not merely the first
            score = 2 * len(re.findall(r"\d+", s)) + len(pain.findall(s))
            if score > best_score:
                best, best_score = s, score
    if not best:
        return None
    return _cut(best, limit)


def _cut(text: str, limit: int) -> str:
    """Cut at a word boundary, never mid-word."""
    if len(text) <= limit:
        return text.rstrip(" ,;:-")
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"


def _role_phrase(title: str) -> str:
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", title or "")
    t = re.split(r"\s[|–—-]\s|\s\$", t)[0]
    t = re.sub(r"^(?:hiring|looking\s+for|seeking|need(?:ed)?)[:\s]+", "", t.strip(), flags=re.I)
    return _cut(re.sub(r"\s+", " ", t).strip(" :-"), 70) or "role"


_DISPLAY = {"node": "Node.js", "express": "Express", "react": "React", "typescript": "TypeScript", "javascript": "JavaScript", "python": "Python",
            "fastapi": "FastAPI", "django": "Django", "flask": "Flask", "nextjs": "Next.js", "postgres": "PostgreSQL", "mysql": "MySQL",
            "mongodb": "MongoDB", "redis": "Redis", "aws": "AWS", "docker": "Docker", "stripe": "Stripe", "webhooks": "webhooks",
            "n8n": "n8n", "zapier": "Zapier", "playwright": "Playwright", "sql": "SQL", "llm": "LLM APIs", "rest_api": "REST APIs"}


def _intro(profile: Dict[str, Any]) -> str:
    years = profile.get("experience_years")
    tech = [t for t in ("Node.js", "TypeScript", "Python") if t in profile.get("core_technologies", [])] or ["Node.js", "Python"]
    yrs = f" ({years}+ years)" if years else ""
    return (f"I'm a backend-focused full-stack developer{yrs}, mostly {' / '.join(tech)}, building APIs, databases, payment integrations, "
            "dashboards and internal tools.")


def draft_problem(title: str, body: str, profile: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """Public reply (useful, no pitch) and a short DM for after they respond."""
    profile = profile if profile is not None else load_profile()
    text = f"{title}\n{body}"
    cat = categorize(text)
    frag = key_fragment(body)
    opener = f"The part about “{frag}” is the kind of thing that usually has a simple fix." if frag else "This usually has a simpler fix than it looks."
    tip = TIPS[cat]
    q1, q2 = QUESTIONS[cat][:2]
    public = "\n\n".join(p for p in (opener, tip, q1) if p)
    proof = proof_of_work(text, profile)
    dm = (f"Hi, I saw your post ({_role_phrase(title)}). {q1} {q2}\n\n"
          f"{_intro(profile)}{(' ' + proof) if proof else ''} If it helps I can look at how it is set up and suggest the simplest fix first, "
          f"no obligation. [your availability / how you prefer to work]")
    return {"category": cat, "label": LABELS[cat], "public_reply": public, "dm": dm}


def draft_application(title: str, body: str, overlap: List[str], pay: Optional[str], profile: Optional[Dict[str, Any]] = None,
                      company: Optional[str] = None, role: Optional[str] = None) -> Dict[str, str]:
    """Application message for an explicit hiring post (Hacker News posts pass `role` and `company` explicitly)."""
    profile = profile if profile is not None else load_profile()
    text = f"{title}\n{body}"
    role_text = f"{role} role at {company}" if role and company else f"{_role_phrase(title)} role"
    shown = [_DISPLAY.get(s, s) for s in overlap[:5]]
    stack = f" Your stack lines up with what I use day to day: {', '.join(shown)}." if shown else ""
    proof = proof_of_work(text, profile)
    if company:  # a company's job post (Hacker News): the open questions are hiring from India and the process, not a trial task
        asks = ["whether you can hire someone based in India (as a contractor or through an employer-of-record)", "what the interview process looks like"]
        if not pay:
            asks.append("the salary range for the role")
    else:
        asks = ["what the first deliverable and timeline look like", "whether it is a trial task or a longer engagement"]
        if not pay:
            asks.append("the budget or rate range")
    msg = (f"Hi, I'm interested in the {role_text}. {_intro(profile)}{stack}{(' ' + proof) if proof else ''}\n\n"
           f"Could you tell me {', '.join(asks[:-1])} and {asks[-1]}? I'm based in India (IST) and work remotely. [GitHub / portfolio link] [your availability]")
    return {"category": "application", "label": "Application", "public_reply": "", "dm": msg}


def draft_partner(title: str, body: str, tier: str, profile: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """First message to an agency / consultant with clients (PARTNER), a founder whose product needs a developer (FOUNDER), or a
    new agency (NEW). Leads with reliability, the thing their clients get burned by, and offers one small paid project first."""
    profile = profile if profile is not None else load_profile()
    items = profile.get("proof_of_work", [])
    proof = proof_of_work(f"{title} {body}", profile) or (items[0].get("line") if items else None)
    proof_txt = f" {proof}" if proof else ""
    ask_more = "Happy to share my GitHub and past work if useful. [your availability]"
    if tier == "FOUNDER":
        msg = (f"Hi, saw your post ({_cut(title, 70)}). {_intro(profile)} I can take over the parts that don't work yet and make them "
               f"production-safe (auth, data, payments, deploys) without a rewrite.{proof_txt}\n\n"
               "Could you tell me what breaks most often, what it's built with, and whether you'd want a fixed-scope fix first or ongoing help? "
               + ask_more)
    else:
        msg = (f"Hi, saw your post ({_cut(title, 70)}). {_intro(profile)} What I'd bring to your client work is the part that usually breaks "
               f"after handover: integrations, webhooks, retries and monitoring, so automations don't silently drop leads or payments.{proof_txt}\n\n"
               "Happy to start with one small paid project so you can judge the work. Could you share what a typical client build looks like "
               "(stack and size), roughly how many projects a month, the rate you have in mind, and who maintains things after handover?"
               + (" Also, are client projects already lined up, or is this ahead of the first ones?" if tier == "NEW" else "")
               + " " + ask_more)
    return {"category": "partner", "label": "Partner", "public_reply": "", "dm": msg}
