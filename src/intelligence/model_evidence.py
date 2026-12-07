"""Audit the source posts behind side-hustle ideas without inventing demand."""
import re
import sqlite3
import time
from typing import Any, Dict, List

from src.intelligence.prospecting_engine import assess_buyer_signal

TOPIC_PATTERNS = {
    "MODEL_5_PRIVATE_AI_OFFICE": r"local (?:llm|model)|ollama|private .{0,30}(?:ai|knowledge)",
    "MODEL_6_AGENCY_SYSTEMS_OVERHAUL": r"messag(?:ing|e).{0,80}(?:api|rate.limit|bann?ed|churn)|whatsapp",
    "MODEL_1_SMB_LEAD_TRIAGE": r"lead.{0,60}(?:intake|follow.up|qualif|dispatch|rout)|(?:missed|lost) leads",
    "MODEL_2_SPREADSHEET_TO_PORTAL": r"spreadsheet|excel|paper (?:forms|logs|receipts)",
    "MODEL_10_INTERNAL_AUDIT_TOOL": r"audit|monitor|diagnostic",
    "MODEL_4_DATA_SCRAPE_SYNC": r"scrap|data sync|price monitor|ranking monitor",
    "MODEL_9_AUTOMATED_CONTENT_DISTRIBUTOR": r"content distribut|social automat|linkedin automat|x distribution",
    "MODEL_3_API_DEFECT_TRIAGE": r"\bwebhook\b.{0,35}\b(?:fail\w*|drop\w*|bug|error\w*)\b|\b(?:stripe|api|database)\b.{0,35}\b(?:bug|error\w*|fail\w*|defect|broken)\b",
    "MODEL_7_UPWORK_N8N_BIDDING": r"upwork.{0,60}(?:n8n|automat)|(?:n8n|automat).{0,60}upwork",
    "MODEL_8_B2C_MICRO_SAAS": r"(?:micro.?saas|saas|app).{0,100}(?:customer|revenue|subscription|paying)",
}


def enrich_models(models: List[Dict[str, Any]], conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    audited = []
    for model in models:
        refs = []
        # The subreddit labels in case_ref are prose, not Reddit post IDs.
        ids = re.findall(r"\b[a-z0-9]{7}\b", model.get("case_ref", "").split("(")[0])
        for post_id in ids:
            row = conn.execute(
                "SELECT title, body, subreddit, permalink, created_utc FROM raw_posts WHERE reddit_post_id = ?",
                (post_id,),
            ).fetchone()
            if row is None:
                refs.append({"id": post_id, "evidence_type": "MISSING"})
                continue
            title, body, subreddit, permalink, created_utc = row
            signal = assess_buyer_signal(title, body or "")
            relevant = bool(re.search(TOPIC_PATTERNS.get(model.get("model_id"), r"a^"),
                                      f"{title}\n{body or ''}", re.IGNORECASE | re.DOTALL))
            refs.append({
                "id": post_id,
                "title": title,
                "subreddit": subreddit,
                "url": f"https://www.reddit.com/r/{subreddit}/comments/{post_id}/",
                "created_utc": created_utc,
                "evidence_type": (signal["signal_type"] if signal else "CONTEXT_ONLY") if relevant else "UNRELATED",
                "excerpt": signal["evidence_excerpt"] if signal and relevant else "",
            })
        direct = sum(r["evidence_type"] == "DIRECT_REQUEST" for r in refs)
        first_person = sum(r["evidence_type"] == "FIRST_PERSON_PAIN" for r in refs)
        item = dict(model)
        item["sources"] = refs
        item["direct_request_count"] = direct
        item["first_person_pain_count"] = first_person
        recent_signal = any(
            r["evidence_type"] in {"DIRECT_REQUEST", "FIRST_PERSON_PAIN"}
            and r.get("created_utc", 0) >= time.time() - 30 * 86400
            for r in refs
        )
        item["evidence_status"] = (
            "RECENT_SIGNAL_TO_VERIFY" if recent_signal else
            "HISTORICAL_SIGNAL" if direct or first_person else "HYPOTHESIS_ONLY"
        )
        item["next_validation_step"] = (
            "Confirm the buyer's current need and ask for a paid discovery call."
            if recent_signal and direct else
            "Find a current independent buyer with this problem and test the proposed price."
        )
        audited.append(item)
    # Source counts are used for grouping, not a claim that one idea earns more.
    return sorted(audited, key=lambda m: (m["direct_request_count"], m["first_person_pain_count"]), reverse=True)
