"""Consultative Prospecting & Decision Engine.
Finds posts that merit buyer review, matches them to possible playbooks, and
calculates explicitly hypothetical effort and pricing scenarios.
"""
import re
import time
import uuid
import logging
from typing import Dict, Any, List, Optional, Tuple
from src.storage.repository import Repository
from src.pipeline.filter_heuristic import HeuristicFilter

logger = logging.getLogger(__name__)

# Proposed playbooks. Prices and effort ranges are assumptions until validated.
PLAYBOOKS = {
    "PLAYBOOK_1_SYSTEMS_OVERHAUL": {
        "name": "Multi-Channel Messaging & API Resilience",
        "description": "Consolidating chaotic outreach channels and fixing rate limits, banned numbers, and proxy crashes.",
        "keywords": [
            r"\bwhatsapp\b", r"\bbanned?\b", r"\bproxy\b", r"\brate[-\s]limit\b",
            r"\bchurn\b", r"\bmulti[-\s]channel\b", r"\bdiscord\b", r"\bdeliverability\b",
            r"\botp\b", r"\bunsubscribe\b", r"\bspam\b"
        ],
        "acquisition_hours": (10, 15),
        "sales_hours": (6, 10),
        "implementation_hours": (40, 60),
        "ongoing_hours": (6, 10),
        "maintenance_burden": "MEDIUM",
        "setup_price": (3000.0, 12000.0),
        "recurring_price": 1500.0,
        "base_impact": "Prevents catastrophic customer churn ($20k-$400k/yr) and stops business number bans.",
        "diagnostic_template": (
            "The root failure isn't the AI model—it's message dispatch topology. Blasting across multiple unverified channels "
            "triggers Meta's spam scoring and proxy rotation crons. Collapsing the stack down to two resilient webhooks "
            "(WhatsApp Evolution API + Email) with a PostgreSQL queue and behavioral trigger logic eliminates number bans "
            "and cuts unsubscribe churn in half."
        )
    },
    "PLAYBOOK_2_PRIVATE_AI_OFFICE": {
        "name": "Private Executive / Household AI System",
        "description": "Local-first document processing, calendar orchestration, and meeting notes without cloud privacy leaks.",
        "keywords": [
            r"\bprivacy\b", r"\blocal\s+llm\b", r"\bollama\b", r"\blm\s+studio\b",
            r"\bmac\s+mini\b", r"\bfamily\b", r"\bhousehold\b", r"\bsensitive\b",
            r"\bnda\b", r"\bmeeting\s+notes\b", r"\bnotion\b"
        ],
        "acquisition_hours": (2, 4),
        "sales_hours": (1, 3),
        "implementation_hours": (14, 20),
        "ongoing_hours": (2, 4),
        "maintenance_burden": "LOW",
        "setup_price": (1000.0, 2500.0),
        "recurring_price": 350.0,
        "base_impact": "Secures sensitive legal/financial documents while automating executive workflows.",
        "diagnostic_template": (
            "Cloud LLMs present continuous compliance and privacy exposure for sensitive files. A resilient local architecture "
            "uses a Mac mini running Ollama for on-prem document embeddings, bridged via deterministic Node/TypeScript scripts "
            "to Notion and Google Workspace, with strict encryption boundaries."
        )
    },
    "PLAYBOOK_3_SPREADSHEET_TO_SAAS": {
        "name": "Spreadsheet-to-SaaS Operational Portal",
        "description": "Replacing manual Excel sheets and paper forms in niche industries with a dedicated web dashboard.",
        "keywords": [
            r"\bexcel\b", r"\bspreadsheet\b", r"\bsheets\b", r"\bpaper\s+logs?\b",
            r"\bmanual\s+tracking\b", r"\binventory\b", r"\bfarm\b", r"\baquaculture\b",
            r"\bcontractor\b", r"\binvoicing\b", r"\bquote\b"
        ],
        "acquisition_hours": (6, 10),
        "sales_hours": (3, 5),
        "implementation_hours": (20, 30),
        "ongoing_hours": (2, 4),
        "maintenance_burden": "LOW",
        "setup_price": (800.0, 2000.0),
        "recurring_price": 400.0,
        "base_impact": "Eliminates daily human data entry errors and serves as the foundation for a vertical micro-SaaS.",
        "diagnostic_template": (
            "Managing operational logs in Excel creates data silos and human transcription errors. Replacing it with a "
            "typed React + Node.js portal backed by PostgreSQL centralizes stock, reporting, and compliance into a single dashboard, "
            "saving hours daily and allowing seamless hardware/sensor API integration."
        )
    },
    "PLAYBOOK_4_LEAD_TRIAGE_PIPELINE": {
        "name": "High-Urgency SMB Lead Intake & Triage",
        "description": "Instant webhook lead intake, duplicate suppression, AI urgency scoring, and instant SMS routing.",
        "keywords": [
            r"\bleads?\b", r"\blead\s+follow-?up\b", r"\bslow\s+response\b", r"\bhvac\b",
            r"\bplumber\b", r"\bdental\b", r"\bintake\b", r"\bqualif(?:y|ication)\b",
            r"\blost\s+leads?\b", r"\bbooking\b", r"\bform\s+submission\b"
        ],
        "acquisition_hours": (3, 5),
        "sales_hours": (2, 4),
        "implementation_hours": (10, 16),
        "ongoing_hours": (2, 4),
        "maintenance_burden": "LOW",
        "setup_price": (800.0, 1500.0),
        "recurring_price": 300.0,
        "base_impact": "Recovers $3k-$15k lost contractor jobs by reducing lead response latency from hours to 60 seconds.",
        "diagnostic_template": (
            "78% of service customers hire the first responder. Web leads sitting in email inboxes for hours result in lost revenue. "
            "An intake webhook with payload validation, AI urgency classification (emergency vs routine), and an instant SMS "
            "trigger to the on-call tech routes hot leads in under 60 seconds while cleanly syncing state to your CRM."
        )
    },
    "PLAYBOOK_5_DISCRETE_BACKEND_FIX": {
        "name": "High-Priority API & Backend Defect Fix",
        "description": "Solving discrete, high-urgency backend bugs (Stripe webhook drops, Postgres connection pool exhaustion, Redis rate limiters).",
        "keywords": [
            r"\bstripe\b", r"\bwebhook\b", r"\bconcurrency\b", r"\bpostgres\b",
            r"\bslow\s+query\b", r"\bconnection\s+pool\b", r"\bdatabase\s+lock\b",
            r"\bapi\s+error\b", r"\b500\s+error\b", r"\bsync\s+error\b"
        ],
        "acquisition_hours": (1, 3),
        "sales_hours": (1, 2),
        "implementation_hours": (6, 12),
        "ongoing_hours": (0, 1),
        "maintenance_burden": "LOW",
        "setup_price": (300.0, 800.0),
        "recurring_price": 0.0,
        "base_impact": "Immediately unblocks broken revenue processing or core product functionality.",
        "diagnostic_template": (
            "The root cause in webhook drops under load is lack of idempotency and unbuffered synchronous DB writes. "
            "Implementing a fast Redis queue with exponential retry backoff and unique idempotency keys guarantees "
            "zero dropped events without overloading Postgres."
        )
    },
    "PLAYBOOK_6_DATA_PIPELINE_ORCHESTRATION": {
        "name": "Automated Data Scraping & Sync Pipeline",
        "description": "Replacing manual copying or brittle scrapers with resilient scheduled data sync into internal tools.",
        "keywords": [
            r"\bscrap(?:ing|e)?\b", r"\bcompetitor\b", r"\bmonitoring\b", r"\bsync\b",
            r"\bgoogle\s+sheets\b", r"\bairtable\b", r"\bdata\s+pipeline\b", r"\bcatalog\b",
            r"\bpricing\s+update\b"
        ],
        "acquisition_hours": (3, 6),
        "sales_hours": (2, 3),
        "implementation_hours": (12, 20),
        "ongoing_hours": (2, 4),
        "maintenance_burden": "LOW",
        "setup_price": (600.0, 1500.0),
        "recurring_price": 250.0,
        "base_impact": "Automates daily competitive data gathering and eliminates manual copy-paste overhead.",
        "diagnostic_template": (
            "Brittle browser scripts fail whenever DOM classes change. A resilient scraper uses direct headless API reverse-engineering "
            "or proxy rotation with schema validation before piping into PostgreSQL/Sheets, alerting only on structural failures."
        )
    },
    "PLAYBOOK_7_AI_APP_RESCUE": {
        "name": "AI-Built App Production Hardening & Rescue",
        "description": "Fixing auth, Supabase/Postgres RLS, Stripe checkout, and deployment bugs on Lovable, Bolt, Replit, or Cursor apps.",
        "keywords": [
            r"\blovable\b", r"\breplit\b", r"\bbolt\b", r"\bvibe\s*cod(?:ed|ing)\b",
            r"\bsupabase\b", r"\brls\b", r"\bauth\b", r"\bdeploy(?:ment|ing)?\b",
            r"\bstripe\b", r"\bproduction\b", r"\bcheckout\b"
        ],
        "acquisition_hours": (2, 4),
        "sales_hours": (1, 2),
        "implementation_hours": (4, 10),
        "ongoing_hours": (1, 2),
        "maintenance_burden": "LOW",
        "setup_price": (150.0, 500.0),
        "recurring_price": 150.0,
        "base_impact": "Takes stuck AI-generated prototypes into secure, paying production apps.",
        "diagnostic_template": (
            "AI builders generate UI quickly but routinely miss Stripe webhook verification, Supabase row-level security (RLS), "
            "and server-side state validation. Auditing the backend routes and locking down the DB schema fixes the loop cleanly."
        )
    }
}

# A generic technology mention is insufficient to claim a matching offer.
PLAYBOOK_ANCHORS = {
    "PLAYBOOK_1_SYSTEMS_OVERHAUL": r"whatsapp|messaging|multi.channel|deliverability|rate.limit|banned number",
    "PLAYBOOK_2_PRIVATE_AI_OFFICE": r"local llm|ollama|lm studio|mac mini|private ai|household",
    "PLAYBOOK_3_SPREADSHEET_TO_SAAS": r"spreadsheet|excel|google sheets|paper logs|inventory",
    "PLAYBOOK_4_LEAD_TRIAGE_PIPELINE": r"lead follow.up|lead intake|lead routing|lost leads|missed leads|booking requests|hvac|plumb",
    "PLAYBOOK_5_DISCRETE_BACKEND_FIX": r"stripe|webhook|concurrency|postgres|slow query|database lock|api error",
    "PLAYBOOK_6_DATA_PIPELINE_ORCHESTRATION": r"scrap|data sync|competitor|catalog sync|pricing update",
    "PLAYBOOK_7_AI_APP_RESCUE": r"lovable|replit|bolt(?:\.new)?|vibe.cod|cursor",
}

# Empirical Micro-Architecture Proof-of-Work (PoW) Blueprints
MICRO_ARCHITECTURE_BLUEPRINTS = {
    "LEAD_TRIAGE": {
        "title": "Automated Lead Intake & Instant SMS/Slack Dispatch Pipeline",
        "diagram": (
            "[Lead Source: Web Form / Ad / Email]\n"
            "   │ (Webhook with HMAC verification)\n"
            "   ▼\n"
            "[Fastify / Node API: Idempotency Check in Redis]\n"
            "   │ (Queue worker / AI Urgency Qualification)\n"
            "   ▼\n"
            "[Transactional PostgreSQL + Instant Twilio SMS / Slack Alert to On-Call Tech]"
        ),
        "steps": [
            "Ingestion & Idempotency: Webhook receiver validating HMAC signatures and enforcing Redis duplicate suppression (zero double-messages).",
            "Urgency Classification & Routing: Async worker running payload normalization and urgency scoring (<60s latency).",
            "Reliability Guard & CRM Sync: Dual-write to transactional PostgreSQL and instant SMS/Slack dispatch with automatic retry backoff."
        ]
    },
    "DATA_PIPELINE": {
        "title": "Headless Scraping & Structured Enrichment Pipeline",
        "diagram": (
            "[Target Site / Directory / Registry]\n"
            "   │ (Headless Playwright cluster with residential proxy rotation)\n"
            "   ▼\n"
            "[Normalization Engine: Pydantic Schema Validation & Deduplication]\n"
            "   │ (Structured batch write)\n"
            "   ▼\n"
            "[PostgreSQL Database / Auto-Generated Clean CSV / S3 Delivery]"
        ),
        "steps": [
            "Resilient Extraction: Headless worker pool with rotating residential proxies and exponential backoff to handle rate limits and dynamic rendering.",
            "Schema Enforcement & Deduplication: Strict Pydantic model validation with content hashing to drop duplicates and malformed records.",
            "Structured Delivery: Direct transactional loading into PostgreSQL with automated export to Google Sheets, CSV, or S3 bucket."
        ]
    },
    "ECOMMERCE_SYNC": {
        "title": "E-Commerce / Shopify Multi-Platform Bi-Directional Sync",
        "diagram": (
            "[Shopify / WooCommerce Webhook (Orders/Inventory)]\n"
            "   │ (Signature verification & Redis queue)\n"
            "   ▼\n"
            "[Transformation Worker: Rate-Limited Batch Adapter]\n"
            "   │ (Idempotency key enforcement)\n"
            "   ▼\n"
            "[QuickBooks / ERP / Warehouse API + Dead-Letter Fallback Alert]"
        ),
        "steps": [
            "Event Capture: Shopify/WooCommerce webhook listener with HMAC verification and Redis buffering to handle flash sale traffic spikes.",
            "Payload Transformation & Reconciliation: State machine reconciling SKUs, stock levels, and order IDs against QuickBooks/ERP APIs.",
            "Dead-Letter Queue (DLQ): Automated failure capture with Slack/email alerting so no order is ever silently lost."
        ]
    },
    "N8N_RELIABILITY": {
        "title": "n8n / Meta Webhook Reliability & Error Monitoring Guard",
        "diagram": (
            "[Trigger Webhook / CRM Lead Event]\n"
            "   │\n"
            "   ▼\n"
            "[n8n Core Flow] ──(Status Webhook Hook)──> [Monitor Node]\n"
            "   │                                           │\n"
            "   ▼                                           ▼\n"
            "[Target Output]                    [Telegram / Sentry Urgent Alert]"
        ),
        "steps": [
            "Asynchronous Status Monitoring: Catching 200-OK false positives by listening to Meta/CRM delivery status webhooks instead of fire-and-forget triggers.",
            "Failure Isolation: Quarantine broken lead payloads in PostgreSQL with instant Telegram/Slack error dispatch containing exact error traces.",
            "Auto-Healing & Retry: Replay failed webhook events with 1 click without manual re-entry."
        ]
    },
    "BACKEND_FIX": {
        "title": "Resilient PostgreSQL & Queue Concurrency Architecture",
        "diagram": (
            "[High-Volume Concurrent API Requests]\n"
            "   │\n"
            "   ▼\n"
            "[Redis Rate-Limiter & Token Bucket]\n"
            "   │ (BullMQ / Celery Async Worker Queue)\n"
            "   ▼\n"
            "[PostgreSQL with Connection Pooling (PgBouncer) & Row-Level Locking]"
        ),
        "steps": [
            "Concurrency Throttling: Redis-backed token bucket to protect backend endpoints from burst starvation.",
            "Database Connection Shield: PgBouncer transaction pooling to prevent PostgreSQL connection exhaustion.",
            "Optimistic / Row Locking: Atomic database transactions with idempotency keys to completely eliminate race conditions."
        ]
    }
}

# Operational Pain Markers
PAIN_REGEX = re.compile(
    r"\b(struggl(?:e|ing)|headache|bottleneck|frustrat(?:ed|ing)|manual(?:ly)?\b|"
    r"time-consuming|bleeding|lost\s+leads?|broken|stuck|fail(?:ing|ed)?|bug|blocks?|"
    r"wasting\s+time|can't\s+scale|tired\s+of|spreadsheet\s+hell|burn(?:ed|ing)?\s+out)\b",
    re.IGNORECASE
)

# Maker Showcase / Case Study / Brag Disqualifiers ("I built" vs "Looking for")
SHOWCASE_TITLE_REGEX = re.compile(
    r"(?:^(?:how\s+)?\$?\d+(?:\.\d+)?[kKmM]?\s+(?:automation|mrr|arr)\b|"
    r"^\$?\d+(?:\.\d+)?[kKmM]?\s+mrr\b|"
    r"^(?:built|created|launched|made|shipped|automated)\s+(?:a|an|this|my|our)\b|"
    r"^(?:spent\s+\d*\s*(?:days|hours|weeks|months)\s+building)\b|"
    r"^(?:beginner\s+how-to|how-to:|guide:|your\s+business\s+doesn't\s+need|got\s+a\s+business\s+idea\s+but\s+no\s+tech)\b|"
    r"\b(?:i|we)\s+(?:build|built|create|created|launched|made|shipped|tested|sent|automated|found\s+\d+|read\s+\d+-star)\b|"
    r"\bhere\s+are\s+the\s+(?:actual\s+)?results\b|"
    r"\bfinally\s+got\s+my\s+first\s+paying\b|"
    r"\b(?:1st|first)\s+\d+\s+redditors\b|"
    r"\b(?:\[showoff\]|\[launch\]|roast\s+my|critique\s+(?:my|pricing)|lifetime\s+deal|waitlist|early\s+access)\b|"
    r"\b\d+\s+(?:saas|micro-?saas|startup|boring)\s+ideas\b|"
    r"\banalyzing\s+\d+\s+(?:distinct\s+)?(?:b2b\s+)?workflows\b|"
    r"\bwall\s+street\s+is\s+comparing\b)",
    re.IGNORECASE
)

NON_TECH_HIRING_REGEX = re.compile(
    r"\b(?:appointment\s+setter|dm\s+setter|sales\s+fellow|cold\s+call(?:er|ing)s?|sales\s+closer|commission[-\s]only|"
    r"b2b\s+lead\s+generation\s+specialist|freelance\s+marketing|social\s+media\s+manager|video\s+editor)\b",
    re.IGNORECASE
)

TECH_HIRING_MARKER_REGEX = re.compile(
    r"\b(?:developer|engineer|programmer|software|api|webhook|n8n|zapier|make\.com|"
    r"node\.?js|typescript|python|fastapi|django|flask|react|postgres|sql|scraper|automation|integration|portal|dashboard|cto)\b",
    re.IGNORECASE
)

SHOWCASE_BODY_REGEX = re.compile(
    r"\b(?:check\s+out\s+(?:my|our)\s+(?:app|tool|saas|extension|product)|"
    r"i\s+(?:built|created|launched)\s+(?:a|an|this)\s+(?:app|tool|saas|extension|bot|system|program)|"
    r"try\s+it\s+(?:for\s+)?free|sign\s+up\s+for\s+(?:my|our)\s+(?:waitlist|beta|newsletter)|"
    r"my\s+first\s+paying\s+customer)\b",
    re.IGNORECASE
)

# Solution-Seeking / Help-Seeking / Buyer Intent Qualifiers
BUYER_SEEKING_REGEX = re.compile(
    r"\b(how\s+(?:do|can|should|would)\s+(?:i|we|you)|"
    r"anyone\s+(?:know|recommend|use|tried|have\s+a)|"
    r"looking\s+for|is\s+there\s+(?:a|any)\s+(?:tool|software|way|script|solution|app|plugin)|"
    r"what(?:'s|\s+is)\s+the\s+best|alternative\s+to|switching\s+from|migrating\s+(?:from|to)|"
    r"need\s+(?:a|an|help|someone|advice|recommendations?)|"
    r"willing\s+to\s+pay|budget\s+(?:is|of)|stuck\s+(?:on|with)|"
    r"trying\s+to\s+(?:automate|connect|sync|fix|integrate|replace)|"
    r"can(?:'t|\s+not)\s+get\s+.{1,40}\s+to\s+work|"
    r"help\s+me\s+(?:fix|build|automate|connect)|any\s+suggestions)\b",
    re.IGNORECASE
)

# A question about a market is not evidence that its author has the problem.
# Check the opening of the post: long newsletters often quote buyer language later on.
RESEARCH_OR_NEWS_REGEX = re.compile(
    r"\b(?:weekly|this week's|news recap|top .{0,30} news stories|newsletter|"
    r"market research|researching|exploring a problem|trying to understand|"
    r"curious how (?:others?|you|people)|i(?:'ve| have) been looking into|"
    r"what do (?:other|you|people) (?:businesses|owners|teams)|"
    r"looking for honest feedback on (?:my|an) idea|"
    r"want to validate the (?:core )?problem|"
    r"(?:trying|working) to (?:validate|understand) (?:the|this|a) (?:problem|market))\b",
    re.IGNORECASE,
)
NON_BUYER_TITLE_REGEX = re.compile(
    r"\b(?:i (?:built|made|launched|vibe.coded|asked|tested)\b|"
    r"here(?:'s| is| are) (?:what|how|my)|lessons? (?:i|we) learned|"
    r"case study|news recap|top .{0,30} news stories|"
    r"^how \$[\d,]+|my first paying customer|^tested my\b|"
    r"^i(?: have|'ve) built\b|^freelancers:\s*how do you\b|"
    r"\b(?:i (?:finally )?built|i audited)\b|"
    r"\b(?:i can build|looking for freelance projects|open availability|"
    r"for your next idea|hire me|jobs posted this week|jobs across|job roundup)\b|"
    r"\bhow we solved\b|"
    r"(?:marketing|outreach|sales) partners?|head of marketing)\b",
    re.IGNORECASE,
)
OWNED_PAIN_REGEX = re.compile(
    r"\b(?:we|our|us|my|i)\b.{0,110}?\b(?:struggl\w*|stuck|broken|"
    r"fail\w*|los\w*|miss\w*|manual\w*|slow|need\w*|can't|cannot|"
    r"problem|issue|bottleneck|error\w*|spend\w*|wast\w*|"
    r"looking for|trying to (?:fix|automate|connect|sync|replace))\b",
    re.IGNORECASE | re.DOTALL,
)
EXPLICIT_TECH_HIRING_REGEX = re.compile(
    r"\[(?:hiring|paid)\]|\b(?:hiring|need|seeking|looking for)\b.{0,70}?"
    r"\b(?:developer|engineer|consultant|freelancer|contractor|someone to (?:build|fix|integrate))\b",
    re.IGNORECASE,
)
TITLE_PROBLEM_REGEX = re.compile(
    r"\b(?:broken|fail\w*|stuck|error\w*|bug|slow|manual|miss\w*|"
    r"los\w*|problem|issue|bottleneck|help|how (?:do|can|should)|"
    r"is there a way|alternatives?|confused|tired|struggl\w*)\b|\?",
    re.IGNORECASE,
)
TITLE_WORKFLOW_REGEX = re.compile(
    r"\b(?:app|software|tool|workflow|api|webhook|crm|spreadsheet|excel|"
    r"database|integration|automation|site|website|checkout|booking|"
    r"inventory|invoice|lead|quickbooks|shopify|lovable|n8n|"
    r"supplier|warehouse|hvac|contractor|payment|data)\b",
    re.IGNORECASE,
)


def assess_buyer_signal(title: str, body: str) -> Optional[Dict[str, str]]:
    """Return a traceable buyer signal, or None for discussion and seller content.

    This is a conservative gate. Passing it means 'worth reviewing', not verified
    identity, budget, willingness to pay, or a confirmed sale.
    """
    opening = f"{title}\n{body[:900]}".replace("’", "'")
    if NON_BUYER_TITLE_REGEX.search(title.replace("’", "'")):
        return None
    if re.search(r"^\s*(?:case study|industry:|what we built)", body[:200], re.IGNORECASE):
        return None
    if RESEARCH_OR_NEWS_REGEX.search(opening):
        return None
    if (EXPLICIT_TECH_HIRING_REGEX.search(title)
            and TECH_HIRING_MARKER_REGEX.search(title)):
        return {"signal_type": "DIRECT_REQUEST", "evidence_excerpt": title[:240]}
    match = OWNED_PAIN_REGEX.search(opening)
    if match and TITLE_PROBLEM_REGEX.search(title) and TITLE_WORKFLOW_REGEX.search(title):
        return {"signal_type": "FIRST_PERSON_PAIN", "evidence_excerpt": opening[max(0, match.start()-40):match.end()+100].strip()[:240]}
    return None

VERTICAL_BUYER_SUBS = {
    "smallbusiness", "entrepreneur", "sweatystartup", "shopify", "ecommerce",
    "quickbooks", "accounting", "bookkeeping", "msp", "logistics", "realestate",
    "hubspot", "salesforce", "crm", "contractor", "hvac", "plumbing",
    "b2b_sales", "leadgeneration", "lovable", "replit", "vibecoding"
}
BUILDER_HEAVY_SUBS = {"saas"}
COMMERCIAL_SUBREDDITS = sorted(
    VERTICAL_BUYER_SUBS | BUILDER_HEAVY_SUBS | {
        "n8n", "nocode", "forhire", "developers_hire", "hiredev",
        "javascriptjobs", "remotejs", "webdeveloperjobs", "pythonjobs"
    }
)

# Out-of-Scope markers (mobile app, computer vision, heavy ML model training, etc.)
OUT_OF_SCOPE_REGEX = re.compile(
    r"\b(flutter|dart|swift|kotlin|ios\s+app|android\s+app|computer\s+vision|unity|blender|"
    r"pytorch|tensorflow|model\s+training|ml\s+research|deep\s+learning\s+research)\b",
    re.IGNORECASE
)

class ProspectingEngine:
    """Evaluates business operational friction and matches to repeatable sales playbooks."""

    def __init__(self, repo: Optional[Repository] = None):
        self.repo = repo or Repository()
        self.heuristic = HeuristicFilter()

    def evaluate_post(self, post: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Evaluates a raw post for business pain and playbook fit. Returns Prospect record or None."""
        title = post.get("title", "")
        body = post.get("body", "")
        full_text = f"{title}\n{body}"
        text_lower = full_text.lower()
        sub = post.get("subreddit", "")

        # 1. Reject vendor noise / [For Hire] listings immediately
        is_vendor, _ = self.heuristic.is_vendor_noise(title, body)
        if is_vendor or "for hire" in title.lower():
            return None

        # 1b. Reject indie-hacker showcases, present-tense service pitches, guides, and case-study brags
        clean_title_for_check = title.lstrip("*_~` ")
        if SHOWCASE_TITLE_REGEX.search(clean_title_for_check) or SHOWCASE_BODY_REGEX.search(body[:400]):
            return None

        # 2. Reject out of scope technology and non-technical sales/marketing hires
        if OUT_OF_SCOPE_REGEX.search(text_lower):
            return None
        if NON_TECH_HIRING_REGEX.search(clean_title_for_check) and not TECH_HIRING_MARKER_REGEX.search(text_lower):
            return None

        # 3. Check for genuine operational pain + solution-seeking / hiring buyer intent
        pain_matches = PAIN_REGEX.findall(text_lower)
        buyer_signal = assess_buyer_signal(title, body)
        if buyer_signal is None:
            return None
        is_hiring = buyer_signal["signal_type"] == "DIRECT_REQUEST"
        if is_hiring and re.search(r"\b(?:full.time|permanent|salary|equity.only|profit.share)\b",
                                   f"{title}\n{body[:400]}", re.IGNORECASE):
            return None  # Career roles belong in the direct-request feed.
        if is_hiring and not TECH_HIRING_MARKER_REGEX.search(text_lower):
            is_hiring = False
        is_seeking = buyer_signal["signal_type"] == "FIRST_PERSON_PAIN"

        sub_lower = sub.lower()
        is_vertical_buyer = sub_lower in VERTICAL_BUYER_SUBS
        is_commercial_sub = sub_lower in {s.lower() for s in COMMERCIAL_SUBREDDITS}

        if not pain_matches and not is_hiring:
            return None
        if not is_commercial_sub and not is_hiring:
            return None

        # Require explicit help-seeking / hiring intent for builder-heavy subs (r/SaaS, r/micro_saas)
        # and require at least seeking, hiring, or strong multi-signal vertical pain elsewhere
        if sub_lower in BUILDER_HEAVY_SUBS and not (is_hiring or is_seeking):
            return None
        if not is_hiring and not is_seeking and not (is_vertical_buyer and len(pain_matches) >= 2):
            return None

        # 4. Match against playbooks
        best_playbook_key = None
        highest_score = 0.0

        focus_text = f"{title}\n{body[:900]}".lower()
        for p_key, p_info in PLAYBOOKS.items():
            if not re.search(PLAYBOOK_ANCHORS[p_key], focus_text, re.IGNORECASE):
                continue
            matches = 0
            for kw in p_info["keywords"]:
                if re.search(kw, focus_text):
                    matches += 1
            if matches > highest_score:
                highest_score = matches
                best_playbook_key = p_key

        if not best_playbook_key or highest_score < 2:
            return None

        playbook = PLAYBOOKS[best_playbook_key]
        confidence = min(0.95, round(0.50 + (highest_score * 0.10), 2))

        # 5. Extract Effort & Pricing Metrics (Accounting for Acquisition & Sales)
        acq_min, acq_max = playbook["acquisition_hours"]
        acq_avg = round((acq_min + acq_max) / 2.0, 1)

        sales_min, sales_max = playbook["sales_hours"]
        sales_avg = round((sales_min + sales_max) / 2.0, 1)

        impl_min, impl_max = playbook["implementation_hours"]
        impl_avg = round((impl_min + impl_max) / 2.0, 1)

        total_initial_hours = round(acq_avg + sales_avg + impl_avg, 1)

        ongoing_min, ongoing_max = playbook["ongoing_hours"]
        ongoing_avg = round((ongoing_min + ongoing_max) / 2.0, 1)

        setup_min, setup_max = playbook["setup_price"]
        setup_avg = round((setup_min + setup_max) / 2.0, 1)

        recurring_price = playbook["recurring_price"]
        burden = playbook["maintenance_burden"]

        # Metric 1: Steady-state hourly rate (eventual recurring leverage)
        steady_state_hourly = round(recurring_price / max(1.0, ongoing_avg), 1) if recurring_price > 0 else round(setup_avg / max(1.0, total_initial_hours), 1)

        # Metric 2: Year-1 effective hourly rate (recovering initial build & acquisition investment)
        total_year1_revenue = setup_avg + (12.0 * recurring_price)
        total_year1_hours = total_initial_hours + (12.0 * ongoing_avg)
        year_1_effective_rate = round(total_year1_revenue / max(1.0, total_year1_hours), 1)

        # Metric 3: Payback period in months (baseline opportunity cost = $40/hr)
        baseline_rate = 40.0
        initial_investment_value = total_initial_hours * baseline_rate
        unrecovered = max(0.0, initial_investment_value - setup_avg)
        net_monthly_profit = recurring_price - (ongoing_avg * baseline_rate)

        if unrecovered == 0.0:
            payback_months = 0.0
        elif net_monthly_profit > 0.0:
            payback_months = round(unrecovered / net_monthly_profit, 1)
        else:
            payback_months = 99.0  # Does not pay back via recurring

        # Metric 4: Prospect Score (Weights Year-1 Rate, Payback Speed, Confidence, Buyer Intent, and Vertical Priority)
        pain_mult = 1.3 if len(pain_matches) >= 2 else 1.0
        sub_mult = 1.25 if is_vertical_buyer else (0.75 if sub_lower in BUILDER_HEAVY_SUBS else 1.0)
        intent_mult = 1.15 if (is_hiring or is_seeking) else 1.0
        payback_factor = max(0.4, round(1.0 - (payback_months * 0.05), 2)) if payback_months < 99 else 0.3
        prospect_score = round(year_1_effective_rate * confidence * pain_mult * sub_mult * intent_mult * payback_factor, 1)

        return {
            "id": f"prsp_{uuid.uuid4().hex[:8]}",
            "reddit_post_id": post.get("reddit_post_id") or post.get("id", "unknown"),
            "subreddit": sub,
            "author": post.get("author", "unknown"),
            "title": title,
            "pain_summary": f"Identified operational friction matching {playbook['name']}: {', '.join(pain_matches[:3]) if pain_matches else 'Hiring request'}",
            "signal_type": buyer_signal["signal_type"],
            "evidence_excerpt": buyer_signal["evidence_excerpt"],
            "business_impact": playbook["base_impact"],
            "matched_playbook": best_playbook_key,
            "playbook_confidence": confidence,
            "acquisition_hours": acq_avg,
            "sales_hours": sales_avg,
            "implementation_hours": impl_avg,
            "total_initial_hours": total_initial_hours,
            "initial_build_hours": impl_avg,  # backwards compatibility alias
            "ongoing_monthly_hours": ongoing_avg,
            "setup_price_min": setup_min,
            "setup_price_max": setup_max,
            "recurring_monthly_price": recurring_price,
            "steady_state_hourly_rate": steady_state_hourly,
            "year_1_effective_rate": year_1_effective_rate,
            "payback_period_months": payback_months,
            "effective_hourly_rate": year_1_effective_rate,  # Use year_1_effective_rate as primary effective rate
            "maintenance_burden": burden,
            "recommended_diagnostic": playbook["diagnostic_template"],
            "prospect_score": prospect_score,
            "created_utc": post.get("created_utc", 0),
            "permalink": post.get("permalink", "")
        }

    def scan_and_store_prospects(
        self,
        limit: int = 10000,
        max_age_days: Optional[int] = 60,
        prune_disqualified: bool = True
    ) -> int:
        """Scans clean non-ghost posts from commercial & vertical buyer subreddits, evaluates prospects, and persists to DB."""
        placeholders = ",".join("?" for _ in COMMERCIAL_SUBREDDITS)
        params: List[Any] = list(COMMERCIAL_SUBREDDITS)
        age_clause = ""
        if max_age_days and max_age_days > 0:
            cutoff_ts = int(time.time()) - (max_age_days * 86400)
            age_clause = " AND created_utc >= ?"
            params.append(cutoff_ts)
        params.append(limit)

        with self.repo._conn() as conn:
            cursor = conn.execute(
                f"""
                SELECT reddit_post_id, subreddit, author, title, body, created_utc, permalink
                FROM raw_posts
                WHERE subreddit COLLATE NOCASE IN ({placeholders})
                  AND is_ghost = 0
                  AND author NOT IN ('[deleted]', 'AutoModerator', 'reddit', '')
                  AND body NOT IN ('[removed]', '[deleted]', '')
                  AND length(trim(body)) >= 40
                  {age_clause}
                ORDER BY created_utc DESC
                LIMIT ?
                """,
                params
            )
            posts = [dict(r) for r in cursor.fetchall()]

        logger.info(f"Evaluating {len(posts)} candidate posts for consultative prospects...")
        saved_count = 0
        qualified_ids = []

        with self.repo._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS prospect_scan_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    candidate_count INTEGER NOT NULL,
                    qualified_count INTEGER NOT NULL,
                    completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            for p in posts:
                prospect = self.evaluate_post(p)
                if prospect:
                    qualified_ids.append(prospect["reddit_post_id"])
                    cursor = conn.execute(
                        """
                        INSERT INTO prospects (
                            id, reddit_post_id, subreddit, author, title,
                            pain_summary, business_impact, matched_playbook,
                            playbook_confidence, acquisition_hours, sales_hours,
                            implementation_hours, total_initial_hours, initial_build_hours,
                            ongoing_monthly_hours, setup_price_min, setup_price_max,
                            recurring_monthly_price, steady_state_hourly_rate,
                            year_1_effective_rate, payback_period_months,
                            effective_hourly_rate, maintenance_burden, recommended_diagnostic,
                            prospect_score, created_utc
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(reddit_post_id) DO UPDATE SET
                            pain_summary = excluded.pain_summary,
                            matched_playbook = excluded.matched_playbook,
                            playbook_confidence = excluded.playbook_confidence,
                            acquisition_hours = excluded.acquisition_hours,
                            sales_hours = excluded.sales_hours,
                            implementation_hours = excluded.implementation_hours,
                            total_initial_hours = excluded.total_initial_hours,
                            steady_state_hourly_rate = excluded.steady_state_hourly_rate,
                            year_1_effective_rate = excluded.year_1_effective_rate,
                            payback_period_months = excluded.payback_period_months,
                            effective_hourly_rate = excluded.effective_hourly_rate,
                            maintenance_burden = excluded.maintenance_burden,
                            recommended_diagnostic = excluded.recommended_diagnostic,
                            prospect_score = excluded.prospect_score,
                            evaluated_at = CURRENT_TIMESTAMP
                        """,
                        (
                            prospect["id"],
                            prospect["reddit_post_id"],
                            prospect["subreddit"],
                            prospect["author"],
                            prospect["title"],
                            prospect["pain_summary"],
                            prospect["business_impact"],
                            prospect["matched_playbook"],
                            prospect["playbook_confidence"],
                            prospect["acquisition_hours"],
                            prospect["sales_hours"],
                            prospect["implementation_hours"],
                            prospect["total_initial_hours"],
                            prospect["initial_build_hours"],
                            prospect["ongoing_monthly_hours"],
                            prospect["setup_price_min"],
                            prospect["setup_price_max"],
                            prospect["recurring_monthly_price"],
                            prospect["steady_state_hourly_rate"],
                            prospect["year_1_effective_rate"],
                            prospect["payback_period_months"],
                            prospect["effective_hourly_rate"],
                            prospect["maintenance_burden"],
                            prospect["recommended_diagnostic"],
                            prospect["prospect_score"],
                            prospect["created_utc"]
                        )
                    )
                    if cursor.rowcount >= 1:
                        saved_count += 1

            if prune_disqualified:
                conn.execute("CREATE TEMP TABLE IF NOT EXISTS qualified_prospect_ids (id TEXT PRIMARY KEY)")
                conn.execute("DELETE FROM qualified_prospect_ids")
                conn.executemany("INSERT INTO qualified_prospect_ids (id) VALUES (?)",
                                 ((post_id,) for post_id in qualified_ids))
                conn.execute("DELETE FROM prospects WHERE reddit_post_id NOT IN "
                             "(SELECT id FROM qualified_prospect_ids)")
            conn.execute(
                "INSERT INTO prospect_scan_runs (candidate_count, qualified_count) VALUES (?, ?)",
                (len(posts), len(qualified_ids)),
            )
            conn.commit()

        logger.info(f"Saved/Updated {saved_count} consultative prospects (qualified={len(qualified_ids)}).")
        return saved_count

    def get_top_prospects(
        self,
        limit: int = 15,
        playbook: Optional[str] = None,
        max_burden: Optional[str] = None,
        max_age_days: Optional[int] = 45
    ) -> List[Dict[str, Any]]:
        """Return recent review candidates, prioritizing direct requests."""
        query = """
            SELECT p.*, r.permalink, r.body AS source_body
            FROM prospects p
            JOIN raw_posts r ON p.reddit_post_id = r.reddit_post_id
            WHERE r.is_ghost = 0
              AND r.author NOT IN ('[deleted]', 'AutoModerator', 'reddit', '')
              AND r.body NOT IN ('[removed]', '[deleted]', '')
        """
        params: List[Any] = []
        if max_age_days and max_age_days > 0:
            cutoff_ts = int(time.time()) - (max_age_days * 86400)
            query += " AND p.created_utc >= ?"
            params.append(cutoff_ts)
        if playbook:
            query += " AND p.matched_playbook = ?"
            params.append(playbook)
        if max_burden:
            if max_burden == "LOW":
                query += " AND p.maintenance_burden = 'LOW'"
            elif max_burden == "MEDIUM":
                query += " AND p.maintenance_burden IN ('LOW', 'MEDIUM')"

        # Commercial projections are assumptions; they must not decide which
        # source posts enter the review window.
        query += " ORDER BY p.created_utc DESC LIMIT ?"
        params.append(max(limit * 25, 500))

        with self.repo._conn() as conn:
            cursor = conn.execute(query, params)
            results = []
            for row in cursor.fetchall():
                item = dict(row)
                signal = assess_buyer_signal(item["title"], item.pop("source_body") or "")
                if signal is None:
                    continue  # Hide previously scored discussions until the next rescan.
                item.update(signal)
                results.append(item)
            results.sort(key=lambda p: (p["signal_type"] == "DIRECT_REQUEST", p["created_utc"]), reverse=True)
            return results[:limit]

    def select_architecture_blueprint(self, title: str, body: str, playbook: str = "") -> Dict[str, Any]:
        """Selects the most relevant technical Proof-of-Work micro-architecture blueprint."""
        text = f"{title}\n{body}".lower()
        if any(k in text for k in ["shopify", "ecommerce", "store", "order", "inventory", "quickbooks", "woo", "sku"]):
            return MICRO_ARCHITECTURE_BLUEPRINTS["ECOMMERCE_SYNC"]
        if any(k in text for k in ["scrap", "crawl", "pdf", "extract", "enrich", "nis2", "leads tool"]):
            return MICRO_ARCHITECTURE_BLUEPRINTS["DATA_PIPELINE"]
        if any(k in text for k in ["n8n", "make.com", "zapier", "whatsapp", "message drop", "dropped lead"]):
            return MICRO_ARCHITECTURE_BLUEPRINTS["N8N_RELIABILITY"]
        if any(k in text for k in ["concurrency", "postgres", "pool", "database lock", "stripe", "rate limit", "500 error"]):
            return MICRO_ARCHITECTURE_BLUEPRINTS["BACKEND_FIX"]
        if any(k in text for k in ["lead", "intake", "triage", "inbox", "sms", "form", "booking", "hvac", "plumb"]):
            return MICRO_ARCHITECTURE_BLUEPRINTS["LEAD_TRIAGE"]

        if "PLAYBOOK_4" in playbook:
            return MICRO_ARCHITECTURE_BLUEPRINTS["LEAD_TRIAGE"]
        if "PLAYBOOK_6" in playbook:
            return MICRO_ARCHITECTURE_BLUEPRINTS["DATA_PIPELINE"]
        if "PLAYBOOK_5" in playbook:
            return MICRO_ARCHITECTURE_BLUEPRINTS["BACKEND_FIX"]
        if "PLAYBOOK_1" in playbook:
            return MICRO_ARCHITECTURE_BLUEPRINTS["N8N_RELIABILITY"]

        return MICRO_ARCHITECTURE_BLUEPRINTS["LEAD_TRIAGE"]

    def generate_pitch(self, item: Dict[str, Any]) -> Dict[str, Any]:
        """Generates a tailored, copy-paste ready technical outreach pitch or Reddit DM.
        
        Handles:
        0. EXTERNAL_JOB_APPLICATION (Funded jobs from Indeed, LinkedIn, ZipRecruiter via JobSpy)
        1. DIRECT_HIRING (Contract / Full-Time / Freelance roles with budget)
        2. EMPLOYEE_REFERRAL (Internal job referrals)
        3. CONSULTATIVE_PAIN (SMB operational friction / side-hustle lead)
        """
        title = item.get("title", "")
        body = item.get("body", "") or item.get("problem_summary", "")
        author = item.get("author", "there")
        if author == "[deleted]":
            author = "there"
        opp_type = item.get("opportunity_type", "")
        subreddit = item.get("subreddit", "")

        # 0. External Job Application archetype (from JobSpy: Indeed, LinkedIn, etc.)
        is_external = (
            item.get("site") is not None
            or str(item.get("id", "")).startswith("ext_")
            or item.get("is_external") is True
            or ("company" in item and "job_url" in item)
        )
        if is_external:
            company = item.get("company") or "the hiring team"
            site_raw = item.get("site") or "job board"
            site = site_raw.capitalize()
            desc = item.get("description") or body
            job_url = item.get("job_url", "")

            # Extract skills
            skills = item.get("skills") or []
            if not skills and item.get("skills_json"):
                try:
                    skills = json.loads(item["skills_json"])
                except Exception:
                    skills = []
            skills_str = ", ".join(skills) if skills else "TypeScript, Node.js, Python, and PostgreSQL"

            # Format compensation display
            comp_str = ""
            if item.get("min_amount") or item.get("max_amount"):
                curr = item.get("currency", "USD")
                inter = item.get("interval", "hourly")
                min_a = item.get("min_amount")
                max_a = item.get("max_amount")
                if min_a and max_a:
                    comp_str = f"{curr} {min_a:,.0f} - {max_a:,.0f} ({inter})"
                elif max_a:
                    comp_str = f"Up to {curr} {max_a:,.0f} ({inter})"
                elif min_a:
                    comp_str = f"From {curr} {min_a:,.0f} ({inter})"
            elif item.get("rate_tier") == "TIER_A_HIGH_VALUE":
                comp_str = "Tier A (High-Value / $50+/hr)"
            elif item.get("rate_tier") == "TIER_B_MARKET":
                comp_str = "Tier B (Market Standard / $20-$49/hr)"

            blueprint = self.select_architecture_blueprint(title, desc, "")
            arch_highlights = "\n".join(f"  • {s}" for s in blueprint["steps"][:2])

            subject = f"Application for {title} ({company})"
            pitch = (
                f"Hi {company} team,\n\n"
                f"I saw your posting for {title} on {site} ({job_url}). I'm a backend-focused engineer with 3 years of production experience in {skills_str} (APIs, PostgreSQL/MongoDB, Stripe, and async integrations).\n\n"
                f"If you'd like to discuss how I can help ship this cleanly, I'd be glad to share relevant repos and hop on a quick 10-minute call this week."
            )
            return {
                "archetype": "EXTERNAL_JOB_APPLICATION",
                "site": site,
                "company": company,
                "job_url": job_url,
                "subject": subject,
                "pitch_text": pitch,
                "suggested_pricing": comp_str or "Standard Market Contract Rate",
                "architecture_blueprint": blueprint,
                "key_points": [
                    f"Direct alignment with {company} job requirements",
                    f"Targeted technical skills: {skills_str}",
                    f"Included Proof-of-Work Blueprint: {blueprint['title']}",
                    "AI-accelerated development velocity with production reliability",
                    "Low-friction 10-minute introductory call CTA"
                ],
                "call_to_action": "Available for a brief 10-minute introductory call this week."
            }

        # 1. Referral archetype
        is_referral = (opp_type == "REFERRAL") or bool(re.search(r"\b(referrals?\s+open|can\s+refer|happy\s+to\s+refer)\b", f"{title} {body}".lower()))
        if is_referral:
            subject = f"Referral application for {title[:40]} via your Reddit thread"
            pitch = (
                f"Hi {author},\n\n"
                f"Saw your post on r/{subreddit} regarding referrals for \"{title}\".\n\n"
                f"I would be very grateful for a referral to the hiring team. Here is a brief snapshot of my background:\n"
                f"• Experience: Full-stack & backend engineering with production experience in TypeScript, Node.js, Python, and PostgreSQL.\n"
                f"• System Focus: Scalable API design, queue-backed async processing, database performance, and robust testing.\n"
                f"• Availability: Can interview immediately; flexible notice period.\n"
                f"• Resume: Attached as PDF (or available upon reply).\n\n"
                f"Thank you for taking the time to refer candidates from the developer community!\n\n"
                f"Best regards,\n"
            )
            return {
                "archetype": "EMPLOYEE_REFERRAL",
                "subject": subject,
                "pitch_text": pitch,
                "suggested_pricing": "N/A (Full-time / Referral)",
                "key_points": [
                    "Tailored to internal hiring queue",
                    "Highlights core engineering stack",
                    "Low friction (offers PDF on reply)"
                ],
                "call_to_action": "Thank you for taking the time to refer candidates from the developer community!"
            }

        # 2. Direct Hiring / Contract / Freelance role
        is_direct_hiring = (
            opp_type in ["FULL_TIME", "CONTRACT", "FIXED_SCOPE_FREELANCE", "SMALL_GIG"]
            or bool(re.search(r"\[hiring\]|\b(?:we are|company is)\s+hiring\b", title.lower()))
            or (item.get("intent") == "A" and item.get("commercial_signal") in ["P1", "P2"])
        )

        if is_direct_hiring:
            subject = f"Re: {title[:55]}"
            skills_mentioned = item.get("technical_match") or "Node.js, TypeScript, Python, and SQL"
            blueprint = self.select_architecture_blueprint(title, body, "")
            pitch = (
                f"Hey {author},\n\n"
                f"I saw your post about \"{title}\" and work with {skills_mentioned} (specifically REST APIs, databases, Stripe/webhooks, and TypeScript/Node/Python backends).\n"
                f"I can take on bounded tasks or ongoing backend work cleanly with tests and clear daily updates.\n"
                f"If you're still looking for help, happy to share relevant code and give a quick fixed or hourly estimate."
            )
            return {
                "archetype": "DIRECT_HIRING",
                "subject": subject,
                "pitch_text": pitch,
                "suggested_pricing": "Market hourly ($35-$75/hr) or fixed contract milestone",
                "architecture_blueprint": blueprint,
                "key_points": [
                    "Direct stack alignment",
                    "AI-assisted development velocity benefit",
                    f"Included Proof-of-Work Blueprint: {blueprint['title']}",
                    "Low-friction 10-minute call CTA"
                ],
                "call_to_action": "Available for a brief 10-minute discovery call this week."
            }

        # 3. Consultative Prospect / Buyer Pain
        evaluation = self.evaluate_post(item) or {}
        playbook_name = evaluation.get("matched_playbook", "Operational Automation")
        diagnostic = evaluation.get("recommended_diagnostic", "")
        if not diagnostic:
            diagnostic = "Managing operational workflows manually creates latency and data silos. Centralizing this into a lightweight, resilient pipeline eliminates friction without requiring bloated software."
        setup_min = evaluation.get("setup_price_min", 1000.0)
        setup_max = evaluation.get("setup_price_max", 2000.0)
        setup_fee = f"${setup_min:.0f} - ${setup_max:.0f}"
        recurring = evaluation.get("recurring_monthly_price", 350.0)
        retainer = f"${recurring:.0f}/month"
        impact = evaluation.get("business_impact", "Saves manual engineering and administrative hours.")

        blueprint = self.select_architecture_blueprint(title, body, playbook_name)
        arch_steps_text = "\n".join(f"  • {s}" for s in blueprint["steps"])

        text_lower = f"{title} {body}".lower()
        if "stripe" in text_lower or "checkout" in text_lower or "payment intent" in text_lower:
            specific_line = "From your description, it sounds like the payment intent, webhook signature/idempotency, and database state may be getting out of sync."
        elif any(k in text_lower for k in ["lovable", "replit", "bolt", "supabase", "rls"]):
            specific_line = "AI-built prototypes often hit this exact wall around Supabase row-level security, auth callbacks, or server-side Stripe validation."
        else:
            specific_line = diagnostic.split(".")[0] + "."

        subject = f"Quick question on {title[:45]}"
        pitch = (
            f"Hey {author},\n\n"
            f"I saw your post about \"{title}\". {specific_line}\n"
            f"I work with Python/Node.js backends, Stripe, and API/database integrations, and can help debug the root cause or ship a clean turnkey fix ({setup_fee} setup, optional {retainer} SLA).\n"
            f"If you're still stuck on this, feel free to reply with the failing flow and I can give you a quick diagnostic or fixed-price estimate."
        )
        return {
            "archetype": "CONSULTATIVE_BUYER_PAIN",
            "playbook": playbook_name,
            "subject": subject,
            "pitch_text": pitch,
            "suggested_pricing": f"{setup_fee} setup + {retainer}",
            "architecture_blueprint": blueprint,
            "architecture_diagram": blueprint["diagram"],
            "key_points": [
                "Technical root cause analysis",
                f"Included Proof-of-Work Architecture: {blueprint['title']}",
                "Clear business impact over technical jargon",
                "Fixed setup + monthly reliability SLA model"
            ],
            "call_to_action": "Would you be open to a quick 10-minute technical diagnostic call to walk through the architecture diagram?"
        }
