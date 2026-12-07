-- Ingestion run metadata for auditability and resume capability
CREATE TABLE IF NOT EXISTS ingestion_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subreddit TEXT NOT NULL,
    window_days INTEGER NOT NULL,
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP,
    status TEXT CHECK(status IN ('RUNNING', 'COMPLETED', 'FAILED', 'PARTIAL')),
    posts_fetched INTEGER DEFAULT 0,
    posts_new INTEGER DEFAULT 0,
    oldest_post_timestamp INTEGER,
    newest_post_timestamp INTEGER,
    error_message TEXT
);

-- Raw ingested Reddit posts (normalized, identity preserved)
CREATE TABLE IF NOT EXISTS raw_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reddit_post_id TEXT UNIQUE NOT NULL,
    subreddit TEXT NOT NULL,
    author TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT,
    created_utc INTEGER NOT NULL,
    permalink TEXT NOT NULL,
    score INTEGER DEFAULT 0,
    num_comments INTEGER DEFAULT 0,
    link_flair_text TEXT,
    crosspost_parent_id TEXT,
    source TEXT DEFAULT 'arctic_shift',
    is_ghost INTEGER DEFAULT 0,
    ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_raw_posts_sub_created ON raw_posts(subreddit, created_utc DESC);
CREATE INDEX IF NOT EXISTS idx_raw_posts_author ON raw_posts(author);
CREATE INDEX IF NOT EXISTS idx_raw_posts_created ON raw_posts(created_utc DESC);
CREATE INDEX IF NOT EXISTS idx_raw_posts_is_ghost ON raw_posts(is_ghost);

-- On-demand fetched comments
CREATE TABLE IF NOT EXISTS raw_comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reddit_comment_id TEXT UNIQUE NOT NULL,
    reddit_post_id TEXT NOT NULL,
    parent_id TEXT,
    author TEXT NOT NULL,
    body TEXT NOT NULL,
    created_utc INTEGER NOT NULL,
    score INTEGER DEFAULT 0,
    ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(reddit_post_id) REFERENCES raw_posts(reddit_post_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_raw_comments_post ON raw_comments(reddit_post_id);

-- Opportunities surfaced after filtering, classification, and deduplication
CREATE TABLE IF NOT EXISTS opportunities (
    id TEXT PRIMARY KEY,
    canonical_post_id TEXT NOT NULL,
    intent TEXT NOT NULL CHECK(intent IN ('A', 'B', 'C', 'D', 'E')),
    intent_confidence REAL NOT NULL,
    technical_fit TEXT NOT NULL CHECK(technical_fit IN ('S1', 'S2', 'S3')),
    technical_confidence REAL NOT NULL,
    commercial_signal TEXT NOT NULL CHECK(commercial_signal IN ('P1', 'P2', 'P3')),
    commercial_confidence REAL NOT NULL,
    currentness TEXT NOT NULL CHECK(currentness IN ('C1', 'C2', 'C3')),
    action TEXT NOT NULL CHECK(action IN ('DM_NOW', 'RESEARCH_FIRST', 'OBSERVE', 'IGNORE')),
    cv_match TEXT CHECK(cv_match IN ('CV_MATCH_STRONG', 'CV_MATCH_PARTIAL', 'CV_MATCH_GAP', 'CV_MATCH_OUTSIDE', 'SKILL_GAP', 'OUT_OF_SCOPE')),
    category_bucket TEXT CHECK(category_bucket IN ('DIRECT_JOB_MATCH', 'FREELANCE_BUSINESS_APP', 'ADJACENT_OPPORTUNITY', 'BUSINESS_PAIN', 'NOISE')),
    overall_confidence REAL NOT NULL,
    problem_summary TEXT NOT NULL,
    buyer_evidence TEXT,
    technical_match TEXT,
    commercial_evidence TEXT,
    observed_facts TEXT NOT NULL,
    inferences TEXT NOT NULL,
    recommended_next_step TEXT NOT NULL,
    weekend_fit TEXT DEFAULT 'UNKNOWN' CHECK(weekend_fit IN ('WEEKEND_NOW', 'WEEKEND_POSSIBLE', 'REVIEW', 'PART_TIME', 'LONG_TERM', 'NOT_FEASIBLE', 'UNKNOWN', 'HIGH', 'MEDIUM', 'LOW')),
    verification_status TEXT DEFAULT 'UNKNOWN' CHECK(verification_status IN ('VERIFIED', 'PARTIALLY_VERIFIED', 'UNKNOWN', 'SUSPICIOUS')),
    verification_signals TEXT,
    competition_signal TEXT DEFAULT 'UNKNOWN' CHECK(competition_signal IN ('LOWER_APPARENT', 'MEDIUM_APPARENT', 'HIGH_APPARENT', 'UNKNOWN')),
    competition_reasons TEXT,
    competition_level TEXT DEFAULT 'UNKNOWN' CHECK(competition_level IN ('LOW_APPARENT', 'MEDIUM_APPARENT', 'HIGH_APPARENT', 'UNKNOWN')),
    competition_confidence TEXT DEFAULT 'LOW' CHECK(competition_confidence IN ('HIGH', 'MEDIUM', 'LOW')),
    applicant_count INTEGER,
    engagement_velocity REAL DEFAULT 0.0,
    competition_evidence TEXT,
    priority_tier TEXT DEFAULT 'P4' CHECK(priority_tier IN ('P1', 'P2', 'P3', 'P4')),
    differentiation_angle TEXT,
    delivery_fit TEXT DEFAULT 'OUTSIDE_SCOPE' CHECK(delivery_fit IN ('CAN_DELIVER', 'CAN_DELIVER_WITH_ADJACENT_LEARNING', 'SIGNIFICANT_GAP', 'OUTSIDE_SCOPE')),
    opportunity_type TEXT DEFAULT 'IGNORE' CHECK(opportunity_type IN ('FULL_TIME', 'CONTRACT', 'FIXED_SCOPE_FREELANCE', 'SMALL_GIG', 'REFERRAL', 'CLIENT_PAIN', 'CAREER_INTELLIGENCE', 'DISCUSSION', 'IGNORE')),
    risk_flags TEXT,
    why_matched TEXT,
    budget_tier TEXT DEFAULT 'UNKNOWN',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(canonical_post_id) REFERENCES raw_posts(reddit_post_id)
);

CREATE INDEX IF NOT EXISTS idx_opp_intent_fit ON opportunities(intent, technical_fit, commercial_signal);
CREATE INDEX IF NOT EXISTS idx_opp_action ON opportunities(action);
CREATE INDEX IF NOT EXISTS idx_opp_currentness ON opportunities(currentness);
CREATE INDEX IF NOT EXISTS idx_opp_cv_match ON opportunities(cv_match);
CREATE INDEX IF NOT EXISTS idx_opp_bucket ON opportunities(category_bucket);
CREATE INDEX IF NOT EXISTS idx_opp_weekend_fit ON opportunities(weekend_fit);
CREATE INDEX IF NOT EXISTS idx_opp_verification ON opportunities(verification_status);
CREATE INDEX IF NOT EXISTS idx_opp_competition ON opportunities(competition_signal);
CREATE INDEX IF NOT EXISTS idx_opp_comp_level ON opportunities(competition_level);
CREATE INDEX IF NOT EXISTS idx_opp_priority_tier ON opportunities(priority_tier);
CREATE INDEX IF NOT EXISTS idx_opp_delivery_fit ON opportunities(delivery_fit);
CREATE INDEX IF NOT EXISTS idx_opp_type ON opportunities(opportunity_type);
CREATE INDEX IF NOT EXISTS idx_opp_budget_tier ON opportunities(budget_tier);

-- Cross-post mapping: One canonical opportunity can originate from multiple subreddits/posts
CREATE TABLE IF NOT EXISTS opportunity_sources (
    opportunity_id TEXT NOT NULL,
    reddit_post_id TEXT NOT NULL,
    subreddit TEXT NOT NULL,
    similarity_score REAL DEFAULT 1.0,
    PRIMARY KEY(opportunity_id, reddit_post_id),
    FOREIGN KEY(opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE,
    FOREIGN KEY(reddit_post_id) REFERENCES raw_posts(reddit_post_id)
);

-- Structured Job Market Intelligence
CREATE TABLE IF NOT EXISTS job_intelligence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reddit_post_id TEXT UNIQUE NOT NULL,
    role_title TEXT NOT NULL,
    company_type TEXT DEFAULT 'unknown',
    employment_type TEXT DEFAULT 'unknown',
    experience_required TEXT DEFAULT 'unknown',
    location TEXT DEFAULT 'unknown',
    remote_status TEXT DEFAULT 'unknown',
    compensation REAL,
    currency TEXT,
    skills_json TEXT NOT NULL,
    frameworks_json TEXT,
    cloud_json TEXT,
    database_json TEXT,
    ai_requirements TEXT,
    automation_requirements TEXT,
    project_description TEXT,
    created_utc INTEGER NOT NULL,
    is_ghost INTEGER DEFAULT 0,
    FOREIGN KEY(reddit_post_id) REFERENCES raw_posts(reddit_post_id)
);

CREATE INDEX IF NOT EXISTS idx_job_role ON job_intelligence(role_title);
CREATE INDEX IF NOT EXISTS idx_job_created ON job_intelligence(created_utc DESC);
CREATE INDEX IF NOT EXISTS idx_job_is_ghost ON job_intelligence(is_ghost);

-- Structured Interview Intelligence
CREATE TABLE IF NOT EXISTS interview_intelligence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reddit_post_id TEXT NOT NULL,
    company_type TEXT DEFAULT 'unknown',
    experience_level TEXT DEFAULT 'unknown',
    round_type TEXT NOT NULL,
    topic TEXT NOT NULL,
    question_or_problem TEXT NOT NULL,
    technologies_json TEXT NOT NULL,
    compensation_discussed TEXT,
    rejection_reason TEXT,
    source_date INTEGER NOT NULL,
    is_ghost INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(reddit_post_id) REFERENCES raw_posts(reddit_post_id)
);

CREATE INDEX IF NOT EXISTS idx_interview_round ON interview_intelligence(round_type);
CREATE INDEX IF NOT EXISTS idx_interview_date ON interview_intelligence(source_date DESC);
CREATE INDEX IF NOT EXISTS idx_interview_is_ghost ON interview_intelligence(is_ghost);

-- Recurring Buyer Pain Clusters
CREATE TABLE IF NOT EXISTS pain_clusters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cluster_name TEXT UNIQUE NOT NULL,
    description TEXT,
    frequency INTEGER DEFAULT 0,
    last_detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Opportunity to Pain Cluster link
CREATE TABLE IF NOT EXISTS opportunity_pain_clusters (
    opportunity_id TEXT NOT NULL,
    cluster_id INTEGER NOT NULL,
    PRIMARY KEY(opportunity_id, cluster_id),
    FOREIGN KEY(opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE,
    FOREIGN KEY(cluster_id) REFERENCES pain_clusters(id)
);

-- Skill mention tracking for aggregated market stats
CREATE TABLE IF NOT EXISTS skill_mentions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reddit_post_id TEXT NOT NULL,
    skill_name TEXT NOT NULL,
    category TEXT NOT NULL,
    created_utc INTEGER NOT NULL,
    FOREIGN KEY(reddit_post_id) REFERENCES raw_posts(reddit_post_id)
);

CREATE INDEX IF NOT EXISTS idx_skill_name_created ON skill_mentions(skill_name, created_utc);

-- Economic Feedback & Outcome Tracking (The Funnel)
CREATE TABLE IF NOT EXISTS outcomes (
    opportunity_id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK(status IN (
        'DISCOVERED', 'VERIFIED', 'CONTACTED', 'REPLIED', 
        'CALL_SCHEDULED', 'CALL_COMPLETED', 'PROPOSAL_SENT', 
        'OFFER_RECEIVED', 'PAID', 'COMPLETED', 'REJECTED', 
        'NO_RESPONSE', 'EXPIRED', 'SCAM', 'WITHDRAWN',
        'NEW', 'REVIEWED', 'CONVERSATION', 'CALL', 'INTERVIEW', 'NOT_RELEVANT'
    )),
    previous_status TEXT,
    contacted_at TIMESTAMP,
    response_at TIMESTAMP,
    response_type TEXT,
    conversation_at TIMESTAMP,
    call_at TIMESTAMP,
    interview_at TIMESTAMP,
    paid_at TIMESTAMP,
    amount REAL,
    currency TEXT,
    notes TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS outcome_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    opportunity_id TEXT NOT NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_outcome_history_opp ON outcome_history(opportunity_id);

-- Consultative Market Intelligence: Prospecting Engine
CREATE TABLE IF NOT EXISTS prospect_reviews (
    reddit_post_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'NEW',
    notes TEXT NOT NULL DEFAULT '',
    paid_amount REAL,
    paid_currency TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(reddit_post_id) REFERENCES raw_posts(reddit_post_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS seed_candidate_reviews (
    candidate_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    amount REAL,
    currency TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS prospect_scan_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    candidate_count INTEGER NOT NULL,
    qualified_count INTEGER NOT NULL,
    completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS insight_source_reviews (
    theme_id TEXT NOT NULL,
    reddit_post_id TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK(verdict IN ('RELEVANT', 'NOT_RELEVANT')),
    notes TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(theme_id, reddit_post_id),
    FOREIGN KEY(reddit_post_id) REFERENCES raw_posts(reddit_post_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS prospects (
    id TEXT PRIMARY KEY,
    reddit_post_id TEXT UNIQUE NOT NULL,
    subreddit TEXT NOT NULL,
    author TEXT NOT NULL,
    title TEXT NOT NULL,
    pain_summary TEXT NOT NULL,
    business_impact TEXT NOT NULL,
    matched_playbook TEXT NOT NULL,
    playbook_confidence REAL NOT NULL,
    acquisition_hours INTEGER DEFAULT 4,
    sales_hours INTEGER DEFAULT 3,
    implementation_hours INTEGER DEFAULT 15,
    total_initial_hours INTEGER DEFAULT 22,
    initial_build_hours INTEGER NOT NULL,
    ongoing_monthly_hours INTEGER NOT NULL,
    setup_price_min REAL NOT NULL,
    setup_price_max REAL NOT NULL,
    recurring_monthly_price REAL NOT NULL,
    steady_state_hourly_rate REAL DEFAULT 0.0,
    year_1_effective_rate REAL DEFAULT 0.0,
    payback_period_months REAL DEFAULT 0.0,
    effective_hourly_rate REAL NOT NULL,
    maintenance_burden TEXT NOT NULL CHECK(maintenance_burden IN ('LOW', 'MEDIUM', 'HIGH')),
    recommended_diagnostic TEXT NOT NULL,
    prospect_score REAL NOT NULL,
    created_utc INTEGER NOT NULL,
    evaluated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(reddit_post_id) REFERENCES raw_posts(reddit_post_id)
);

CREATE INDEX IF NOT EXISTS idx_prospect_score ON prospects(prospect_score DESC);
CREATE INDEX IF NOT EXISTS idx_prospect_playbook ON prospects(matched_playbook);
CREATE INDEX IF NOT EXISTS idx_prospect_burden ON prospects(maintenance_burden);
CREATE INDEX IF NOT EXISTS idx_prospect_y1_rate ON prospects(year_1_effective_rate DESC);

-- External Multi-Platform Job Postings (Indeed, LinkedIn, Glassdoor, ZipRecruiter via JobSpy)
CREATE TABLE IF NOT EXISTS external_jobs (
    id TEXT PRIMARY KEY,
    site TEXT NOT NULL,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    location TEXT,
    job_url TEXT UNIQUE NOT NULL,
    job_url_direct TEXT,
    min_amount REAL,
    max_amount REAL,
    currency TEXT DEFAULT 'USD',
    interval TEXT DEFAULT 'hourly',
    is_remote INTEGER DEFAULT 1,
    description TEXT,
    skills_json TEXT DEFAULT '[]',
    rate_tier TEXT DEFAULT 'UNKNOWN',
    emails_json TEXT DEFAULT '[]',
    posted_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_ext_jobs_site ON external_jobs(site);
CREATE INDEX IF NOT EXISTS idx_ext_jobs_rate_tier ON external_jobs(rate_tier);
CREATE INDEX IF NOT EXISTS idx_ext_jobs_created ON external_jobs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ext_jobs_title ON external_jobs(title);

