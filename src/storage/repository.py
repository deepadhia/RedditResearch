"""Data Access Object repository for SQLite storage."""
import re
import time
import json
import sqlite3
from typing import List, Dict, Any, Optional
from src.storage.db import get_db_connection

class Repository:
    """Type-safe repository for Reddit Intel data."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path

    def _conn(self) -> sqlite3.Connection:
        return get_db_connection(self.db_path)

    # =========================================================================
    # INGESTION RUNS & RAW POSTS
    # =========================================================================

    def create_ingestion_run(self, subreddit: str, window_days: int) -> int:
        with self._conn() as conn:
            cursor = conn.execute(
                """
                INSERT INTO ingestion_runs (subreddit, window_days, status)
                VALUES (?, ?, 'RUNNING')
                """,
                (subreddit, window_days)
            )
            return cursor.lastrowid

    def update_ingestion_run(
        self,
        run_id: int,
        status: str,
        posts_fetched: int,
        posts_new: int,
        oldest_ts: Optional[int] = None,
        newest_ts: Optional[int] = None,
        error_message: Optional[str] = None
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE ingestion_runs
                SET status = ?,
                    posts_fetched = ?,
                    posts_new = ?,
                    oldest_post_timestamp = ?,
                    newest_post_timestamp = ?,
                    error_message = ?,
                    completed_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (status, posts_fetched, posts_new, oldest_ts, newest_ts, error_message, run_id)
            )

    def insert_raw_posts_batch(self, posts: List[Dict[str, Any]]) -> int:
        """Batch inserts raw posts, updating last_seen_at on collision. Returns count of new posts."""
        if not posts:
            return 0
        new_count = 0
        with self._conn() as conn:
            for p in posts:
                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO raw_posts (
                        reddit_post_id, subreddit, author, title, body,
                        created_utc, permalink, score, num_comments,
                        link_flair_text, crosspost_parent_id, source
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        p["reddit_post_id"], p["subreddit"], p["author"], p["title"],
                        p.get("body", ""), p["created_utc"], p["permalink"],
                        p.get("score", 0), p.get("num_comments", 0),
                        p.get("link_flair_text", ""), p.get("crosspost_parent_id"),
                        p.get("source", "arctic_shift")
                    )
                )
                if cursor.rowcount == 1:
                    new_count += 1
                else:
                    conn.execute(
                        """
                        UPDATE raw_posts
                        SET last_seen_at = CURRENT_TIMESTAMP,
                            score = ?,
                            num_comments = ?
                        WHERE reddit_post_id = ?
                        """,
                        (p.get("score", 0), p.get("num_comments", 0), p["reddit_post_id"])
                    )
        return new_count

    def insert_raw_comments_batch(self, comments: List[Dict[str, Any]]) -> int:
        """Batch inserts raw comments into raw_comments. Returns count of new comments."""
        if not comments:
            return 0
        new_count = 0
        with self._conn() as conn:
            for c in comments:
                try:
                    cursor = conn.execute(
                        """
                        INSERT OR IGNORE INTO raw_comments (
                            reddit_comment_id, reddit_post_id, parent_id,
                            author, body, created_utc, score
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            c["reddit_comment_id"], c["reddit_post_id"], c.get("parent_id"),
                            c["author"], c["body"], c["created_utc"], c.get("score", 0)
                        )
                    )
                    if cursor.rowcount == 1:
                        new_count += 1
                    else:
                        conn.execute(
                            """
                            UPDATE raw_comments
                            SET score = ?
                            WHERE reddit_comment_id = ?
                            """,
                            (c.get("score", 0), c["reddit_comment_id"])
                        )
                except sqlite3.IntegrityError:
                    # Parent post not in raw_posts (e.g. comment belongs to a post outside the ingested window)
                    continue
        return new_count

    def get_raw_comments_for_post(self, post_id: str) -> List[Dict[str, Any]]:
        """Fetch all comments for a given post ordered by upvote score."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM raw_comments WHERE reddit_post_id = ? ORDER BY score DESC, created_utc ASC",
                (post_id,)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_raw_comments_for_subreddit(self, subreddit: str, limit: int = 10000) -> List[Dict[str, Any]]:
        """Fetch all comments for a given subreddit joined with post title (case-insensitive)."""
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT c.*, p.title as post_title, p.subreddit
                FROM raw_comments c
                JOIN raw_posts p ON c.reddit_post_id = p.reddit_post_id
                WHERE p.subreddit = ? COLLATE NOCASE
                ORDER BY c.score DESC, c.created_utc DESC
                LIMIT ?
                """,
                (subreddit, limit)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_latest_post_timestamp(self, subreddit: str) -> Optional[int]:
        with self._conn() as conn:
            cursor = conn.execute(
                "SELECT MAX(created_utc) as max_ts FROM raw_posts WHERE subreddit = ? COLLATE NOCASE",
                (subreddit,)
            )
            row = cursor.fetchone()
            return row["max_ts"] if row and row["max_ts"] else None

    def get_raw_posts_for_subreddits(
        self,
        subreddits: Optional[List[str]] = None,
        after_ts: Optional[int] = None,
        exclude_ghosts: bool = True,
        min_body_length: int = 40,
        limit: int = 10000
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM raw_posts WHERE 1=1"
        params: List[Any] = []
        if exclude_ghosts:
            query += " AND is_ghost = 0 AND author NOT IN ('[deleted]', 'AutoModerator', 'reddit') AND body NOT IN ('[removed]', '[deleted]')"
            if min_body_length > 0:
                query += f" AND length(trim(body)) >= {min_body_length}"
        if subreddits:
            placeholders = ",".join("?" for _ in subreddits)
            query += f" AND subreddit COLLATE NOCASE IN ({placeholders})"
            params.extend(subreddits)
        if after_ts:
            query += " AND created_utc >= ?"
            params.append(after_ts)
        query += " ORDER BY created_utc DESC LIMIT ?"
        params.append(limit)

        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    # =========================================================================
    # OPPORTUNITIES & SOURCES
    # =========================================================================

    def save_opportunity(self, opp: Dict[str, Any]) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO opportunities (
                    id, canonical_post_id, intent, intent_confidence,
                    technical_fit, technical_confidence, commercial_signal,
                    commercial_confidence, currentness, action, cv_match, category_bucket,
                    overall_confidence, problem_summary, buyer_evidence, technical_match,
                    commercial_evidence, observed_facts, inferences,
                    recommended_next_step, weekend_fit, verification_status,
                    verification_signals, competition_signal, competition_reasons,
                    competition_level, competition_confidence, applicant_count,
                    engagement_velocity, competition_evidence, priority_tier,
                    differentiation_angle,
                    delivery_fit, opportunity_type, risk_flags, why_matched,
                    budget_tier
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    intent = excluded.intent,
                    intent_confidence = excluded.intent_confidence,
                    technical_fit = excluded.technical_fit,
                    technical_confidence = excluded.technical_confidence,
                    commercial_signal = excluded.commercial_signal,
                    commercial_confidence = excluded.commercial_confidence,
                    currentness = excluded.currentness,
                    action = excluded.action,
                    cv_match = excluded.cv_match,
                    category_bucket = excluded.category_bucket,
                    overall_confidence = excluded.overall_confidence,
                    problem_summary = excluded.problem_summary,
                    buyer_evidence = excluded.buyer_evidence,
                    technical_match = excluded.technical_match,
                    commercial_evidence = excluded.commercial_evidence,
                    observed_facts = excluded.observed_facts,
                    inferences = excluded.inferences,
                    recommended_next_step = excluded.recommended_next_step,
                    weekend_fit = excluded.weekend_fit,
                    verification_status = excluded.verification_status,
                    verification_signals = excluded.verification_signals,
                    competition_signal = excluded.competition_signal,
                    competition_reasons = excluded.competition_reasons,
                    competition_level = excluded.competition_level,
                    competition_confidence = excluded.competition_confidence,
                    applicant_count = excluded.applicant_count,
                    engagement_velocity = excluded.engagement_velocity,
                    competition_evidence = excluded.competition_evidence,
                    priority_tier = excluded.priority_tier,
                    differentiation_angle = excluded.differentiation_angle,
                    delivery_fit = excluded.delivery_fit,
                    opportunity_type = excluded.opportunity_type,
                    risk_flags = excluded.risk_flags,
                    why_matched = excluded.why_matched,
                    budget_tier = excluded.budget_tier,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    opp["id"], opp["canonical_post_id"], opp["intent"],
                    opp["intent_confidence"], opp["technical_fit"],
                    opp["technical_confidence"], opp["commercial_signal"],
                    opp["commercial_confidence"], opp["currentness"],
                    opp["action"], opp.get("cv_match", "CV_MATCH_OUTSIDE"),
                    opp.get("category_bucket", "NOISE"), opp["overall_confidence"],
                    opp["problem_summary"], opp.get("buyer_evidence", ""),
                    opp.get("technical_match", ""), opp.get("commercial_evidence", ""),
                    json.dumps(opp.get("observed_facts", [])),
                    json.dumps(opp.get("inferences", [])),
                    opp["recommended_next_step"],
                    opp.get("weekend_fit", "UNKNOWN"),
                    opp.get("verification_status", "UNKNOWN"),
                    json.dumps(opp.get("verification_signals", [])),
                    opp.get("competition_signal", opp.get("competition_level", "UNKNOWN")),
                    json.dumps(opp.get("competition_reasons", opp.get("competition_evidence", []))),
                    opp.get("competition_level", opp.get("competition_signal", "UNKNOWN")),
                    opp.get("competition_confidence", "LOW"),
                    opp.get("applicant_count"),
                    float(opp.get("engagement_velocity", 0.0) or 0.0),
                    json.dumps(opp.get("competition_evidence", opp.get("competition_reasons", []))),
                    opp.get("priority_tier", "P4"),
                    opp.get("differentiation_angle"),
                    opp.get("delivery_fit", "OUTSIDE_SCOPE"),
                    opp.get("opportunity_type", "IGNORE"),
                    json.dumps(opp.get("risk_flags", [])),
                    opp.get("why_matched", ""),
                    opp.get("budget_tier", "TIER_UNKNOWN")
                )
            )

    def save_opportunity_source(self, opp_id: str, reddit_post_id: str, subreddit: str, score: float = 1.0) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO opportunity_sources (opportunity_id, reddit_post_id, subreddit, similarity_score)
                VALUES (?, ?, ?, ?)
                """,
                (opp_id, reddit_post_id, subreddit, score)
            )

    def get_opportunities(
        self,
        intents: Optional[List[str]] = None,
        technical_fits: Optional[List[str]] = None,
        commercial_signals: Optional[List[str]] = None,
        actions: Optional[List[str]] = None,
        currentness_levels: Optional[List[str]] = None,
        cv_matches: Optional[List[str]] = None,
        category_buckets: Optional[List[str]] = None,
        weekend_fits: Optional[List[str]] = None,
        verification_statuses: Optional[List[str]] = None,
        delivery_fits: Optional[List[str]] = None,
        opportunity_types: Optional[List[str]] = None,
        budget_tiers: Optional[List[str]] = None,
        min_confidence: float = 0.0,
        exclude_ghosts: bool = True,
        exclude_ignore_types: bool = False,
        max_age_days: Optional[int] = None,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        query = """
            SELECT o.*, p.title, p.subreddit, p.author, p.permalink, p.created_utc
            FROM opportunities o
            JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
            WHERE o.overall_confidence >= ?
        """
        params: List[Any] = [min_confidence]

        if exclude_ghosts:
            query += """
                AND o.opportunity_type != 'GHOST_POST'
                AND p.is_ghost = 0
                AND p.author NOT IN ('[deleted]', 'AutoModerator', 'reddit')
                AND p.body NOT IN ('[removed]', '[deleted]', '')
                AND length(trim(p.body)) >= 40
            """
        if exclude_ignore_types:
            query += " AND o.opportunity_type != 'IGNORE'"
        if max_age_days and max_age_days > 0:
            cutoff_ts = int(time.time()) - (max_age_days * 86400)
            query += " AND p.created_utc >= ?"
            params.append(cutoff_ts)

        if intents:
            placeholders = ",".join("?" for _ in intents)
            query += f" AND o.intent IN ({placeholders})"
            params.extend(intents)
        if technical_fits:
            placeholders = ",".join("?" for _ in technical_fits)
            query += f" AND o.technical_fit IN ({placeholders})"
            params.extend(technical_fits)
        if commercial_signals:
            placeholders = ",".join("?" for _ in commercial_signals)
            query += f" AND o.commercial_signal IN ({placeholders})"
            params.extend(commercial_signals)
        if actions:
            placeholders = ",".join("?" for _ in actions)
            query += f" AND o.action IN ({placeholders})"
            params.extend(actions)
        if currentness_levels:
            placeholders = ",".join("?" for _ in currentness_levels)
            query += f" AND o.currentness IN ({placeholders})"
            params.extend(currentness_levels)
        if cv_matches:
            placeholders = ",".join("?" for _ in cv_matches)
            query += f" AND o.cv_match IN ({placeholders})"
            params.extend(cv_matches)
        if category_buckets:
            placeholders = ",".join("?" for _ in category_buckets)
            query += f" AND o.category_bucket IN ({placeholders})"
            params.extend(category_buckets)
        if weekend_fits:
            placeholders = ",".join("?" for _ in weekend_fits)
            query += f" AND o.weekend_fit IN ({placeholders})"
            params.extend(weekend_fits)
        if verification_statuses:
            placeholders = ",".join("?" for _ in verification_statuses)
            query += f" AND o.verification_status IN ({placeholders})"
            params.extend(verification_statuses)
        if delivery_fits:
            placeholders = ",".join("?" for _ in delivery_fits)
            query += f" AND o.delivery_fit IN ({placeholders})"
            params.extend(delivery_fits)
        if opportunity_types:
            placeholders = ",".join("?" for _ in opportunity_types)
            query += f" AND o.opportunity_type IN ({placeholders})"
            params.extend(opportunity_types)
        if budget_tiers:
            placeholders = ",".join("?" for _ in budget_tiers)
            query += f" AND o.budget_tier IN ({placeholders})"
            params.extend(budget_tiers)

        query += " ORDER BY o.overall_confidence DESC, p.created_utc DESC LIMIT ?"
        params.append(limit)

        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
            results = []
            for r in rows:
                item = dict(r)
                item["observed_facts"] = json.loads(item["observed_facts"]) if item.get("observed_facts") else []
                item["inferences"] = json.loads(item["inferences"]) if item.get("inferences") else []
                item["verification_signals"] = json.loads(item["verification_signals"]) if item.get("verification_signals") else []
                item["competition_reasons"] = json.loads(item["competition_reasons"]) if item.get("competition_reasons") else []
                item["competition_evidence"] = json.loads(item["competition_evidence"]) if item.get("competition_evidence") else []
                item["risk_flags"] = json.loads(item["risk_flags"]) if item.get("risk_flags") else []
                # Fetch sources/cross-posts
                sources_rows = conn.execute(
                    "SELECT subreddit, reddit_post_id FROM opportunity_sources WHERE opportunity_id = ?",
                    (item["id"],)
                ).fetchall()
                item["source_subreddits"] = list(set([s["subreddit"] for s in sources_rows]))
                results.append(item)
            return results

    def get_weekend_opportunities(self, limit: int = 15, max_age_days: Optional[int] = 21) -> List[Dict[str, Any]]:
        """Returns top fresh weekend-feasible freelance gigs matching user capabilities."""
        opps = self.get_opportunities(
            weekend_fits=["WEEKEND_NOW", "WEEKEND_POSSIBLE", "REVIEW", "PART_TIME", "HIGH", "MEDIUM"],
            opportunity_types=["SMALL_GIG", "FIXED_SCOPE_FREELANCE", "CONTRACT"],
            actions=["DM_NOW", "RESEARCH_FIRST"],
            exclude_ignore_types=True,
            max_age_days=max_age_days,
            limit=250
        )
        # Exclude suspicious, out-of-scope, or long-term opportunities
        filtered = [
            o for o in opps
            if o.get("verification_status") != "SUSPICIOUS"
            and o.get("delivery_fit") in ["CAN_DELIVER", "CAN_DELIVER_WITH_ADJACENT_LEARNING"]
            and o.get("weekend_fit") not in ["LONG_TERM", "NOT_FEASIBLE", "LOW"]
        ]

        def weekend_score(o):
            p_map = {"P1": 4, "P2": 3, "P3": 2, "P4": 1}
            p_score = p_map.get(o.get("priority_tier"), 0)
            wk_map = {"WEEKEND_NOW": 5, "WEEKEND_POSSIBLE": 4, "REVIEW": 3, "HIGH": 4, "MEDIUM": 3, "PART_TIME": 2}
            wk_score = wk_map.get(o.get("weekend_fit"), 0)
            del_score = 2 if o.get("delivery_fit") == "CAN_DELIVER" else 1
            cv_score = 2 if o.get("cv_match") == "CV_MATCH_STRONG" else 1
            verif_score = 2 if o.get("verification_status") in ["VERIFIED", "PARTIALLY_VERIFIED"] else 1
            comp_score = 3 if o.get("competition_level") == "LOW_APPARENT" else (2 if o.get("competition_level") == "UNKNOWN" else 1)
            ts = o.get("created_utc", 0)
            return (p_score, wk_score, del_score, cv_score, verif_score, comp_score, ts)

        filtered.sort(key=weekend_score, reverse=True)
        return filtered[:limit]

    def get_career_opportunities(
        self,
        skill: Optional[str] = None,
        remote: Optional[bool] = None,
        limit: int = 15
    ) -> List[Dict[str, Any]]:
        """Returns top career/contract opportunities prioritizing verified, high-fit full-stack work."""
        opps = self.get_opportunities(
            opportunity_types=["FULL_TIME", "CONTRACT"],
            actions=["DM_NOW", "RESEARCH_FIRST", "OBSERVE"],
            limit=150
        )
        filtered = [
            o for o in opps
            if o.get("verification_status") != "SUSPICIOUS"
            and o.get("delivery_fit") in ["CAN_DELIVER", "CAN_DELIVER_WITH_ADJACENT_LEARNING"]
        ]
        if skill:
            filtered = [
                o for o in filtered
                if skill.lower() in f"{o.get('title', '')} {o.get('problem_summary', '')} {o.get('technical_match', '')}".lower()
            ]
        if remote:
            filtered = [
                o for o in filtered
                if "remote" in f"{o.get('title', '')} {o.get('problem_summary', '')} {o.get('observed_facts', '')}".lower()
            ]

        def career_score(o):
            cv_score = 2 if o.get("cv_match") == "CV_MATCH_STRONG" else 1
            del_score = 2 if o.get("delivery_fit") == "CAN_DELIVER" else 1
            verif_score = 3 if o.get("verification_status") == "VERIFIED" else (2 if o.get("verification_status") == "PARTIALLY_VERIFIED" else 1)
            comm_score = 2 if o.get("commercial_signal") == "P1" else 1
            ts = o.get("created_utc", 0)
            return (cv_score, del_score, verif_score, comm_score, ts)

        filtered.sort(key=career_score, reverse=True)
        return filtered[:limit]

    def get_career_referrals(
        self,
        company: Optional[str] = None,
        skill: Optional[str] = None,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """Returns referral opportunities where company employees offer internal referrals."""
        opps = self.get_opportunities(
            opportunity_types=["REFERRAL"],
            limit=200
        )
        filtered = []
        for o in opps:
            full_txt = f"{o.get('title', '')} {o.get('problem_summary', '')} {o.get('observed_facts', '')}".lower()
            if company and company.lower() not in full_txt:
                continue
            if skill and skill.lower() not in full_txt:
                continue
            filtered.append(o)
        return filtered[:limit]

    def get_interview_intelligence(
        self,
        company: Optional[str] = None,
        topic: Optional[str] = None,
        round_type: Optional[str] = None,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """Queries structured interview experiences and questions asked."""
        query = "SELECT * FROM interview_intelligence WHERE is_ghost = 0 AND question_or_problem NOT IN ('[removed]', '[deleted]', '') AND length(trim(question_or_problem)) >= 50"
        params: List[Any] = []
        if company:
            query += " AND company_type LIKE ?"
            params.append(f"%{company}%")
        if topic:
            query += " AND (topic LIKE ? OR question_or_problem LIKE ?)"
            params.extend([f"%{topic}%", f"%{topic}%"])
        if round_type:
            query += " AND round_type = ?"
            params.append(round_type)
        query += " ORDER BY source_date DESC LIMIT ?"
        params.append(limit)

        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
            results = []
            for r in rows:
                item = dict(r)
                item["technologies"] = json.loads(item["technologies_json"]) if item.get("technologies_json") else []
                results.append(item)
            return results

    def get_job_learnings(self, skill: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        """Queries job learning, interview patterns, and recurring tech requirements."""
        query = """
            SELECT ii.*, p.title as post_title, p.subreddit, p.permalink
            FROM interview_intelligence ii
            JOIN raw_posts p ON ii.reddit_post_id = p.reddit_post_id
            WHERE 1=1
        """
        params: List[Any] = []
        if skill:
            query += " AND (ii.technologies_json LIKE ? OR ii.topic LIKE ? OR ii.question_or_problem LIKE ?)"
            skill_pat = f"%{skill}%"
            params.extend([skill_pat, skill_pat, skill_pat])
        query += " ORDER BY ii.source_date DESC LIMIT ?"
        params.append(limit)

        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
            results = []
            for r in rows:
                item = dict(r)
                item["technologies"] = json.loads(item["technologies_json"]) if item.get("technologies_json") else []
                results.append(item)
            return results

    def get_market_salary_stats(self, skill: Optional[str] = None, location: Optional[str] = None) -> Dict[str, Any]:
        """Aggregates observed salary and CTC discussions from developersIndia and career posts."""
        with self._conn() as conn:
            query = """
                SELECT p.title, p.body, p.subreddit, p.created_utc
                FROM raw_posts p
                WHERE (p.title LIKE '%lpa%' OR p.body LIKE '%lpa%' OR p.title LIKE '%ctc%' OR p.body LIKE '%ctc%' OR p.title LIKE '%salary%' OR p.body LIKE '%salary%')
            """
            params: List[Any] = []
            if skill:
                query += " AND (p.title LIKE ? OR p.body LIKE ?)"
                params.extend([f"%{skill}%", f"%{skill}%"])
            if location:
                query += " AND (p.title LIKE ? OR p.body LIKE ?)"
                params.extend([f"%{location}%", f"%{location}%"])
            query += " ORDER BY p.created_utc DESC LIMIT 200"

            rows = conn.execute(query, params).fetchall()

            brackets = {"<12 LPA": 0, "12–15 LPA": 0, "15–18 LPA": 0, "18–22 LPA": 0, "22+ LPA": 0}
            sample_discussions = []

            for r in rows:
                text = f"{r['title']} {r['body']}".lower()
                lpa_matches = re.findall(r"(\d+(?:\.\d+)?)\s*(?:lpa|lac|lakh|l\b)", text)
                for val_str in lpa_matches:
                    try:
                        val = float(val_str)
                        if 3.0 <= val <= 80.0:
                            if val < 12:
                                brackets["<12 LPA"] += 1
                            elif 12 <= val < 15:
                                brackets["12–15 LPA"] += 1
                            elif 15 <= val < 18:
                                brackets["15–18 LPA"] += 1
                            elif 18 <= val < 22:
                                brackets["18–22 LPA"] += 1
                            else:
                                brackets["22+ LPA"] += 1
                    except ValueError:
                        pass
                if len(sample_discussions) < 5 and any(term in text for term in ["switch", "yoe", "offer", "package", "hike"]):
                    sample_discussions.append({
                        "title": r["title"][:90],
                        "subreddit": r["subreddit"]
                    })

            return {
                "total_posts_analyzed": len(rows),
                "salary_brackets": brackets,
                "sample_discussions": sample_discussions
            }

    # =========================================================================
    # OUTCOMES (THE ECONOMIC FEEDBACK LOOP)
    # =========================================================================

    def record_outcome(
        self,
        opportunity_id: str,
        status: str,
        notes: Optional[str] = None,
        amount: Optional[float] = None,
        currency: Optional[str] = None
    ) -> None:
        with self._conn() as conn:
            # 1. Fetch current status
            prev_row = conn.execute("SELECT status FROM outcomes WHERE opportunity_id = ?", (opportunity_id,)).fetchone()
            previous_status = prev_row["status"] if prev_row else None

            # 2. Upsert into outcomes
            conn.execute(
                """
                INSERT INTO outcomes (opportunity_id, status, previous_status, notes, amount, currency)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(opportunity_id) DO UPDATE SET
                    previous_status = outcomes.status,
                    status = excluded.status,
                    notes = COALESCE(excluded.notes, outcomes.notes),
                    amount = COALESCE(excluded.amount, outcomes.amount),
                    currency = COALESCE(excluded.currency, outcomes.currency),
                    updated_at = CURRENT_TIMESTAMP
                """,
                (opportunity_id, status, previous_status, notes, amount, currency)
            )

            # 3. Log to outcome_history
            conn.execute(
                """
                INSERT INTO outcome_history (opportunity_id, previous_status, new_status, notes)
                VALUES (?, ?, ?, ?)
                """,
                (opportunity_id, previous_status, status, notes)
            )

    def get_outcome_stats(self) -> Dict[str, int]:
        with self._conn() as conn:
            rows = conn.execute("SELECT status, COUNT(*) as count FROM outcomes GROUP BY status").fetchall()
            return {r["status"]: r["count"] for r in rows}

    def get_funnel_stats(self) -> Dict[str, Any]:
        with self._conn() as conn:
            rows = conn.execute("SELECT status, COUNT(*) as count FROM outcomes GROUP BY status").fetchall()
            status_map = {r["status"]: r["count"] for r in rows}

            sent = status_map.get("CONTACTED", 0) + status_map.get("PROPOSAL_SENT", 0)
            replies = status_map.get("REPLIED", 0) + status_map.get("CONVERSATION", 0)
            calls = status_map.get("CALL_SCHEDULED", 0) + status_map.get("CALL_COMPLETED", 0) + status_map.get("CALL", 0) + status_map.get("INTERVIEW", 0)
            offers = status_map.get("OFFER_RECEIVED", 0)
            paid = status_map.get("PAID", 0)
            completed = status_map.get("COMPLETED", 0)
            no_response = status_map.get("NO_RESPONSE", 0)

            total_active_trials = sent + replies + calls + offers + paid + completed + no_response

            return {
                "counts": status_map,
                "sent": sent,
                "replies": replies,
                "calls": calls,
                "offers": offers,
                "paid": paid,
                "completed": completed,
                "no_response": no_response,
                "total_trials": total_active_trials,
                "has_sufficient_data": total_active_trials >= 5
            }

    # =========================================================================
    # EXTERNAL JOBS (JobSpy: Indeed, LinkedIn, ZipRecruiter)
    # =========================================================================

    def save_external_jobs(self, jobs: List[Dict[str, Any]]) -> int:
        """Saves a batch of external jobs, updating existing ones on conflict."""
        if not jobs:
            return 0
        saved_count = 0
        with self._conn() as conn:
            for j in jobs:
                conn.execute(
                    """
                    INSERT INTO external_jobs (
                        id, site, title, company, location, job_url, job_url_direct,
                        min_amount, max_amount, currency, interval, is_remote,
                        description, skills_json, rate_tier, emails_json, posted_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(job_url) DO UPDATE SET
                        min_amount = COALESCE(excluded.min_amount, external_jobs.min_amount),
                        max_amount = COALESCE(excluded.max_amount, external_jobs.max_amount),
                        rate_tier = excluded.rate_tier,
                        skills_json = excluded.skills_json,
                        description = COALESCE(excluded.description, external_jobs.description)
                    """,
                    (
                        j["id"], j["site"], j["title"], j["company"], j.get("location"),
                        j["job_url"], j.get("job_url_direct"), j.get("min_amount"),
                        j.get("max_amount"), j.get("currency", "USD"), j.get("interval", "hourly"),
                        j.get("is_remote", 1), j.get("description", ""),
                        j.get("skills_json", "[]"), j.get("rate_tier", "UNKNOWN"),
                        j.get("emails_json", "[]"), j.get("posted_at")
                    )
                )
                saved_count += 1
        return saved_count

    def get_external_jobs(
        self,
        query: Optional[str] = None,
        site: Optional[str] = None,
        rate_tier: Optional[str] = None,
        min_hourly: Optional[float] = None,
        is_remote: Optional[bool] = None,
        limit: int = 25
    ) -> List[Dict[str, Any]]:
        """Queries stored external jobs with flexible filtering."""
        sql = "SELECT * FROM external_jobs WHERE 1=1"
        params: List[Any] = []

        if query:
            tokens = [t.strip() for t in query.split() if t.strip()]
            for token in tokens:
                sql += " AND (title LIKE ? OR description LIKE ? OR skills_json LIKE ? OR company LIKE ?)"
                t_param = f"%{token}%"
                params.extend([t_param, t_param, t_param, t_param])
        if site:
            sql += " AND site = ?"
            params.append(site.lower())
        if rate_tier:
            sql += " AND rate_tier = ?"
            params.append(rate_tier)
        if min_hourly is not None:
            sql += " AND ((interval = 'hourly' AND (max_amount >= ? OR min_amount >= ?)) OR (interval = 'yearly' AND (max_amount >= ? OR min_amount >= ?)))"
            yearly_equiv = min_hourly * 2000.0
            params.extend([min_hourly, min_hourly, yearly_equiv, yearly_equiv])
        if is_remote is not None:
            sql += " AND is_remote = ?"
            params.append(1 if is_remote else 0)

        sql += " ORDER BY CASE rate_tier WHEN 'TIER_A_HIGH_VALUE' THEN 1 WHEN 'TIER_B_MARKET' THEN 2 ELSE 3 END, created_at DESC LIMIT ?"
        params.append(limit)

        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
            results = []
            for r in rows:
                item = dict(r)
                item["skills"] = json.loads(item["skills_json"]) if item.get("skills_json") else []
                item["emails"] = json.loads(item["emails_json"]) if item.get("emails_json") else []
                results.append(item)
            return results
