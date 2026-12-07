"""Speed-to-Lead Background Daemon & Alerting Engine.

Continuously monitors priority hiring and buyer pain subreddits for high-conviction
P1/P2 opportunities, generates instant technical Proof-of-Work outreach pitches,
and logs/dispatches alerts within minutes of posting.
"""
import re
import os
import sys
import time
import json
import logging
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional

from src.storage.db import get_db_connection, init_db
from src.storage.repository import Repository
from src.pipeline.ingest import IngestionPipeline
from src.intelligence.opportunity_engine import OpportunityEngine
from src.intelligence.job_engine import JobEngine
from src.intelligence.prospecting_engine import ProspectingEngine

logger = logging.getLogger(__name__)

DEFAULT_ALERT_SUBREDDITS = [
    "developers_hire",
    "hiredev",
    "forhire",
    "javascriptjobs",
    "remotejs",
    "WebDeveloperJobs",
    "PythonJobs",
    "lovable",
    "replit",
    "vibecoding",
    "shopify",
    "ecommerce"
]

CODE_TECH_REGEX = re.compile(
    r"\b(python|fastapi|django|flask|node\.?js|nodejs|typescript|react|next\.?js|postgres|sql|mongodb|stripe|rest\s+api|webhook|supabase)\b",
    re.I
)
NOCODE_TOOLS_REGEX = re.compile(r"\b(n8n|make\.com|integromat|zapier)\b", re.I)

class SpeedToLeadDaemon:
    """Monitors live streams, runs fast quarantine & classification, and alerts on hot deals."""

    def __init__(
        self,
        repo: Optional[Repository] = None,
        ingest_pipeline: Optional[IngestionPipeline] = None,
        opportunity_engine: Optional[OpportunityEngine] = None,
        prospecting_engine: Optional[ProspectingEngine] = None,
        alerts_file_path: Optional[Path] = None
    ):
        self.repo = repo or Repository()
        self.pipeline = ingest_pipeline or IngestionPipeline(self.repo)
        self.opportunity_engine = opportunity_engine or OpportunityEngine(self.repo)
        self.prospecting_engine = prospecting_engine or ProspectingEngine(self.repo)
        self.job_engine = JobEngine(self.repo)
        
        base_dir = Path(__file__).resolve().parent.parent.parent
        self.alerts_file = alerts_file_path or (base_dir / "data" / "speed_to_lead_alerts.json")
        self.alerts_file.parent.mkdir(parents=True, exist_ok=True)

    def _load_existing_alert_ids(self) -> set:
        """Loads previously alerted opportunity IDs to prevent duplicate notifications."""
        if not self.alerts_file.exists():
            return set()
        try:
            with open(self.alerts_file, "r", encoding="utf-8") as f:
                alerts = json.load(f)
                return {a["opportunity_id"] for a in alerts if "opportunity_id" in a}
        except Exception:
            return set()

    def _persist_alert(self, alert: Dict[str, Any]) -> None:
        """Appends a new alert to the alert feed file."""
        alerts = []
        if self.alerts_file.exists():
            try:
                with open(self.alerts_file, "r", encoding="utf-8") as f:
                    alerts = json.load(f)
            except Exception:
                alerts = []
        
        alerts.insert(0, alert)
        # Keep latest 200 alerts
        alerts = alerts[:200]
        
        with open(self.alerts_file, "w", encoding="utf-8") as f:
            json.dump(alerts, f, indent=2)

    def dispatch_webhook(self, alert: Dict[str, Any]) -> None:
        """Dispatches an optional JSON webhook payload if configured in environment."""
        webhook_url = os.environ.get("DISCORD_WEBHOOK_URL") or os.environ.get("SLACK_WEBHOOK_URL") or os.environ.get("ALERT_WEBHOOK_URL")
        if webhook_url:
            payload = {
                "text": f"🚨 **[HOT LEAD | Score {alert.get('lead_score', 0)}]** r/{alert['subreddit']} by u/{alert['author']}\n"
                        f"**Title:** {alert['title']}\n"
                        f"**Action:** `{alert['action']}` | **Priority:** `{alert['priority_tier']}`\n"
                        f"**URL:** {alert['url']}\n\n"
                        f"**Suggested DM:**\n```{alert['pitch_text'][:400]}```"
            }
            try:
                req = urllib.request.Request(
                    webhook_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json", "User-Agent": "SpeedToLeadNotifier/1.0"}
                )
                with urllib.request.urlopen(req, timeout=5) as _:
                    logger.info(f"Successfully dispatched alert webhook for {alert['opportunity_id']}")
            except Exception as e:
                logger.warning(f"Failed to dispatch webhook for {alert['opportunity_id']}: {e}")

        tg_token = os.environ.get("TELEGRAM_BOT_TOKEN")
        tg_chat_id = os.environ.get("TELEGRAM_CHAT_ID")
        if tg_token and tg_chat_id:
            tg_msg = (
                f"HOT LEAD (Score {alert.get('lead_score', 0)}) | r/{alert['subreddit']}\n"
                f"{alert['title']}\n"
                f"{alert['url']}\n\n"
                f"Draft DM:\n{alert['pitch_text'][:500]}"
            )
            try:
                data = urllib.parse.urlencode({"chat_id": tg_chat_id, "text": tg_msg}).encode("utf-8")
                tg_req = urllib.request.Request(f"https://api.telegram.org/bot{tg_token}/sendMessage", data=data)
                with urllib.request.urlopen(tg_req, timeout=5) as _:
                    logger.info(f"Dispatched Telegram alert for {alert['opportunity_id']}")
            except Exception as e:
                logger.warning(f"Failed Telegram dispatch for {alert['opportunity_id']}: {e}")

    @staticmethod
    def score_opportunity(opp: Dict[str, Any], now_ts: Optional[int] = None) -> int:
        """Compute a 0-100 lead score prioritizing paid code tasks, low competition, and freshness."""
        now_ts = now_ts or int(datetime.now(timezone.utc).timestamp())
        score = 0
        text = f"{opp.get('title', '')} {opp.get('technical_match', '')} {opp.get('problem_summary', '')}"
        budget_tier = opp.get("budget_tier", "TIER_UNKNOWN")

        if budget_tier in ["TIER_A_HIGH_VALUE", "TIER_B_MARKET"]:
            score += 30
        elif opp.get("commercial_signal") == "P1":
            score += 20

        has_code = bool(CODE_TECH_REGEX.search(text)) or opp.get("cv_match") == "CV_MATCH_STRONG"
        is_nocode_only = bool(NOCODE_TOOLS_REGEX.search(text)) and not CODE_TECH_REGEX.search(text)
        if is_nocode_only:
            score -= 20
        elif has_code:
            score += 25

        age_sec = max(0, now_ts - int(opp.get("created_utc") or 0))
        if age_sec <= 7200:
            score += 20
        elif age_sec <= 43200:
            score += 10
        elif age_sec <= 172800:
            score += 5

        appl = opp.get("applicant_count")
        if (appl is not None and appl < 5) or opp.get("competition_level") in ["LOW_APPARENT", "LOWER_APPARENT"]:
            score += 15

        if re.search(r"\b(stripe|webhook|api|recurring|ongoing|retainer|lovable|replit|supabase)\b", text, re.I):
            score += 10

        if budget_tier == "TIER_C_LOWBALL" or "LOWBALL" in str(opp.get("risk_flags", "")):
            score -= 50
        if opp.get("verification_status") == "SUSPICIOUS" or opp.get("delivery_fit") == "OUTSIDE_SCOPE":
            score -= 30

        return score

    def poll_once(
        self,
        subreddits: Optional[List[str]] = None,
        days: int = 2,
        min_tier: str = "P2",
        min_score: int = 0
    ) -> List[Dict[str, Any]]:
        """Executes a single polling cycle across target subreddits."""
        target_subs = subreddits or DEFAULT_ALERT_SUBREDDITS
        alerted_ids = self._load_existing_alert_ids()
        new_alerts: List[Dict[str, Any]] = []

        logger.info(f"Running Speed-to-Lead scan across {len(target_subs)} subreddits (lookback {days} days)...")
        
        total_fetched = 0
        total_new = 0

        # 1. Ingest fresh posts
        for sub in target_subs:
            try:
                res = self.pipeline.ingest_subreddit(sub, days=days)
                fetched = res.get("posts_fetched", 0)
                new_posts = res.get("posts_new", 0)
                total_fetched += fetched
                total_new += new_posts
                if new_posts > 0:
                    logger.info(f"  r/{sub}: {fetched} fetched, {new_posts} new posts ingested.")
            except Exception as e:
                logger.warning(f"Failed ingesting r/{sub}: {e}")

        # 2. Run Classification on the newly ingested raw posts
        self.opportunity_engine.process_and_classify_all(limit=150)
        
        # 3. Also run job engine extraction on new clean posts
        clean_raw = self.repo.get_raw_posts_for_subreddits(subreddits=target_subs, limit=100)
        self.job_engine.extract_and_store_jobs(clean_raw)

        # 4. Query actionable clean opportunities
        target_actions = ["DM_NOW", "RESEARCH_FIRST"] if min_tier in ["P1", "P2"] else ["DM_NOW", "RESEARCH_FIRST", "OBSERVE"]
        opps = self.repo.get_opportunities(
            actions=target_actions,
            exclude_ghosts=True,
            limit=50
        )

        for opp in opps:
            opp_id = opp["id"]
            priority = opp.get("priority_tier", "P4")
            
            # Check tier threshold
            if min_tier == "P1" and priority != "P1":
                continue
            if min_tier == "P2" and priority not in ["P1", "P2"]:
                continue

            # Exclude lowball or exploitative budget from instant lead alerts
            if opp.get("budget_tier") == "TIER_C_LOWBALL":
                continue

            lead_score = self.score_opportunity(opp)
            if min_score > 0 and lead_score < min_score:
                continue

            if opp_id in alerted_ids:
                continue

            # Generate concise human pitch
            pitch_data = self.prospecting_engine.generate_pitch(opp)
            
            created_utc = opp.get("created_utc", int(datetime.now(timezone.utc).timestamp()))
            post_url = opp.get("permalink", "")
            if post_url and not post_url.startswith("http"):
                post_url = f"https://reddit.com{post_url}"

            alert_entry = {
                "opportunity_id": opp_id,
                "canonical_post_id": opp.get("canonical_post_id"),
                "subreddit": opp.get("subreddit"),
                "author": opp.get("author"),
                "title": opp.get("title"),
                "url": post_url,
                "action": opp.get("action"),
                "priority_tier": priority,
                "lead_score": lead_score,
                "budget_tier": opp.get("budget_tier", "TIER_UNKNOWN"),
                "opportunity_type": opp.get("opportunity_type"),
                "cv_match": opp.get("cv_match"),
                "delivery_fit": opp.get("delivery_fit"),
                "created_utc": created_utc,
                "alerted_at": datetime.now(timezone.utc).isoformat(),
                "pitch_subject": pitch_data.get("subject"),
                "pitch_text": pitch_data.get("pitch_text"),
                "suggested_pricing": pitch_data.get("suggested_pricing")
            }

            self._persist_alert(alert_entry)
            self.dispatch_webhook(alert_entry)
            new_alerts.append(alert_entry)
            alerted_ids.add(opp_id)

        return new_alerts

    def run_daemon(
        self,
        interval_seconds: int = 900,
        subreddits: Optional[List[str]] = None,
        min_tier: str = "P2",
        min_score: int = 0,
        max_cycles: Optional[int] = None
    ) -> None:
        """Runs the continuous background polling daemon."""
        cycle = 0
        logger.info(f"Starting Speed-to-Lead daemon (polling every {interval_seconds}s, min_tier={min_tier}, min_score={min_score})...")
        try:
            while True:
                cycle += 1
                logger.info(f"\n--- [Cycle #{cycle}] {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')} ---")
                try:
                    alerts = self.poll_once(subreddits=subreddits, min_tier=min_tier, min_score=min_score)
                    if alerts:
                        print("\n" + "=" * 80)
                        print(f"🔥 SPEED-TO-LEAD ALERT: {len(alerts)} HOT DEALS DISCOVERED!")
                        print("=" * 80)
                        for a in alerts:
                            print(f"[{a['priority_tier']}] ({a['action']}) r/{a['subreddit']} | u/{a['author']}")
                            print(f"Title: {a['title']}")
                            print(f"URL: {a['url']}")
                            print(f"Pitch Preview:\n{a['pitch_text'][:250]}...\n")
                            print("-" * 80)
                    else:
                        logger.info("Scan completed: Zero new unalerted P1/P2 opportunities in this cycle.")
                except Exception as e:
                    logger.error(f"Error in polling cycle #{cycle}: {e}", exc_info=True)

                if max_cycles and cycle >= max_cycles:
                    logger.info(f"Reached max cycles ({max_cycles}). Exiting.")
                    break

                time.sleep(interval_seconds)
        except KeyboardInterrupt:
            logger.info("Daemon stopped gracefully by user.")
