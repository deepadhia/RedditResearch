"""Adapter for scraping multi-platform job listings via JobSpy (Indeed, LinkedIn, Glassdoor, ZipRecruiter)."""
import re
import json
import uuid
import hashlib
import logging
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

import pandas as pd

from src.pipeline.classifier import OpportunityClassifier

logger = logging.getLogger(__name__)

SUPPORTED_SITES = ["indeed", "linkedin", "zip_recruiter", "glassdoor"]

class JobSpyAdapter:
    """Scrapes structured contract and developer listings across top job boards."""

    def __init__(self, default_country: str = "USA"):
        self.default_country = default_country
        self.core_tech = [t.lower() for t in OpportunityClassifier.PRIMARY_CORE_TECH + OpportunityClassifier.ADJACENT_HIGH_VALUE_TECH]

    def _determine_rate_tier(
        self,
        min_amount: Optional[float],
        max_amount: Optional[float],
        interval: Optional[str],
        title: str,
        description: str
    ) -> str:
        """Determines quantitative budget tier (A, B, C, UNKNOWN)."""
        interval_str = (interval or "").lower()

        # Check numeric compensation first
        highest_val = max_amount if max_amount and not pd.isna(max_amount) else (min_amount if min_amount and not pd.isna(min_amount) else None)
        
        if highest_val is not None:
            if "hour" in interval_str:
                if highest_val >= 50.0:
                    return "TIER_A_HIGH_VALUE"
                elif highest_val >= 20.0:
                    return "TIER_B_MARKET"
                else:
                    return "TIER_C_LOWBALL"
            elif "year" in interval_str:
                if highest_val >= 100000.0:
                    return "TIER_A_HIGH_VALUE"
                elif highest_val >= 50000.0:
                    return "TIER_B_MARKET"
                else:
                    return "TIER_C_LOWBALL"
            elif "month" in interval_str:
                if highest_val >= 2000.0:
                    return "TIER_A_HIGH_VALUE"
                elif highest_val >= 1000.0:
                    return "TIER_B_MARKET"
                else:
                    return "TIER_C_LOWBALL"

        # Fallback to text analysis
        text_analysis = OpportunityClassifier.extract_budget_confidence(title, description[:1000])
        return text_analysis.get("tier", "TIER_UNKNOWN")

    def _extract_matched_skills(self, title: str, description: str) -> List[str]:
        """Extracts matched tech stack keywords."""
        full_text = f"{title} {description}".lower()
        matched = []
        for tech in self.core_tech:
            if re.search(r"\b" + re.escape(tech) + r"\b", full_text):
                if tech not in matched:
                    matched.append(tech)
        return matched[:8]

    def fetch_jobs(
        self,
        search_term: str = "Node.js TypeScript",
        location: str = "Remote",
        sites: Optional[List[str]] = None,
        results_wanted: int = 15,
        hours_old: int = 72,
        country: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Scrapes jobs across specified platforms and normalizes into structured records."""
        try:
            from jobspy import scrape_jobs
        except ImportError:
            logger.error("python-jobspy package not found. Run 'pip install python-jobspy'")
            return []

        target_sites = [s for s in (sites or ["indeed", "linkedin"]) if s in SUPPORTED_SITES]
        if not target_sites:
            target_sites = ["indeed", "linkedin"]

        country_val = country or self.default_country
        logger.info(f"Running JobSpy scrape on {target_sites} for '{search_term}' ({location}, past {hours_old}h)...")

        try:
            jobs_df = scrape_jobs(
                site_name=target_sites,
                search_term=search_term,
                location=location,
                results_wanted=results_wanted,
                hours_old=hours_old,
                country_indeed=country_val
            )
        except Exception as e:
            logger.warning(f"JobSpy scrape encountered error: {e}")
            return []

        if jobs_df is None or jobs_df.empty:
            logger.info("JobSpy returned 0 results.")
            return []

        normalized_records: List[Dict[str, Any]] = []

        for _, row in jobs_df.iterrows():
            job_url = str(row.get("job_url") or "").strip()
            if not job_url or job_url == "nan":
                continue

            site = str(row.get("site") or "external").lower()
            title = str(row.get("title") or "Software Engineer").strip()
            company = str(row.get("company") or "Direct Employer").strip()
            if company.lower() == "nan":
                company = "Direct Employer"

            loc = str(row.get("location") or "Remote").strip()
            if loc.lower() == "nan":
                loc = "Remote"

            job_url_direct = str(row.get("job_url_direct") or "").strip()
            if job_url_direct == "nan":
                job_url_direct = ""

            min_amt = float(row["min_amount"]) if pd.notna(row.get("min_amount")) else None
            max_amt = float(row["max_amount"]) if pd.notna(row.get("max_amount")) else None
            currency = str(row.get("currency") or "USD")
            if currency.lower() == "nan":
                currency = "USD"

            interval = str(row.get("interval") or "").lower()
            if interval == "nan":
                interval = "hourly" if (max_amt and max_amt < 500) else ("yearly" if (max_amt and max_amt > 10000) else "hourly")

            description = str(row.get("description") or "").strip()
            if description == "nan":
                description = ""

            is_remote = 1 if bool(row.get("is_remote", True)) or "remote" in loc.lower() or "remote" in title.lower() else 0

            # Deterministic unique ID
            unique_seed = f"{site}:{job_url}"
            job_id = f"ext_{site}_{hashlib.md5(unique_seed.encode('utf-8')).hexdigest()[:10]}"

            # Skills & Rate Tier
            skills = self._extract_matched_skills(title, description)
            rate_tier = self._determine_rate_tier(min_amt, max_amt, interval, title, description)

            # Emails
            raw_emails = row.get("emails")
            emails = []
            if pd.notna(raw_emails):
                if isinstance(raw_emails, list):
                    emails = raw_emails
                elif isinstance(raw_emails, str):
                    emails = [e.strip() for e in raw_emails.split(",") if "@" in e]

            record = {
                "id": job_id,
                "site": site,
                "title": title,
                "company": company,
                "location": loc,
                "job_url": job_url,
                "job_url_direct": job_url_direct,
                "min_amount": min_amt,
                "max_amount": max_amt,
                "currency": currency,
                "interval": interval,
                "is_remote": is_remote,
                "description": description,
                "skills": skills,
                "skills_json": json.dumps(skills),
                "rate_tier": rate_tier,
                "emails": emails,
                "emails_json": json.dumps(emails),
                "posted_at": str(row.get("date_posted") or datetime.now(timezone.utc).isoformat())
            }
            normalized_records.append(record)

        logger.info(f"Successfully processed {len(normalized_records)} external job records.")
        return normalized_records
