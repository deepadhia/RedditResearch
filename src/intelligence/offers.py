"""Fixed-scope service offers (config/offers.json) matched to problem leads, plus AI-eval gig vetting.

A problem lead is only worth a pitch if there is a concrete, priced thing to offer. Matching uses the reply-draft
problem category first, then keyword hits; a lead with no match stays a "helpful reply only" lead.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.intelligence.reply_drafts import categorize

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"

AI_EVAL_CHECKLIST = (
    "Before applying or sharing documents: (1) the company has a real site and the role is listed there too; "
    "(2) no fee, deposit or paid 'training' is asked of you; (3) share ID only after a written contract; "
    "(4) the rate is per hour or per task in writing; (5) they can pay to India (Payoneer, Wise, Deel or bank wire)."
)


def load_offers(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    try:
        return json.loads((path or CONFIG_DIR / "offers.json").read_text(encoding="utf-8")).get("offers", [])
    except (OSError, ValueError):
        return []


def match_offer(title: str, body: str, offers: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """Best offer for a problem post, or None.

    The problem category counts 2 and each distinct offer keyword 1; a match needs at least one specific keyword and 3 points.
    Category alone is not enough: "payments" as a category fires on any post that mentions an invoice.
    """
    offers = offers if offers is not None else load_offers()
    text = f"{title}\n{body or ''}"[:3000]
    cat = categorize(text)
    best, best_score = None, 0
    for o in offers:
        hits = sum(1 for k in o.get("keywords", []) if re.search(r"\b" + re.escape(k), text, re.I))
        if not hits:
            continue
        score = (2 if cat in o.get("categories", []) else 0) + hits
        if score > best_score:
            best, best_score = o, score
    return best if best_score >= 3 else None


def offer_line(offer: Dict[str, Any]) -> str:
    lo, hi = offer.get("price_usd", [0, 0])
    return (f"I do this as a fixed-scope job: I {offer['promise']}. You get {offer['deliverable']}. "
            f"Typically {offer['days']}, from ${lo:,} depending on scope, and I'll quote a fixed price after a short look.")


def is_ai_eval(lead: Dict[str, Any]) -> bool:
    """A Reddit hiring lead the scorer flagged as an AI-training / code-review vendor gig."""
    return any("AI-training vendor" in f for f in lead.get("flags", [])) or bool(lead.get("facts", {}).get("ai_eval_gig"))
