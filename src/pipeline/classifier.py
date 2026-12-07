"""Stage 3: Rule-based Opportunity and Career Intelligence Classifier."""
import re
import json
import uuid
from datetime import datetime, timezone
from typing import Dict, Any, List, Tuple, Optional
from src.pipeline.filter_heuristic import HeuristicFilter

class OpportunityClassifier:
    """Classifies Reddit posts into Intent (A-E), Tech Fit (S1-S3), Commercial Signal (P1-P3), Action,
    and new validation experiment signals: Weekend Fit, Verification/Trust, Competition, Delivery Fit, and Opportunity Type.
    """

    # Explicit budget regex patterns: $500, $50/hr, €300, £1000, 15 LPA, 20 LPA, 1500 USD, etc.
    BUDGET_REGEX = re.compile(
        r"(\$\s*\d+[\d,]*(\.\d+)?(\s*/\s*hr|\s*/\s*hour|\s*k|\s*usd)?)|"
        r"(\b\d+[\d,]*\s*(usd|eur|gbp|inr|cad|aud)\b)|"
        r"(\b\d+\s*-\s*\d+\s*(lpa|lakhs?|k)\b)|"
        r"(\bbudget\s*[:=]?\s*\$?\d+)|"
        r"(\bpaid\b|\bretainer\b|\bhourly\s*rate\b|\bcompensation\b)",
        re.IGNORECASE
    )

    # 🟢 PRIMARY CORE Tech (Core engineering moat: Node, TypeScript, Python Web/APIs, Postgres, Webhooks, React, Stripe)
    PRIMARY_CORE_TECH = [
        "node", "nodejs", "node.js", "express", "expressjs", "express.js",
        "typescript", "react", "reactjs", "react.js", "nextjs", "next.js",
        "python", "fastapi", "django", "flask", "playwright",
        "postgres", "postgresql", "sql", "mysql", "mongodb", "sequelize",
        "rest api", "rest apis", "api", "apis", "api integration",
        "webhook", "webhooks", "stripe", "billing",
        "jwt", "oauth", "google oauth", "auth", "rbac",
        "admin panel", "admin dashboard", "database design", "backend"
    ]

    # 🟢 SECONDARY CORE Tech (General backend & fullstack terms)
    SECONDARY_CORE_TECH = [
        "javascript", "dashboard", "full stack", "fullstack"
    ]

    # 🟡 ADJACENT HIGH VALUE Tech (Delivery & orchestration tools, AI APIs, MCP)
    ADJACENT_HIGH_VALUE_TECH = [
        "n8n", "make.com", "zapier", "integromat",
        "ai api", "ai apis", "claude", "openai", "gpt-4", "gpt-4o",
        "ollama", "local llm", "llm", "llms", "mcp", "model context protocol",
        "workflow automation", "automation", "redis", "docker", "aws"
    ]
    ADJACENT_TECH = ADJACENT_HIGH_VALUE_TECH

    # 🟠 GAP Tech (Complex specialized platforms without CV overlap)
    GAP_TECH = [
        "langchain", "llamaindex", "multi-agent", "fine-tuning", "rag",
        "solidity", "smart contract", "smart contracts", "web3", "blockchain"
    ]

    # 🔴 OUT OF SCOPE Tech (Mobile native, CV, ML research)
    OUT_OF_SCOPE_TECH = [
        "flutter", "dart", "swift", "kotlin", "ios app", "android app", "ios", "android", "mobile app",
        "pytorch", "tensorflow", "computer vision", "opencv", "ml research", "model training",
        "embedded", "firmware", "c++", "rust embedded", "blender", "graphic design"
    ]

    # Operational business problem / system indicators
    BUSINESS_PROBLEM_REGEX = re.compile(
        r"\b("
        r"leads?|lead\s+generation|lead\s+qualification|lead\s+triage|crm|sales\s+pipeline|"
        r"invoic(?:e|ing)|billing|stripe|payment\s+reconciliation|accounting|"
        r"inventory|warehouse|order\s+fulfillment|supply\s+chain|shipping|"
        r"customer\s+support|churn|ticketing|onboarding|booking|scheduling|"
        r"compliance|data\s+sync|reporting|audit|analytics\s+pipeline|"
        r"struggl(?:e|ing)|headache|bottleneck|manual(?:ly)?|time-consuming|"
        r"bleeding|lost\s+leads?|wasting\s+time|can't\s+scale|"
        r"saas|b2b|client|customer|business|operational|company|agency|contractor|store|clinic"
        r")\b",
        re.IGNORECASE
    )

    # Purely personal / hobby exclusion (disqualifies from commercial business system)
    PERSONAL_HOBBY_REGEX = re.compile(
        r"\b(personal\s+tasks?|personal\s+notion|personal\s+habits?|my\s+personal|hobby|for\s+fun|just\s+playing\s+around)\b",
        re.IGNORECASE
    )

    # Backend / API / DB engineering depth indicators
    BACKEND_ENGINEERING_DEPTH_REGEX = re.compile(
        r"\b("
        r"postgres|postgresql|sql|mysql|mongodb|supabase|database|db|redis|"
        r"webhook|webhooks|rest\s+api|api\s+integration|rate[-\s]limit|idempotency?|queue|retry|retries|worker|"
        r"node|nodejs|node\.js|typescript|stripe|backend"
        r")\b",
        re.IGNORECASE
    )

    @classmethod
    def is_job_seeker(cls, title: str, body: str) -> Tuple[bool, str]:
        """Detect candidate/student self-promotion or job-seeking requests."""
        title_lower = (title or "").strip().lower()
        body_sample = (body or "")[:400].strip().lower()
        text_sample = f"{title_lower}\n{body_sample}"

        seeker_patterns = [
            r"\b(?:202[4-9]|final[-\s]year|cse|cs|bs|b\.?tech|fresher|student|graduate)\b.{0,80}\blooking\s+for\s+(?:an?\s+)?(?:paid\s+)?(?:sde|swe|ai|internship|role|job|guidance|advice|mentorship)\b",
            r"\blooking\s+for\s+(?:an?\s+)?(?:sde|swe|internship|entry[-\s]level\s+role|fresher\s+role|job|freelance\s+work|client|guidance|advice)\b",
            r"\bseeking\s+(?:an?\s+)?(?:internship|entry[-\s]level|junior|fresher|sde|role|job)\b",
            r"\bopen\s+to\s+(?:work|opportunities|new\s+roles|internship)\b",
            r"\bhire\s+me\b",
            r"\bi\s+need\s+a\s+job\b",
            r"\bavailable\s+for\s+(?:hire|work)\b"
        ]
        for pat in seeker_patterns:
            m = re.search(pat, text_sample)
            if m:
                # Exclude explicit employers: "we are looking for a developer"
                if not re.search(r"\b(?:we\s+are|company\s+is|team\s+is|looking\s+to\s+hire)\b", text_sample):
                    return True, f"Candidate job seeker self-promotion: '{m.group(0)}'"

        return False, ""

    @classmethod
    def extract_budget_confidence(cls, title: str, body: str) -> Dict[str, Any]:
        """Extracts quantitative budget signals and categorizes into TIER_A_HIGH_VALUE, TIER_B_MARKET, TIER_C_LOWBALL, or TIER_UNKNOWN."""
        text = f"{title}\n{body}".lower()
        # Normalize comma-separated numbers like $1,200 -> $1200 so regexes match uniformly
        text = re.sub(r"(\d),(\d)", r"\1\2", text)

        # 1. Check for exploitative / unpaid markers first
        exploitative_markers = [
            (r"\bunpaid\b", "Unpaid work"),
            (r"\b0%\s+salary\b", "Zero salary"),
            (r"\brevenue\s*share\s*only\b", "Revenue share only"),
            (r"\bequity\s*only\b", "Equity only"),
            (r"\bno\s+budget\b", "Stated no budget"),
            (r"\bvery\s+low\s+budget\b", "Stated very low budget"),
            (r"\btight\s+budget\b", "Tight budget"),
            (r"\bcheap\b", "Stated cheap rates")
        ]
        for pat, label in exploitative_markers:
            m = re.search(pat, text)
            if m:
                # If high compensation is also mentioned (e.g. $15k or $50/hr), do not flag as lowball
                if not re.search(r"\$\s*\d+k|\$\s*[5-9]\d\s*/\s*(?:hr|hour)|\$\s*[1-9]\d{3,}", text):
                    return {
                        "tier": "TIER_C_LOWBALL",
                        "label": "Lowball / Exploitative",
                        "evidence": f"{label}: '{m.group(0)}'",
                        "is_lowball": True
                    }

        # 2. Check for High Value markers ($50+/hr, $800+ fixed, $10k+, 15+ LPA)
        high_value_patterns = [
            (r"\$\s*([5-9]\d|[1-9]\d{2,})\s*/\s*(?:hr|hour)\b", "Hourly $50+/hr"),
            (r"\$\s*([89]\d{2}|[1-9]\d{3,})\b(?!\s*/\s*(?:mo|month|hr|hour))", "Fixed $800+"),
            (r"\$\s*([1-9]\d{1,2})k\b", "Annual/Contract $10k+"),
            (r"\$\s*([2-9]\d{3,}|1\d{4,})\s*/\s*(?:mo|month)\b", "Monthly $2,000+/mo"),
            (r"\b(1[5-9]|[2-9]\d)\s*(?:-|to)\s*\d+\s*(?:lpa|lakhs?)\b", "CTC 15+ LPA")
        ]
        for pat, label in high_value_patterns:
            m = re.search(pat, text)
            if m:
                return {
                    "tier": "TIER_A_HIGH_VALUE",
                    "label": "High-Value ($50+/hr or $800+ fixed)",
                    "evidence": f"{label}: '{m.group(0)}'",
                    "is_lowball": False
                }

        # 3. Check for Market Standard markers ($20-$49/hr, $200-$799 fixed, 6-14 LPA)
        market_patterns = [
            (r"\$\s*([2-4]\d)\s*/\s*(?:hr|hour)\b", "Hourly $20-$49/hr"),
            (r"\$\s*([2-7]\d{2})\b(?!\s*/\s*(?:mo|month|hr|hour))", "Fixed $200-$799"),
            (r"\$\s*(1\d{3})\s*/\s*(?:mo|month)\b", "Monthly $1,000-$1,999/mo"),
            (r"\b([6-9]|1[0-4])\s*(?:-|to)\s*\d+\s*(?:lpa|lakhs?)\b", "CTC 6-14 LPA"),
            (r"\b(?:competitive\s+salary|market\s+rate|standard\s+rate|paid\s+contract)\b", "Stated Competitive Market Rate")
        ]
        for pat, label in market_patterns:
            m = re.search(pat, text)
            if m:
                return {
                    "tier": "TIER_B_MARKET",
                    "label": "Market Standard ($20-$49/hr or $200-$800)",
                    "evidence": f"{label}: '{m.group(0)}'",
                    "is_lowball": False
                }

        # 4. Check for Quantitative Lowball Numerals (<$20/hr or <$200 fixed)
        lowball_numeric_patterns = [
            (r"\$\s*([1-9]|1[0-9])\s*/\s*(?:hr|hour)\b", "Sub-market hourly (< $20/hr)"),
            (r"\$\s*([1-9]|[1-9][0-9]|1[0-9]{2})\b(?!\s*k|\s*/\s*(?:mo|month|hr|hour))", "Sub-market fixed (< $200)")
        ]
        for pat, label in lowball_numeric_patterns:
            m = re.search(pat, text)
            if m:
                return {
                    "tier": "TIER_C_LOWBALL",
                    "label": "Lowball / Exploitative",
                    "evidence": f"{label}: '{m.group(0)}'",
                    "is_lowball": True
                }

        # 5. Fallback: Unknown
        return {
            "tier": "TIER_UNKNOWN",
            "label": "Unspecified Budget",
            "evidence": "No explicit budget numerals detected in post body",
            "is_lowball": False
        }

    def __init__(self):
        self.heuristic = HeuristicFilter()

    def classify(self, post: Dict[str, Any], semantic_score: float = 0.5, reference_timestamp: Optional[int] = None) -> Dict[str, Any]:
        """Classify a single raw Reddit post into a fully structured Opportunity object."""
        title = post.get("title", "")
        body = post.get("body", "")
        subreddit = post.get("subreddit", "")
        full_text = f"{title}\n{body}"
        created_utc = post.get("created_utc", 0)

        observed_facts: List[str] = []
        inferences: List[str] = []

        # ---------------------------------------------------------------------
        # 0. Ghost / Deleted / Stub Post Check (Intent E / IGNORE)
        # ---------------------------------------------------------------------
        author = post.get("author", "")
        is_ghost, ghost_reason = self.heuristic.is_ghost_or_deleted(title, body, author)
        if is_ghost:
            observed_facts.append(f"Identified ghost or deleted post: {ghost_reason}")
            return self._build_opportunity(
                post=post,
                intent="E",
                intent_conf=1.0,
                tech_fit="S3",
                tech_conf=0.99,
                comm_signal="P3",
                comm_conf=0.99,
                action="IGNORE",
                cv_match="CV_MATCH_OUTSIDE",
                category_bucket="NOISE",
                overall_conf=0.99,
                problem_summary=f"Ghost post or removed content ({ghost_reason}).",
                buyer_ev="None. Content was deleted or author account is gone.",
                tech_match="N/A",
                comm_ev="N/A",
                observed=observed_facts,
                inferences=["Deleted or stub posts cannot be acted upon."],
                next_step="Ignore post.",
                weekend_fit="UNKNOWN",
                verification_status="SUSPICIOUS",
                verification_signals=["ghost_or_deleted_post"],
                competition_signal="UNKNOWN",
                competition_reasons=["ghost post"],
                competition_level="UNKNOWN",
                competition_confidence="LOW",
                applicant_count=None,
                engagement_velocity=0.0,
                competition_evidence=["ghost post"],
                priority_tier="P4",
                differentiation_angle=None,
                delivery_fit="OUTSIDE_SCOPE",
                opportunity_type="GHOST_POST",
                risk_flags=["GHOST_OR_DELETED_POST"],
                why_matched="Post content was deleted, removed, or is an empty/stub post."
            )

        # ---------------------------------------------------------------------
        # 0.1 Job-Seeker / Candidate Self-Promotion Check (Intent E / IGNORE)
        # ---------------------------------------------------------------------
        is_seeker, seeker_reason = self.is_job_seeker(title, body)
        if is_seeker:
            observed_facts.append(f"Identified candidate job seeker: {seeker_reason}")
            return self._build_opportunity(
                post=post,
                intent="E",
                intent_conf=0.98,
                tech_fit="S3",
                tech_conf=0.95,
                comm_signal="P3",
                comm_conf=0.95,
                action="IGNORE",
                cv_match="CV_MATCH_OUTSIDE",
                category_bucket="NOISE",
                overall_conf=0.98,
                problem_summary="Job seeker / student self-promotion, not a client hiring post.",
                buyer_ev="None. Poster is looking for work.",
                tech_match="N/A",
                comm_ev="N/A",
                observed=observed_facts,
                inferences=["Candidate seeking employment has zero buyer potential."],
                next_step="Ignore post.",
                weekend_fit="NOT_FEASIBLE",
                verification_status="SUSPICIOUS",
                verification_signals=["job_seeker_self_promotion"],
                competition_signal="UNKNOWN",
                competition_reasons=["job seeker"],
                competition_level="UNKNOWN",
                competition_confidence="LOW",
                applicant_count=None,
                engagement_velocity=0.0,
                competition_evidence=["job seeker"],
                priority_tier="P4",
                differentiation_angle=None,
                delivery_fit="OUTSIDE_SCOPE",
                opportunity_type="JOB_SEEKER_POST",
                risk_flags=["CANDIDATE_JOB_SEEKER"],
                why_matched="Candidate seeking a job or internship."
            )

        # ---------------------------------------------------------------------
        # 1. Vendor & Noise Check (Intent E)
        # ---------------------------------------------------------------------
        is_vendor, vendor_reason = self.heuristic.is_vendor_noise(title, body)
        if is_vendor:
            observed_facts.append(f"Identified vendor/self-promotion pattern: {vendor_reason}")
            return self._build_opportunity(
                post=post,
                intent="E",
                intent_conf=0.95,
                tech_fit="S3",
                tech_conf=0.90,
                comm_signal="P3",
                comm_conf=0.95,
                action="IGNORE",
                cv_match="CV_MATCH_OUTSIDE",
                category_bucket="NOISE",
                overall_conf=0.95,
                problem_summary="Vendor advertising, freelancer promotion, or marketing noise.",
                buyer_ev="None. Poster is marketing services or seeking clients.",
                tech_match="N/A",
                comm_ev="N/A",
                observed=observed_facts,
                inferences=["Self-promotion content has zero buying potential."],
                next_step="Ignore post.",
                weekend_fit="UNKNOWN",
                verification_status="SUSPICIOUS",
                verification_signals=["removed_or_vendor_noise"],
                competition_signal="UNKNOWN",
                competition_reasons=["vendor self-promotion"],
                competition_level="UNKNOWN",
                competition_confidence="LOW",
                applicant_count=None,
                engagement_velocity=0.0,
                competition_evidence=["vendor self-promotion"],
                priority_tier="P4",
                differentiation_angle=None,
                delivery_fit="OUTSIDE_SCOPE",
                opportunity_type="IGNORE",
                risk_flags=["vendor_noise"],
                why_matched="Vendor advertising or freelancer self-promotion."
            )

        # ---------------------------------------------------------------------
        # 2. Currentness Calculation
        # ---------------------------------------------------------------------
        now_ts = int(datetime.now(timezone.utc).timestamp())
        age_days = max(0, (now_ts - created_utc) / 86400.0)

        if age_days <= 14:
            currentness = "C1"
            observed_facts.append(f"Post is {age_days:.1f} days old (within prime 0-14d C1 window).")
        elif age_days <= 30:
            currentness = "C2"
            observed_facts.append(f"Post is {age_days:.1f} days old (within 15-30d C2 window).")
        else:
            currentness = "C3"
            observed_facts.append(f"Post is {age_days:.1f} days old (archival/intelligence 31-90d C3 window).")

        # ---------------------------------------------------------------------
        # 3. Commercial Signal Extraction (P1, P2, P3) & Budget Confidence
        # ---------------------------------------------------------------------
        budget_analysis = self.extract_budget_confidence(title, body)
        budget_tier = budget_analysis["tier"]
        is_lowball = budget_analysis.get("is_lowball", False)

        raw_budget_matches = [m[0] or m[3] or m[5] or m[7] or m[8] for m in self.BUDGET_REGEX.findall(full_text) if any(m)]
        # Exclude zero, free, or equity mentions: $0, 0 usd, $0.00, $0/hr, budget: $0
        budget_matches = [
            b for b in raw_budget_matches
            if b and not re.search(r"^(\$\s*0+(\.0+)?(\s*(usd|hr|hour))?|0+\s*(usd|eur|gbp|inr)|budget\s*[:=]?\s*\$?0+)$", b.strip(), re.IGNORECASE)
        ]

        # Check for equity only
        is_equity_only = bool(re.search(r"\b(equity only|unpaid until funding|sweat equity|100% equity|no salary|unpaid co-founder)\b", full_text, re.IGNORECASE))

        if is_lowball or is_equity_only:
            commercial_signal = "P3"
            commercial_conf = 0.95
            comm_evidence = f"Lowball / exploitative or unpaid terms ({budget_analysis['evidence']})."
            observed_facts.append(f"Lowball/unpaid budget detected: {budget_analysis['evidence']}")
        elif budget_matches:
            commercial_signal = "P1"
            commercial_conf = 0.90
            comm_evidence = f"Explicit compensation/budget mentioned: {', '.join(budget_matches[:3])} ({budget_analysis['label']})"
            observed_facts.append(f"Observed budget or compensation tokens: {', '.join(budget_matches[:3])} ({budget_analysis['label']})")
        else:
            # Check for P2: Business operational pain or tool evaluation
            business_kw = self.heuristic.evaluate_keywords(title, body)
            if len(business_kw["pain_matches"]) >= 2 and subreddit in ["smallbusiness", "Entrepreneur", "sweatystartup", "NoCode", "Zapier", "SaaS", "shopify", "ecommerce", "msp", "realestate", "logistics"]:
                commercial_signal = "P2"
                commercial_conf = 0.70
                comm_evidence = "Operational business discussing active workflow bottlenecks in commercial subreddit."
                observed_facts.append(f"Active business discussion in r/{subreddit}.")
                inferences.append("Operational bottleneck may support paid automation if ROI is clear, but no explicit budget is stated.")
            else:
                commercial_signal = "P3"
                commercial_conf = 0.85
                comm_evidence = "No explicit budget, rate, or clear commercial intent identified."
                observed_facts.append("No commercial budget or rate found in post.")

        # ---------------------------------------------------------------------
        # 4. Technical Fit & CV Match Extraction
        # ---------------------------------------------------------------------
        title_lower = title.lower()
        text_lower = full_text.lower()
        matched_out = [t for t in self.OUT_OF_SCOPE_TECH if re.search(r"\b" + re.escape(t) + r"\b", text_lower)]
        matched_gap = [t for t in self.GAP_TECH if re.search(r"\b" + re.escape(t) + r"\b", text_lower)]
        matched_primary = [t for t in self.PRIMARY_CORE_TECH if re.search(r"\b" + re.escape(t) + r"\b", text_lower)]
        matched_secondary = [t for t in self.SECONDARY_CORE_TECH if re.search(r"\b" + re.escape(t) + r"\b", text_lower)]
        matched_adjacent = [t for t in self.ADJACENT_TECH if re.search(r"\b" + re.escape(t) + r"\b", text_lower)]

        gap_in_title = any(re.search(r"\b" + re.escape(t) + r"\b", title_lower) for t in self.GAP_TECH)

        # Check if the post is automation-focused (n8n, make.com, zapier, workflow automation)
        is_automation_focused = bool(
            any(re.search(r"\b" + re.escape(t) + r"\b", text_lower) for t in ["n8n", "make.com", "zapier", "integromat", "workflow automation"])
        )

        if matched_out:
            technical_fit = "S3"
            cv_match = "CV_MATCH_OUTSIDE"
            tech_conf = 0.90
            tech_match = f"OUT OF SCOPE: Requires non-backend/mobile specialization: {', '.join(matched_out)}"
            observed_facts.append(f"Requires out-of-scope technologies: {', '.join(matched_out)}")
        elif is_automation_focused:
            # Gating Rule:
            # Automation/n8n is an orchestration layer, NOT an automatic S1.
            # S1 requires BOTH:
            # 1. Concrete business system / problem (not personal hobby or generic hype)
            # 2. Meaningful backend/API/DB/webhook engineering depth
            has_personal_disqualifier = bool(self.PERSONAL_HOBBY_REGEX.search(text_lower))
            has_biz_problem = bool(self.BUSINESS_PROBLEM_REGEX.search(text_lower)) and not has_personal_disqualifier
            has_backend_depth = bool(self.BACKEND_ENGINEERING_DEPTH_REGEX.search(text_lower))

            if has_biz_problem and has_backend_depth:
                technical_fit = "S1"
                cv_match = "CV_MATCH_STRONG"
                tech_conf = 0.85
                tech_match = "STRONG: Automation workflow backed by concrete business system and backend engineering depth"
                observed_facts.append("Automation opportunity validated: combines real commercial workflow with core backend/DB/API engineering.")
            else:
                technical_fit = "S2"
                cv_match = "CV_MATCH_PARTIAL"
                tech_conf = 0.75
                if has_personal_disqualifier:
                    tech_match = "PARTIAL: Automation for personal/hobby task without commercial business system"
                    observed_facts.append("Automation opportunity demoted to S2: personal/hobby scope lacking commercial business context.")
                elif not has_backend_depth:
                    tech_match = "PARTIAL: Automation/orchestration without sufficient backend/database/API depth"
                    observed_facts.append("Automation opportunity demoted to S2: lacks backend/database/API engineering depth.")
                else:
                    tech_match = "PARTIAL: Generic automation/agent request without concrete business problem"
                    observed_facts.append("Automation opportunity demoted to S2: lacks concrete commercial business problem.")
        elif gap_in_title and not matched_primary:
            technical_fit = "S3"
            cv_match = "CV_MATCH_GAP"
            tech_conf = 0.85
            tech_match = f"GAP: Specifically seeks specialized platform ({', '.join(matched_gap)}) not on CV"
            observed_facts.append(f"Skill GAP: Title specifically seeks specialized platform ({', '.join(matched_gap)}) not established on CV.")
        elif matched_primary:
            if gap_in_title:
                technical_fit = "S2"
                cv_match = "CV_MATCH_PARTIAL"
                tech_conf = 0.70
                tech_match = f"PARTIAL: Focuses on {', '.join(matched_gap)}, though primary CV tech ({', '.join(matched_primary)}) mentioned"
                observed_facts.append(f"Mixed opportunity: core CV skills present ({', '.join(matched_primary)}) but focuses on {', '.join(matched_gap)}.")
            else:
                technical_fit = "S1"
                cv_match = "CV_MATCH_STRONG"
                tech_conf = min(0.95, 0.75 + (len(matched_primary) * 0.05))
                tech_match = f"STRONG: Direct match with CV skills: {', '.join(matched_primary)}"
                observed_facts.append(f"Direct match with established CV skills (CORE): {', '.join(matched_primary)}")
        elif matched_secondary and matched_adjacent:
            technical_fit = "S2"
            cv_match = "CV_MATCH_PARTIAL"
            tech_conf = 0.70
            tech_match = f"PARTIAL: Matches adjacent tech with general backend: {', '.join(matched_adjacent)}"
            observed_facts.append(f"Matches adjacent technologies: {', '.join(matched_adjacent)}")
        elif matched_gap:
            technical_fit = "S3"
            cv_match = "CV_MATCH_GAP"
            tech_conf = 0.80
            tech_match = f"GAP: Requires specialized tools ({', '.join(matched_gap)}) without primary CV skills"
            observed_facts.append(f"Skill GAP: requires {', '.join(matched_gap)} without primary CV backend technologies.")
        elif matched_adjacent:
            technical_fit = "S2"
            cv_match = "CV_MATCH_PARTIAL"
            tech_conf = 0.65
            tech_match = f"PARTIAL: Adjacent tech: {', '.join(matched_adjacent)}"
            observed_facts.append(f"Matches adjacent tech: {', '.join(matched_adjacent)}")
        else:
            technical_fit = "S3"
            cv_match = "CV_MATCH_OUTSIDE"
            tech_conf = 0.60
            tech_match = "Generic software / non-matching tech stack."

        # ---------------------------------------------------------------------
        # 5. Delivery Fit Extraction
        # ---------------------------------------------------------------------
        delivery_fit = self._extract_delivery_fit(
            matched_out=matched_out,
            matched_gap=matched_gap,
            matched_primary=matched_primary,
            matched_secondary=matched_secondary,
            matched_adjacent=matched_adjacent,
            cv_match=cv_match,
            full_text=full_text
        )

        # ---------------------------------------------------------------------
        # 6. Intent Extraction (A, B, C, D, E)
        # ---------------------------------------------------------------------
        kw_info = self.heuristic.evaluate_keywords(title, body)
        hiring_matches = kw_info["hiring_matches"]
        pain_matches = kw_info["pain_matches"]
        is_founder_story = bool(re.search(
            r"\b(i built|milestone|live since|when is it enough|why do|i went through|opened up an api|launched|open-sourced|my solo saas|feedback on my|showcase)\b",
            title_lower
        ))

        # Check explicit hiring post (A)
        is_hiring_title = bool(re.search(r"\[hiring\]|\bhiring\b|\blooking to hire\b", title, re.IGNORECASE))
        if is_hiring_title or (len(hiring_matches) >= 2 and subreddit in ["forhire", "hiredev", "developers_hire", "devjobs", "hireaideveloper", "FullStackDevelopers"]):
            intent = "A"
            intent_conf = 0.90
            problem_summary = f"Explicit hiring listing: {title[:100]}"
            buyer_evidence = f"Poster is recruiting developers (matches: {', '.join(hiring_matches)})"
            observed_facts.append("Title/subreddit indicates explicit hiring recruitment.")
        # Check explicit outsourcing (B)
        elif any(phrase in text_lower for phrase in ["need someone to build", "looking for contractor", "can someone build this", "pay you to build", "need a developer to"]):
            intent = "B"
            intent_conf = 0.85
            problem_summary = f"Explicit custom development or automation request: {title[:100]}"
            buyer_evidence = "Poster explicitly requests someone to build or automate a specific solution."
            observed_facts.append("Poster explicitly requests paid assistance to build a custom solution.")
        # Check latent business pain (C) vs founder storytelling / community discussion (D)
        elif not is_founder_story and len(pain_matches) >= 2 and subreddit in ["smallbusiness", "Entrepreneur", "sweatystartup", "NoCode", "Zapier", "SaaS"]:
            intent = "C"
            intent_conf = 0.75
            problem_summary = f"Latent operational pain: {title[:100]}"
            buyer_evidence = f"Operator is experiencing manual workflow bottlenecks ({', '.join(pain_matches[:3])})."
            observed_facts.append(f"Business owner describes manual operational friction: {', '.join(pain_matches[:3])}.")
            inferences.append("High probability of manual labor overhead that can be automated via scripts/internal dashboard.")
        elif len(pain_matches) >= 1 or subreddit in ["developersIndia", "SaaS"] or is_founder_story:
            intent = "D"
            intent_conf = 0.65
            problem_summary = f"Operational/career discussion: {title[:100]}"
            buyer_evidence = "Discussion of a problem, founder story, compensation, or interview topic without explicit hiring."
            observed_facts.append("Discussion without explicit hiring or procurement intent.")
        else:
            intent = "E"
            intent_conf = 0.70
            problem_summary = f"General discussion or irrelevant post: {title[:100]}"
            buyer_evidence = "No buyer or hiring intent detected."

        # ---------------------------------------------------------------------
        # 7. Opportunity Type Extraction
        # ---------------------------------------------------------------------
        opp_type = self._extract_opportunity_type(
            title=title,
            body=body,
            full_text=full_text,
            subreddit=subreddit,
            intent=intent,
            budget_matches=budget_matches
        )

        # ---------------------------------------------------------------------
        # 8. Weekend Fit Extraction
        # ---------------------------------------------------------------------
        weekend_fit = self._extract_weekend_fit(
            opp_type=opp_type,
            delivery_fit=delivery_fit,
            full_text=full_text,
            budget_matches=budget_matches
        )

        # ---------------------------------------------------------------------
        # 9. Verification & Trust Signals & Risk Flags
        # ---------------------------------------------------------------------
        verification_status, verification_signals, risk_flags = self._extract_verification_and_risks(
            post=post,
            full_text=full_text,
            budget_matches=budget_matches
        )
        if budget_tier == "TIER_C_LOWBALL":
            if "LOWBALL_OR_EXPLOITATIVE_BUDGET" not in risk_flags:
                risk_flags.append("LOWBALL_OR_EXPLOITATIVE_BUDGET")

        # ---------------------------------------------------------------------
        # 10. Competition Signal & Reasons (Competition Intelligence v2)
        # ---------------------------------------------------------------------
        comp_data = self._extract_competition(
            post=post,
            full_text=full_text,
            opp_type=opp_type,
            weekend_fit=weekend_fit,
            budget_matches=budget_matches,
            reference_timestamp=reference_timestamp
        )
        competition_level = comp_data["competition_level"]
        competition_confidence = comp_data["competition_confidence"]
        applicant_count = comp_data["applicant_count"]
        engagement_velocity = comp_data["engagement_velocity"]
        competition_evidence = comp_data["competition_evidence"]
        is_stale = comp_data["is_stale"]

        # Backwards compatible alias
        competition_signal = "LOWER_APPARENT" if competition_level == "LOW_APPARENT" else competition_level
        competition_reasons = competition_evidence

        # ---------------------------------------------------------------------
        # 11. Technical Differentiation Check & Priority Tier Assignment
        # ---------------------------------------------------------------------
        differentiation_angle = self._detect_differentiation(
            full_text=full_text,
            matched_primary=matched_primary
        )

        priority_tier = self._assign_priority_tier(
            cv_match=cv_match,
            delivery_fit=delivery_fit,
            competition_level=competition_level,
            is_stale=is_stale,
            differentiation_angle=differentiation_angle,
            intent=intent
        )

        # ---------------------------------------------------------------------
        # 12. Category Bucket Assignment (5 Buckets)
        # ---------------------------------------------------------------------
        if is_vendor or cv_match in ["CV_MATCH_OUTSIDE", "OUT_OF_SCOPE"]:
            category_bucket = "NOISE"
        elif cv_match == "CV_MATCH_STRONG" and intent == "A":
            category_bucket = "DIRECT_JOB_MATCH"
        elif cv_match == "CV_MATCH_STRONG" and intent == "B":
            category_bucket = "FREELANCE_BUSINESS_APP"
        elif cv_match == "CV_MATCH_PARTIAL" and intent in ["A", "B"]:
            category_bucket = "ADJACENT_OPPORTUNITY"
        elif intent == "C":
            category_bucket = "BUSINESS_PAIN"
        else:
            category_bucket = "NOISE"

        # ---------------------------------------------------------------------
        # 13. Why Matched Rationale
        # ---------------------------------------------------------------------
        why_matched = self._build_why_matched(
            title=title,
            opp_type=opp_type,
            cv_match=cv_match,
            delivery_fit=delivery_fit,
            weekend_fit=weekend_fit,
            matched_primary=matched_primary,
            matched_adjacent=matched_adjacent,
            budget_matches=budget_matches
        )

        # ---------------------------------------------------------------------
        # 14. Action Assignment (Competition-Calibrated)
        # ---------------------------------------------------------------------
        overall_conf = round((intent_conf * 0.4) + (tech_conf * 0.3) + (commercial_conf * 0.3), 2)
        has_commercial = (commercial_signal in ["P1", "P2"]) and ("equity_only" not in risk_flags)
        is_actionable_current = currentness in ["C1", "C2"]
        is_safe = (verification_status != "SUSPICIOUS") and (not any(f in risk_flags for f in [
            "upfront_payment_requested", "equipment_purchase_scam", "crypto_payment_required", "unrealistic_scope_for_budget"
        ]))

        if is_stale:
            action = "IGNORE"
            priority_tier = "P4"
            next_step = "Do not reach out (position closed, filled, or thread archived)."
        elif not is_safe or verification_status == "SUSPICIOUS":
            action = "IGNORE"
            priority_tier = "P4"
            next_step = "Do not reach out (suspicious/unrealistic scope or scam risk)."
        elif budget_tier == "TIER_C_LOWBALL":
            action = "IGNORE"
            priority_tier = "P4"
            next_step = f"Do not reach out (lowball or exploitative compensation: {budget_analysis['evidence']})."
        elif (
            cv_match in ["CV_MATCH_STRONG", "CV_MATCH_PARTIAL"]
            and delivery_fit in ["CAN_DELIVER", "CAN_DELIVER_WITH_ADJACENT_LEARNING"]
            and (has_commercial or opp_type == "REFERRAL")
            and is_actionable_current
            and opp_type in ["FULL_TIME", "CONTRACT", "FIXED_SCOPE_FREELANCE", "SMALL_GIG", "REFERRAL"]
            and (cv_match == "CV_MATCH_STRONG" or overall_conf >= 0.75)
        ):
            if opp_type == "REFERRAL":
                action = "DM_NOW"
                priority_tier = "P1"
                next_step = "[P1 - Referral] Direct internal employee referral. Reach out to insider with tailored CV."
            elif weekend_fit == "REVIEW":
                action = "RESEARCH_FIRST"
                next_step = f"[{priority_tier}] Potentially relevant freelance gig, but commitment/timeline details require manual review before DM."
            elif priority_tier == "P1":
                action = "DM_NOW"
                next_step = "[P1 - Attack Now] Low apparent competition + strong fit. Send targeted technical pitch with portfolio/GitHub link."
            elif priority_tier == "P2":
                action = "DM_NOW"
                next_step = "[P2 - Attack Quickly] Fresh/unknown competition. Reach out quickly before thread crowds."
            elif priority_tier == "P3":
                action = "DM_NOW"
                diff_label = f" (lead with {differentiation_angle})" if differentiation_angle else ""
                next_step = f"[P3 - Selective Attack] High competition{diff_label}. Tailor specialized pitch emphasizing unique technical fit."
            else:
                # P4
                action = "RESEARCH_FIRST" if cv_match == "CV_MATCH_STRONG" else "IGNORE"
                next_step = "[P4 - Deprioritize] Crowded competition or partial fit. Focus on P1/P2/differentiated P3 leads first."
        elif opp_type == "REFERRAL" and is_safe:
            if is_actionable_current:
                action = "DM_NOW" if cv_match != "OUTSIDE" else "RESEARCH_FIRST"
                priority_tier = "P1" if cv_match != "OUTSIDE" else "P2"
                next_step = (
                    "[P1 - Referral] Direct internal employee referral. Reach out to insider with tailored CV."
                    if cv_match != "OUTSIDE"
                    else "[P2 - Referral] Direct internal referral for adjacent/specialized tech. Review role match before DM."
                )
            else:
                action = "OBSERVE"
                priority_tier = "P4"
                next_step = "Historical employee referral thread. Useful for company opening and salary benchmark archives."
        elif opp_type == "CLIENT_PAIN" and has_commercial and is_actionable_current:
            action = "RESEARCH_FIRST"
            next_step = "Latent business pain. Formulate a value-first technical solution proposal."
        elif cv_match in ["CV_MATCH_STRONG", "CV_MATCH_PARTIAL"] and has_commercial and is_actionable_current:
            action = "RESEARCH_FIRST"
            next_step = "Adjacent or contract opportunity. Review technical stack carefully before outreach."
        elif opp_type in ["CAREER_INTELLIGENCE", "DISCUSSION"]:
            action = "OBSERVE"
            next_step = "Archive for career/market intelligence."
        elif currentness == "C3" and has_commercial and cv_match in ["CV_MATCH_STRONG", "CV_MATCH_PARTIAL"]:
            action = "OBSERVE"
            next_step = "Older archival opportunity matching CV stack."
        else:
            action = "IGNORE"
            next_step = "Do not reach out (out of scope, vendor noise, scam flag, zero budget, or low commercial intent)."

        # Priority tiers P1, P2, P3 represent active outreach pipelines.
        # Disqualified (IGNORE) or archival (OBSERVE) posts must be P4.
        if action in ["IGNORE", "OBSERVE"]:
            priority_tier = "P4"

        return self._build_opportunity(
            post=post,
            intent=intent,
            intent_conf=intent_conf,
            tech_fit=technical_fit,
            tech_conf=tech_conf,
            comm_signal=commercial_signal,
            comm_conf=commercial_conf,
            action=action,
            cv_match=cv_match,
            category_bucket=category_bucket,
            overall_conf=overall_conf,
            problem_summary=problem_summary,
            buyer_ev=buyer_evidence,
            tech_match=tech_match,
            comm_ev=comm_evidence,
            observed=observed_facts,
            inferences=inferences,
            next_step=next_step,
            currentness=currentness,
            weekend_fit=weekend_fit,
            verification_status=verification_status,
            verification_signals=verification_signals,
            competition_signal=competition_signal,
            competition_reasons=competition_reasons,
            competition_level=competition_level,
            competition_confidence=competition_confidence,
            applicant_count=applicant_count,
            engagement_velocity=engagement_velocity,
            competition_evidence=competition_evidence,
            priority_tier=priority_tier,
            differentiation_angle=differentiation_angle,
            delivery_fit=delivery_fit,
            opportunity_type=opp_type,
            risk_flags=risk_flags,
            why_matched=why_matched,
            budget_tier=budget_tier
        )

    def _extract_delivery_fit(
        self,
        matched_out: List[str],
        matched_gap: List[str],
        matched_primary: List[str],
        matched_secondary: List[str],
        matched_adjacent: List[str],
        cv_match: str,
        full_text: str
    ) -> str:
        text_lower = full_text.lower()
        # Explicit hard outside-of-scope fields
        if matched_out:
            return "OUTSIDE_SCOPE"
        # Deep ML research / training / computer vision / native mobile
        if re.search(r"\b(computer vision|opencv|ml research|train(?:ing)?\s+(?:llm|model)|fine-tuning|pre-training|pytorch|tensorflow|ios\s+developer|android\s+developer|swift|flutter)\b", text_lower):
            return "OUTSIDE_SCOPE"
        # Specialized AI/agent or platform gaps without core stack
        if (matched_gap or re.search(r"\b(langchain|llamaindex|multi-agent)\b", text_lower)) and not matched_primary:
            return "SIGNIFICANT_GAP"
        if cv_match == "CV_MATCH_STRONG":
            return "CAN_DELIVER"
        if cv_match == "CV_MATCH_PARTIAL":
            return "CAN_DELIVER_WITH_ADJACENT_LEARNING"
        return "OUTSIDE_SCOPE"

    def _extract_opportunity_type(
        self,
        title: str,
        body: str,
        full_text: str,
        subreddit: str,
        intent: str,
        budget_matches: List[str]
    ) -> str:
        text_lower = full_text.lower()
        title_lower = title.lower()

        if intent == "E":
            return "IGNORE"

        # 1. Referral detection (Insiders offering referrals)
        is_seeking_referral = bool(re.search(
            r"\b(seeking\s+(?:a\s+)?referral|looking\s+for\s+(?:a\s+)?referral|need\s+(?:a\s+)?referral|"
            r"can\s+refer\s+me|refer\s+me|anyone\s+can\s+refer|open\s+to\s+referrals?|"
            r"looking\s+for\s+an?\s+internship|looking\s+for\s+(?:my\s+next\s+)?opportunity|"
            r"unable\s+to\s+find\s+a\s+role|laid\s+off|not\s+getting\s+any\s+interview\s+calls)\b",
            text_lower
        ))
        is_offering_referral = bool(re.search(
            r"\b(dm\s+(?:me\s+)?for\s+referral|i\s+can\s+refer|can\s+refer\s+you|happy\s+to\s+refer|"
            r"giving\s+referrals?|providing\s+referrals?|referrals?\s+available|referrals?\s+open|"
            r"openings?\s+at\s+my\s+company|we\s+are\s+hiring\s+at|referral\s+thread)\b",
            text_lower
        ))
        if is_offering_referral and not is_seeking_referral:
            return "REFERRAL"

        # 2. Career intelligence (developersIndia or salary/interview discussion or candidate seeking referral)
        if is_seeking_referral or subreddit == "developersIndia" or re.search(r"\b(salary|ctc|lpa|hike|notice period|interview rounds?|interview questions?|interview experience|offer letter)\b", text_lower):
            if intent in ["C", "D"] or not re.search(r"\[hiring\]|\bhiring\b", title_lower):
                return "CAREER_INTELLIGENCE"

        # 3. Latent business pain
        if intent == "C":
            return "CLIENT_PAIN"

        # 4. General discussion
        if intent == "D":
            return "DISCUSSION"

        # For hiring / outsourcing (Intent A or B)
        # 5. Annual full-time salary / compensation indicators
        has_annual_comp = bool(re.search(
            r"(\/\s*yr|\/\s*year|per\s*year|\bannually\b|\b1[0-9]{2}k\s*[-–/]|1[0-9]{2}k/yr|\b2[0-9]{2}k\s*[-–/]|2[0-9]{2}k/yr|annual\s*salary|salary:?\s*\$|\b1[0-9]{2}k\b|\b2[0-9]{2}k\b|benefits|401k|equity\s*\+\s*salary)",
            text_lower
        ))
        is_corporate_role = bool(re.search(
            r"\b(staff\s+software|lead\s+monitoring|lead\s+software|lead\s+engineer|principal\s+software|head\s+of\s+engineering|director\s+of\s+engineering|bachelor's\s+degree|8\+\s*years|hybrid\b|commutable\s+distance|authorized\s+to\s+work\s+in\s+the\s+us)\b",
            text_lower
        ))
        if is_corporate_role or has_annual_comp:
            return "FULL_TIME"

        # 6. Contract indicators (monthly rates, retainer, dedicated contractor) take priority if explicit contract/monthly stated
        if re.search(r"\b(contract|contractor|retainer|/month|/mo|per month|\$\s*[1-5],?000\s*/\s*mo|\$\s*2,?500|\$\s*3,?000/mo|monthly rate|ongoing contract|long[-\s]term contract)\b", text_lower):
            return "CONTRACT"

        # 7. Full-time permanent indicators (W2, etc.)
        if re.search(r"\b(full[-\s]time|permanent|w2)\b", text_lower):
            return "FULL_TIME"

        # 8. Small gig indicators: <= $400 or quick task / script / rate limit / bug fix
        has_small_gig_kw = bool(re.search(
            r"\b(script|quick fix|bug fix|concurrency|rate[-\s]limit|one[-\s]time task|72h|48h|small task|few hours|debug|webhook fix|api task)\b",
            text_lower
        ))
        has_small_num = False
        has_mvp_num = False
        for b in budget_matches:
            digits = re.findall(r"\d+", b.replace(",", ""))
            if digits:
                val = int(digits[0])
                if "/hr" not in b.lower() and "/hour" not in b.lower() and "lpa" not in b.lower():
                    if 0 < val <= 400:
                        has_small_num = True
                    elif 500 <= val <= 2500:
                        has_mvp_num = True

        if has_small_num or has_small_gig_kw:
            return "SMALL_GIG"

        # 9. Fixed scope freelance (MVP, prototype, milestone, $500-$2000)
        if has_mvp_num or re.search(r"\b(mvp|prototype|fixed[-\s]scope|fixed[-\s]price|milestone|project[-\s]based|build an app|build a web app|landing page \+ backend)\b", text_lower):
            return "FIXED_SCOPE_FREELANCE"

        # Default fallback for Intent A / B
        return "CONTRACT" if "contract" in text_lower else "FIXED_SCOPE_FREELANCE"

    def _extract_weekend_fit(
        self,
        opp_type: str,
        delivery_fit: str,
        full_text: str,
        budget_matches: List[str]
    ) -> str:
        text_lower = full_text.lower()

        # Hard reject 1: Scope / skill mismatch or scams
        if delivery_fit in ["SIGNIFICANT_GAP", "OUTSIDE_SCOPE"]:
            return "NOT_FEASIBLE"

        # Check explicit part-time commitment (4-20 hrs/week, part-time)
        is_part_time_hours = bool(re.search(r"\b(part[-\s]time|[1-2]?[0-9]\s*h(?:ours?)?/(?:week|wk)|[1-4]\s*hours/day)\b", text_lower))
        if is_part_time_hours and not re.search(r"\b(full[-\s]time|40\s*hours?|6\+?\s*months?|annual\s*salary|\/yr|\/year)\b", text_lower):
            return "PART_TIME"

        # Hard reject 2: Long-term / corporate / full-time commitment
        # e.g., 6+ months, long-term, ongoing, permanent, 40 hrs/wk, 5 days/week, annual salary, benefits, join our team,
        # /yr, /year, per year, or "7+ years" combined with ongoing/hourly role
        has_long_term_marker = bool(re.search(
            r"\b(6\+?\s*months?|long[-\s]term|ongoing|permanent|full[-\s]time|40\s*hours?|40\+?\s*hrs?|"
            r"5\s*days/week|annual\s*salary|employee\s*benefits|join\s*our\s*team|"
            r"staff\s+software|lead\s+monitoring|lead\s+software|lead\s+engineer|principal\s+software|"
            r"head\s+of\s+engineering|director\s+of\s+engineering|hybrid\b|commutable\s+distance|"
            r"authorized\s+to\s+work\s+in\s+the\s+us|per\s*year|\bannually\b)\b|"
            r"(\/\s*yr|\/\s*year|1[0-9]{2}k/yr|2[0-9]{2}k/yr)",
            text_lower
        ))
        has_senior_ongoing = bool(re.search(r"\b[789]\+?\s*years?\b", text_lower) and re.search(r"\b(position|role|contract|monthly|ongoing|duration)\b", text_lower))

        if opp_type == "FULL_TIME" or has_long_term_marker or has_senior_ongoing:
            return "LONG_TERM"

        # Check for non-hiring intents / referrals
        if opp_type in ["CLIENT_PAIN", "CAREER_INTELLIGENCE", "DISCUSSION", "REFERRAL", "IGNORE"]:
            return "UNKNOWN"

        # Check budget numbers
        min_budget = None
        max_budget = None
        for b in budget_matches:
            digits = re.findall(r"\d+", b.replace(",", ""))
            if digits and "/hr" not in b.lower() and "/hour" not in b.lower() and "lpa" not in b.lower():
                val = int(digits[0])
                if min_budget is None or val < min_budget:
                    min_budget = val
                if max_budget is None or val > max_budget:
                    max_budget = val

        # Mandatory weekday availability constraint
        has_weekday_constraint = bool(re.search(
            r"\b(9-5|daily\s*standup|core\s*hours|business\s*hours|weekday\s*availability|must\s*be\s*available\s*during\s*the\s*day)\b",
            text_lower
        ))

        # Check quick task keywords (<= 16 hours)
        is_small_task_kw = bool(re.search(
            r"\b(script|quick\s*fix|bug\s*fix|concurrency|rate[-\s]limit|one[-\s]time\s*task|72h|48h|few\s*hours|small\s*task|debug\s*an?\s*issue|webhook\s*fix|api\s*task)\b",
            text_lower
        ))
        is_weekend_deadline = bool(re.search(
            r"\b(this\s*weekend|within\s*(?:24|48|72)\s*hours|1-3\s*days|flexible\s*delivery|flexible\s*timeline|deliver\s*by\s*monday)\b",
            text_lower
        ))

        # Check recurring weekly commitments (e.g. 20h/week ongoing is PART_TIME, not WEEKEND)
        is_recurring_weekly = bool(re.search(r"\b(\d+\s*h(?:ours?)?/(?:week|wk)|per\s*week|weekly\s*hours|hourly\s*rate)\b", text_lower))
        is_bounded_deliverable = bool(re.search(
            r"\b(mvp|prototype|feature|fixed[-\s]scope|milestone|small\s*project|integration|build\s+an?\s+(?:app|site|bot|dashboard|mvp))\b",
            text_lower
        ))

        # -------------------------------------------------------------
        # 1. WEEKEND_NOW: Finishable this weekend
        # - Fixed scope deliverable
        # - No ongoing employment/retainer
        # - Work estimated <= 16 hours
        # - Deadline <= 7 days OR explicitly flexible
        # - Budget <= $750 OR clearly capped scope
        # - Core/adjacent stack
        # - No mandatory weekday availability
        # -------------------------------------------------------------
        if (
            delivery_fit in ["CAN_DELIVER", "CAN_DELIVER_WITH_ADJACENT_LEARNING"]
            and not has_weekday_constraint
            and not is_recurring_weekly
            and (opp_type == "SMALL_GIG" or is_small_task_kw or (max_budget is not None and max_budget <= 750 and is_weekend_deadline))
        ):
            return "WEEKEND_NOW"

        # -------------------------------------------------------------
        # 2. WEEKEND_POSSIBLE: 2–3 weekends / evenings
        # User constraint: NOT automatically classify merely because of numbers.
        # Must have an explicit bounded deliverable/scope:
        # - Fixed scope deliverable (MVP, feature, integration, milestone)
        # - 16–30 hours estimated OR ($500-$1,500 with bounded deliverable) OR (deadline 7-14 days)
        # - NOT recurring weekly
        # -------------------------------------------------------------
        if (
            delivery_fit in ["CAN_DELIVER", "CAN_DELIVER_WITH_ADJACENT_LEARNING"]
            and not has_weekday_constraint
            and not is_recurring_weekly
            and opp_type == "FIXED_SCOPE_FREELANCE"
            and is_bounded_deliverable
            and ((max_budget is not None and 500 <= max_budget <= 1500) or re.search(r"\b(1[6-9]|2[0-9]|30)\s*hours?\b", text_lower) or re.search(r"\b(1-2\s*weeks?|7-14\s*days?|within\s*two\s*weeks)\b", text_lower))
        ):
            return "WEEKEND_POSSIBLE"

        # -------------------------------------------------------------
        # 3. REVIEW: Potentially relevant fixed-scope freelance project,
        # but commitment/deadline needs human inspection before outreach
        # -------------------------------------------------------------
        if (
            delivery_fit in ["CAN_DELIVER", "CAN_DELIVER_WITH_ADJACENT_LEARNING"]
            and not has_weekday_constraint
            and opp_type in ["FIXED_SCOPE_FREELANCE", "SMALL_GIG"]
        ):
            return "REVIEW"

        # -------------------------------------------------------------
        # 4. PART_TIME: Ongoing / recurring but manageable part-time
        # - 4–20 hrs/week
        # - Part-time contract / hourly
        # -------------------------------------------------------------
        is_part_time = bool(re.search(r"\b(part[-\s]time|10-15\s*hours|10-20\s*hours|4\s*hours/day)\b", text_lower))
        if is_part_time or opp_type == "CONTRACT" or is_recurring_weekly:
            return "PART_TIME"

        return "UNKNOWN"

    def _extract_verification_and_risks(
        self,
        post: Dict[str, Any],
        full_text: str,
        budget_matches: List[str]
    ) -> Tuple[str, List[str], List[str]]:
        text_lower = full_text.lower()
        author = post.get("author", "").strip()
        body = post.get("body", "").strip()

        verification_signals: List[str] = []
        risk_flags: List[str] = []

        # Risk Flags
        if re.search(r"\b(pay an upfront|registration fee|training fee|security deposit|pay us to apply|send money to receive)\b", text_lower):
            risk_flags.append("upfront_payment_requested")
        if re.search(r"\b(cheque for equipment|send you a check|purchase equipment from our vendor|home office equipment check)\b", text_lower):
            risk_flags.append("equipment_purchase_scam")
        if re.search(r"\b(crypto only|telegram bot to receive payment|pay via usdt|wire money before)\b", text_lower):
            risk_flags.append("crypto_payment_required")
        if re.search(r"\b(equity only|unpaid until funding|sweat equity|100% equity|no salary|unpaid co-founder)\b", text_lower):
            risk_flags.append("equity_only")
            verification_signals.append("equity_only")
        if body in ["[removed]", "[deleted]"] or not body:
            risk_flags.append("removed_post_body")
            verification_signals.append("removed_body")

        # Unrealistic scope for tiny budget (e.g. "build Uber clone for $100")
        is_tiny_budget = False
        for b in budget_matches:
            digits = re.findall(r"\d+", b.replace(",", ""))
            if digits and int(digits[0]) <= 200:
                is_tiny_budget = True
                break
        if is_tiny_budget and re.search(r"\b(uber clone|airbnb clone|facebook clone|tinder clone|complete social network|amazon clone|full mobile and web app)\b", text_lower):
            risk_flags.append("unrealistic_scope_for_budget")
            verification_signals.append("unrealistic_scope")

        # Verification Signals
        if budget_matches and "equity_only" not in risk_flags:
            verification_signals.append("explicit_budget")

        if author and author != "[deleted]" and body not in ["[removed]", "[deleted]"]:
            verification_signals.append("active_post")

        if author and author != "[deleted]":
            if not re.search(r"(throwaway|temp|burner|test)", author.lower()):
                verification_signals.append("established_account")
                verification_signals.append("identifiable_client")
            else:
                verification_signals.append("burner_account_indicator")

        if re.search(r"\b(our company|our startup|we are a|founded in|at [A-Z][a-z0-9]+|we are [A-Z][a-z0-9]+)\b", full_text):
            verification_signals.append("identifiable_company")

        if re.search(r"https?://|www\.[a-z0-9-]+\.(com|io|ai|co|org|app|dev)", full_text, re.I):
            verification_signals.append("company_website")

        if re.search(r"(github\.com|linkedin\.com|calendly\.com|notion\.so)", full_text, re.I):
            verification_signals.append("professional_identity")

        if (("- " in body or "* " in body or "1. " in body) and len(body.split()) >= 40) or len(body.split()) >= 80:
            verification_signals.append("detailed_scope")

        if re.search(r"\b(milestones?|escrow|stripe|invoice|deposit|net-30|bi-weekly|upfront)\b", text_lower):
            verification_signals.append("payment_terms")

        # Status Assignment
        critical_scam_flags = [
            "upfront_payment_requested", "equipment_purchase_scam",
            "crypto_payment_required", "unrealistic_scope_for_budget"
        ]
        if any(f in risk_flags for f in critical_scam_flags):
            status = "SUSPICIOUS"
        elif "removed_post_body" in risk_flags and not ("explicit_budget" in verification_signals and "identifiable_company" in verification_signals):
            status = "SUSPICIOUS"
        elif "explicit_budget" in verification_signals and (
            "identifiable_company" in verification_signals or
            "company_website" in verification_signals or
            "payment_terms" in verification_signals or
            ("detailed_scope" in verification_signals and "identifiable_client" in verification_signals)
        ):
            status = "VERIFIED"
        elif "explicit_budget" in verification_signals or "detailed_scope" in verification_signals or "identifiable_company" in verification_signals:
            status = "PARTIALLY_VERIFIED"
        else:
            status = "UNKNOWN"

        return status, verification_signals, risk_flags

    def _extract_competition(
        self,
        post: Dict[str, Any],
        full_text: str,
        opp_type: str,
        weekend_fit: str,
        budget_matches: List[str],
        reference_timestamp: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Competition Intelligence v2.
        Separates APPLICANT_SIGNAL, COMPETITION_SIGNAL, and ENGAGEMENT_SIGNAL.
        """
        text_lower = full_text.lower()
        sub = post.get("subreddit", "").lower()
        evidence: List[str] = []

        if opp_type in ["CAREER_INTELLIGENCE", "DISCUSSION", "IGNORE", "CLIENT_PAIN"]:
            return {
                "competition_level": "UNKNOWN",
                "competition_confidence": "LOW",
                "applicant_count": None,
                "engagement_velocity": 0.0,
                "competition_evidence": ["Non-hiring discussion or career post"],
                "is_stale": False
            }

        # ---------------------------------------------------------------------
        # 1. ENGAGEMENT_SIGNAL (Snapshot-Relative Post Age & Velocity)
        # ---------------------------------------------------------------------
        created_utc = int(post.get("created_utc", 0) or 0)
        snapshot_ts = None
        raw_snapshot = post.get("last_seen_at") or post.get("ingested_at")
        if isinstance(raw_snapshot, (int, float)):
            snapshot_ts = int(raw_snapshot)
        elif isinstance(raw_snapshot, str):
            try:
                if "T" in raw_snapshot:
                    dt = datetime.fromisoformat(raw_snapshot.replace("Z", "+00:00"))
                else:
                    dt = datetime.strptime(raw_snapshot, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                snapshot_ts = int(dt.timestamp())
            except Exception:
                snapshot_ts = None

        if reference_timestamp:
            snapshot_ts = reference_timestamp
        elif not snapshot_ts or snapshot_ts < created_utc:
            snapshot_ts = int(datetime.now(timezone.utc).timestamp())

        # Age in hours (minimum 0.1 to avoid division by zero)
        post_age_hours = max(0.1, (snapshot_ts - created_utc) / 3600.0)
        num_comments = int(post.get("num_comments", 0) or 0)
        engagement_velocity = round(num_comments / post_age_hours, 2)
        evidence.append(f"{num_comments} comments in {post_age_hours:.1f}h (velocity: {engagement_velocity:.1f}/hr)")

        # ---------------------------------------------------------------------
        # 2. APPLICANT_SIGNAL (Explicit applicant count in text - never fabricated)
        # ---------------------------------------------------------------------
        applicant_count: Optional[int] = None
        applicant_patterns = [
            r"\b(\d+)\s*\+?\s*(?:applicants?|applications?|candidates?|submissions?)\b",
            r"\b(?:interviewed|screening)\s*(\d+)\s*(?:people|candidates)\b",
            r"\b(?:received|got)\s*(\d+)\s*(?:dms|applications|applicants|resumes|proposals)\b"
        ]
        for pat in applicant_patterns:
            m = re.search(pat, text_lower)
            if m:
                try:
                    applicant_count = int(m.group(1))
                    evidence.append(f"Explicit applicant/candidate count stated: {applicant_count}")
                    break
                except ValueError:
                    pass

        if applicant_count is None:
            evidence.append("Reddit does not expose private DM count; based on public comments and velocity")

        # ---------------------------------------------------------------------
        # 3. COMPETITION_SIGNAL (Phrases & Author statements)
        # ---------------------------------------------------------------------
        has_high_comp_phrases = bool(re.search(
            r"\b(tons of dms?|flooded with (messages|dms)|too many (applicants|messages|dms)|hundreds of (dms|replies)|overwhelmed with (dms|applications|messages))\b",
            text_lower
        ))
        if has_high_comp_phrases:
            evidence.append("Author stated thread is flooded / received tons of DMs")

        has_open_phrases = bool(re.search(
            r"\b(still looking|haven't found|re-posting|reposting|still open|first qualified person|only\s+\d+\s+people applied)\b",
            text_lower
        ))
        if has_open_phrases:
            evidence.append("Author stated position is still looking / open")

        has_closed_phrases = bool(re.search(
            r"\b(position filled|closed|found someone|no longer taking (applications|dms)|hired someone|job is filled)\b",
            text_lower
        ))
        if has_closed_phrases:
            evidence.append("Author/post marked as position filled / closed")

        is_stale = has_closed_phrases

        # ---------------------------------------------------------------------
        # 4. SOURCE CALIBRATION & SYNTHESIS
        # ---------------------------------------------------------------------
        is_niche_sub = sub in ["developers_hire", "hiredev", "fullstackdevelopers", "hireaideveloper", "n8n", "zapier"]
        is_specific_tech_task = bool(re.search(
            r"\b(concurrency|rate[-\s]limit|memory leak|deadlock|sequelize query|stripe webhook|oauth callback|jwt refresh|cron worker|api integration|ocr|document ai|rag)\b",
            text_lower
        ))

        # Check for high compensation attracting broad crowds
        is_high_comp = False
        for b in budget_matches:
            digits = re.findall(r"\d+", b.replace(",", ""))
            if digits:
                val = int(digits[0])
                if val >= 5000 or ("k" in b.lower() and val >= 100):
                    is_high_comp = True

        if is_stale:
            competition_level = "HIGH_APPARENT"
            competition_confidence = "HIGH"
        elif (applicant_count is not None and applicant_count >= 30) or has_high_comp_phrases:
            competition_level = "HIGH_APPARENT"
            competition_confidence = "HIGH"
        elif sub == "forhire":
            evidence.append("Channel baseline: r/forhire high volume board")
            if num_comments >= 15 or engagement_velocity >= 2.0 or is_high_comp:
                competition_level = "HIGH_APPARENT"
                competition_confidence = "MEDIUM"
            elif num_comments <= 3 and post_age_hours >= 1.0 and not is_high_comp:
                competition_level = "MEDIUM_APPARENT"
                competition_confidence = "LOW"
            else:
                competition_level = "MEDIUM_APPARENT"
                competition_confidence = "MEDIUM"
        elif is_niche_sub:
            evidence.append(f"Channel baseline: niche technical board (r/{sub})")
            if num_comments >= 20 or engagement_velocity >= 3.0:
                competition_level = "HIGH_APPARENT"
                competition_confidence = "MEDIUM"
            elif num_comments <= 5 and post_age_hours >= 2.0:
                competition_level = "LOW_APPARENT"
                competition_confidence = "HIGH" if (has_open_phrases or (applicant_count is not None and applicant_count <= 5)) else "MEDIUM"
            elif is_specific_tech_task and num_comments <= 8:
                competition_level = "LOW_APPARENT"
                competition_confidence = "MEDIUM"
            else:
                competition_level = "LOW_APPARENT" if num_comments <= 6 else "MEDIUM_APPARENT"
                competition_confidence = "LOW"
        else:
            # Generic / Other subreddits
            if num_comments >= 25 or engagement_velocity >= 3.0:
                competition_level = "HIGH_APPARENT"
                competition_confidence = "MEDIUM"
            elif num_comments == 0 and post_age_hours < 1.0:
                competition_level = "UNKNOWN"
                competition_confidence = "LOW"
            elif num_comments <= 5 and post_age_hours >= 2.0:
                competition_level = "LOW_APPARENT"
                competition_confidence = "LOW"
            else:
                competition_level = "MEDIUM_APPARENT"
                competition_confidence = "LOW"

        return {
            "competition_level": competition_level,
            "competition_confidence": competition_confidence,
            "applicant_count": applicant_count,
            "engagement_velocity": engagement_velocity,
            "competition_evidence": evidence,
            "is_stale": is_stale
        }

    def _detect_differentiation(self, full_text: str, matched_primary: List[str]) -> Optional[str]:
        """Identifies specific architectural/technical depth matching the CV stack."""
        text_lower = full_text.lower()
        diff_patterns = [
            (r"\b(concurrency|rate[-\s]limit|deadlock|race condition|worker pool)\b", "Backend concurrency & rate-limit handling"),
            (r"\b(stripe\s+(webhook|checkout|billing|subscription|payment|idempotency))\b", "Stripe payment & webhook architecture"),
            (r"\b(ocr|document understanding|document ai|invoice extraction|khatabook)\b", "Document AI / OCR data pipeline"),
            (r"\b(sql index|query optimization|query tuning|slow query|database performance|schema design)\b", "SQL query optimization & database indexing"),
            (r"\b(redis|caching layer|message queue|rabbitmq|bullmq|celery)\b", "Redis queue & caching architecture"),
            (r"\b(rag|llm api|ai agent|vector store|langchain|llamaindex|ai-native)\b", "LLM API integration & AI workflows"),
            (r"\b(oauth|jwt refresh|authentication flow|auth0|supabase auth|session management)\b", "Custom auth flow & session management"),
            (r"\b(webhook|third[- ]party api|api integration|rest api wrapper)\b", "API integration & webhook handling")
        ]
        for pat, desc in diff_patterns:
            if re.search(pat, text_lower):
                return desc
        return None

    def _assign_priority_tier(
        self,
        cv_match: str,
        delivery_fit: str,
        competition_level: str,
        is_stale: bool,
        differentiation_angle: Optional[str],
        intent: Optional[str] = None
    ) -> str:
        """
        Calculates P1 through P4 priority tier.
        Only hiring/procurement posts (intent IN ('A', 'B')) can be P1, P2, or P3.
        Discussions ('D'), pain points ('C'), or unclassified posts ('E') are strictly P4.
        P1: Strong fit + Low apparent competition (Attack Now)
        P2: Strong fit + Unknown/fresh competition (Attack Quickly)
        P3: Strong fit + High competition with clear differentiation angle (Selective Attack)
        P4: Deprioritized (Discussions, weak fit, high competition without differentiation, or stale)
        """
        # Strict gate: Discussions, career posts, pain point threads, or unclassified posts cannot be hiring priorities
        if intent not in ("A", "B"):
            return "P4"

        if is_stale:
            return "P4"

        if cv_match == "CV_MATCH_STRONG" and delivery_fit in ["CAN_DELIVER", "CAN_DELIVER_WITH_ADJACENT_LEARNING"]:
            if competition_level == "LOW_APPARENT":
                return "P1"
            elif competition_level == "UNKNOWN":
                return "P2"
            elif competition_level == "HIGH_APPARENT":
                return "P3" if differentiation_angle else "P4"
            else:  # MEDIUM_APPARENT
                return "P2" if differentiation_angle else "P3"
        elif cv_match == "CV_MATCH_PARTIAL" and delivery_fit in ["CAN_DELIVER", "CAN_DELIVER_WITH_ADJACENT_LEARNING"]:
            if competition_level == "LOW_APPARENT" and differentiation_angle:
                return "P2"
            elif differentiation_angle and competition_level != "HIGH_APPARENT":
                return "P3"
            else:
                return "P4"
        else:
            return "P4"

    def _build_why_matched(
        self,
        title: str,
        opp_type: str,
        cv_match: str,
        delivery_fit: str,
        weekend_fit: str,
        matched_primary: List[str],
        matched_adjacent: List[str],
        budget_matches: List[str]
    ) -> str:
        tech_str = ", ".join(matched_primary[:3]) if matched_primary else (", ".join(matched_adjacent[:2]) if matched_adjacent else "backend technologies")
        if opp_type == "SMALL_GIG" and weekend_fit == "HIGH":
            return f"Direct {tech_str} task matches core backend CV experience and appears fixed-scope for weekend delivery."
        elif opp_type == "FIXED_SCOPE_FREELANCE":
            return f"Fixed-scope freelance project requiring {tech_str} with clear deliverable."
        elif opp_type == "CONTRACT":
            return f"Contract opportunity matching {tech_str} for scalable remote engineering."
        elif opp_type == "CAREER_INTELLIGENCE":
            return f"Career intelligence discussion regarding market compensation and tech processes."
        elif opp_type == "CLIENT_PAIN":
            return f"Latent business operational pain suitable for custom {tech_str} automation."
        else:
            return f"Matches technical capabilities in {tech_str}."

    def _build_opportunity(
        self,
        post: Dict[str, Any],
        intent: str,
        intent_conf: float,
        tech_fit: str,
        tech_conf: float,
        comm_signal: str,
        comm_conf: float,
        action: str,
        cv_match: str,
        category_bucket: str,
        overall_conf: float,
        problem_summary: str,
        buyer_ev: str,
        tech_match: str,
        comm_ev: str,
        observed: List[str],
        inferences: List[str],
        next_step: str,
        currentness: str = "C1",
        weekend_fit: str = "UNKNOWN",
        verification_status: str = "UNKNOWN",
        verification_signals: Optional[List[str]] = None,
        competition_signal: str = "UNKNOWN",
        competition_reasons: Optional[List[str]] = None,
        competition_level: str = "UNKNOWN",
        competition_confidence: str = "LOW",
        applicant_count: Optional[int] = None,
        engagement_velocity: float = 0.0,
        competition_evidence: Optional[List[str]] = None,
        priority_tier: str = "P4",
        differentiation_angle: Optional[str] = None,
        delivery_fit: str = "OUTSIDE_SCOPE",
        opportunity_type: str = "IGNORE",
        risk_flags: Optional[List[str]] = None,
        why_matched: str = "",
        budget_tier: str = "TIER_UNKNOWN"
    ) -> Dict[str, Any]:
        return {
            "id": f"opp_{post.get('reddit_post_id')}",
            "canonical_post_id": post.get("reddit_post_id"),
            "intent": intent,
            "intent_confidence": intent_conf,
            "technical_fit": tech_fit,
            "technical_confidence": tech_conf,
            "commercial_signal": comm_signal,
            "commercial_confidence": comm_conf,
            "budget_tier": budget_tier,
            "currentness": currentness,
            "action": action,
            "cv_match": cv_match,
            "category_bucket": category_bucket,
            "overall_confidence": overall_conf,
            "problem_summary": problem_summary,
            "buyer_evidence": buyer_ev,
            "technical_match": tech_match,
            "commercial_evidence": comm_ev,
            "observed_facts": observed,
            "inferences": inferences,
            "recommended_next_step": next_step,
            "weekend_fit": weekend_fit,
            "verification_status": verification_status,
            "verification_signals": verification_signals or [],
            "competition_signal": competition_signal,
            "competition_reasons": competition_reasons or [],
            "competition_level": competition_level,
            "competition_confidence": competition_confidence,
            "applicant_count": applicant_count,
            "engagement_velocity": engagement_velocity,
            "competition_evidence": competition_evidence or [],
            "priority_tier": priority_tier,
            "differentiation_angle": differentiation_angle,
            "delivery_fit": delivery_fit,
            "opportunity_type": opportunity_type,
            "risk_flags": risk_flags or [],
            "why_matched": why_matched
        }
