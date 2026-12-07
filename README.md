# Reddit Opportunity & Career Intelligence Pipeline (RedditIntel)

A local-first, unauthenticated Reddit intelligence pipeline and discovery engine engineered for software developers. It automatically ingests, deduplicates, filters, and classifies Reddit posts into two distinct pipelines:
1. **Side-Gig Discovery:** Identifies immediate, weekend-deliverable freelance opportunities (≤16–20 hours, $100–$500 budgets, discrete API/backend tasks) matching a specific CV stack (Node.js, React, TypeScript, SQL).
2. **Career & Market Intelligence:** Aggregates full-time roles, referral threads, self-reported technical interview breakdowns, and compensation discussions across developer communities. Verify each post before acting.

---

## Architecture Overview

```text
                                  REDDIT INTEL
                                       │
            ┌──────────────────────────┼──────────────────────────┐
            │                          │                          │
    CORPUS A: CAREER          CORPUS B: SIDE GIGS        CORPUS C: BUYER PAIN
  (Full-time / High CTC)    (Immediate Weekend Gigs)   (Consulting / Automation)
            │                          │                          │
  • r/developersIndia        • r/developers_hire        • r/SaaS
  • r/IndianDevelopers       • r/hiredev                • r/smallbusiness
  • r/ExperiencedDevs        • r/FullStackDevelopers    • r/Entrepreneur
  • r/cscareerquestions      • r/forhire                • r/sweatystartup
                                                        • r/n8n
            │                          │                          │
  Surfaced Intelligence:     Surfaced Opportunities:    Surfaced Demand:
  - ₹15–20L+ Tech Roles      - ≤16–20h Deliverables     - Manual operational pain
  - Referral Posts          - $100–$500 Budgets        - Tooling frustrations
  - Tech OA & System Design  - 24–72h Turnarounds       - Custom script needs
  - Market LPA Brackets      - API/Webhook Fixes        - Freelance consulting leads
```

### Core Design Principles
* **Zero Paid APIs:** Ingests public Reddit data via unauthenticated Arctic Shift REST archival endpoints. No Reddit Developer API tokens or monthly fees required.
* **Deterministic Local NLP & Heuristics:** No non-deterministic LLM hallucinations or costly API calls during ingestion. All classification uses explicit heuristic rules, regex pattern matching, and multi-tier CV alignment.
* **Corpus Density Over Volume:** Subreddits are selected strictly based on empirical opportunity density ($\frac{\text{Paid Relevant Gigs}}{\text{Total Posts}}$). Pure discussion boards (`r/reactjs`, `r/webdev`) are strictly excluded from the gig pipeline.
* **Personal Action Priority Ranking:** Opportunities are sorted by multi-factor alignment:
  $$\text{CV Match} \to \text{Delivery Fit} \to \text{Commercial Signal} \to \text{Weekend Fit} \to \text{Verification Status} \to \text{Recency} \to \text{Apparent Competition}$$

---

## Directory Structure

```text
RedditResearch/
├── config/                       # Ingestion configuration & lexicons
│   ├── keywords.json             # Keywords for tech, roles, pain points
│   ├── subreddits.json           # Curated subreddits across 3 strategic tiers
│   ├── user_profile.json         # Developer profile and CV matching criteria
│   └── vendor_patterns.json      # Negative vendor & bot scam suppression rules
├── data/
│   ├── seeds/                    # Static Web UI seed datasets (validated leads & models)
│   │   ├── business_problem_clusters.json
│   │   ├── lead_candidates_enriched.json
│   │   └── ranked_side_hustle_models.json
│   ├── speed_to_lead_alerts.json # Active real-time notification alerts
│   └── reddit_intel.db           # SQLite database with WAL mode & indexes
├── src/
│   ├── adapters/
│   │   ├── base.py               # Abstract data source interface
│   │   ├── arctic_shift.py       # Rate-limited Arctic Shift client with backoff
│   │   └── jobspy_adapter.py     # Multi-platform job aggregator (Indeed, LinkedIn)
│   ├── cli/
│   │   └── main.py               # Unified CLI (ingest, classify, pitch, jobs-hunt, watch)
│   ├── intelligence/
│   │   ├── interview_engine.py   # Interview debrief & question parser
│   │   ├── job_engine.py         # Direct hiring extraction & skill tagging
│   │   ├── opportunity_engine.py # Pipeline coordinator & classifier runner
│   │   ├── prospecting_engine.py # Buyer pain modeler & 1-click pitch generator
│   │   └── speed_to_lead.py      # Background daemon for high-value deal alerts
│   ├── pipeline/
│   │   ├── classifier.py         # 6-state commitment classifier & budget tiering
│   │   ├── deduplicator.py       # Content hashing & canonical deduplicator
│   │   ├── filter_heuristic.py   # Vendor noise & bot-scam detection
│   │   ├── filter_semantic.py    # Embeddings-based similarity filter
│   │   └── ingest.py             # Ingestion pipeline coordinator
│   ├── storage/
│   │   ├── db.py                 # SQLite initialization & additive migrations
│   │   ├── repository.py         # Data access methods & queries
│   │   └── schema.sql            # Complete relational database schema
│   └── web/
│       ├── server.py             # Flask REST API & Web route handlers
│       └── static/               # Interactive dark-mode dashboard UI
├── tests/
│   └── test_components.py        # 39 unit & integration tests covering all engines
├── archive/                      # Preserved historical experiments & quant backtests
│   ├── quant_research/           # Isolated stock momentum & algorithmic trading engines
│   └── legacy_experiments/       # Historical diagnostic scripts & report JSON dumps
├── scratch/                      # Clean temporary workspace (.gitkeep)
├── .gitignore                    # Python, SQLite WAL, cache, and OS ignore rules
├── requirements.txt              # Pinned production & development dependencies
└── README.md                     # Documentation & operator guide
```

---

## Classification Framework

### 1. Intent Classification
* **`A` (Direct Hiring):** Client or recruiter seeking developers with explicit budget or role.
* **`B` (Buyer Pain):** Potential buyer expressing operational friction without an explicit job post.
* **`C` (Career Intelligence):** Discussions on hiring rounds, salary benchmarks, or company culture.
* **`D` (General Discussion):** Technical questions, framework comparisons, portfolio showcases.
* **`E` (Vendor Noise / Seller):** Freelancers promoting services, `[For Hire]` posts, or agency marketing (automatically suppressed).

### 2. Commitment-Fit Model
* **`WEEKEND_NOW`:** Deliverable in ≤16–20 hours or ≤3 days, budget ≤$500, discrete API/backend task.
* **`WEEKEND_POSSIBLE`:** 16–30 hours or 7–14 days with bounded scope.
* **`REVIEW`:** Bounded technical scope matching core CV stack; timeline requires human review.
* **`PART_TIME`:** Recurring hourly assistance (5–15 hrs/week).
* **`LONG_TERM`:** Multi-month contract or full-time corporate role ($120k–$250k/yr).
* **`NOT_FEASIBLE`:** Explicitly full-time, out-of-scope technology (Flutter, Blender, Swift), or equity-only.

### 3. Verification & Competition Signals
* **Verification Status:** `VERIFIED`, `PARTIALLY_VERIFIED`, `UNKNOWN`, `SUSPICIOUS` (penalizes deleted accounts, mod-removed bodies, or unrealistic promises).
* **Apparent Competition:** Estimated from publicly visible comment counts, post age, and subreddit velocity (`LOWER_APPARENT`, `MEDIUM_APPARENT`, `HIGH_APPARENT`).

---

## Getting Started

### Prerequisites
* Python 3.11+ (Python 3.12 recommended)
* Virtual environment (optional, but recommended)

### Installation
```powershell
# Clone the repository
git clone <repo-url>
cd RedditResearch

# Install dependencies
pip install tabulate pytest
```

### Running Tests
Execute the full test suite:
```powershell
python -m pytest tests
```

---

## Daily money workflow (start here)

Built 2026-12-02 because the bottleneck was acting on leads, not finding them. About 30 minutes a day:

```bash
python -m src.cli.main today --fetch      # pull fresh HN + Reddit posts, write reports/today_<date>.md (5 actions with drafts)
python -m src.cli.main lead mark <id> CONTACTED   # after each message you send (REPLIED / CALL / PAID / REJECTED later)
python -m src.cli.main log time 0.5 --channel job # hours spent, per channel (job / service / ai_eval)
python -m src.cli.main log income 25000 --currency INR --lead <id>
python -m src.cli.main scoreboard         # hours, contacts, replies, income, ₹ per hour, per-channel verdict
python -m src.cli.main earnings           # monthly: reports/earning_insights_<date>.md (what buyers pay for, what people report earning)
```

- **Channels** in the queue, in rotation order:
  - `warm`: people you already know. Add them with `contact add "Name" --relation ex-colleague --org Company --reach WhatsApp`
    or `contact import contacts.csv` (columns name, relation, org, reach, note); list them with `contact list`. The draft asks about one
    painful task; it does not pitch. Contacts live only in the local database. This comes first because in the 2026-12-03 research
    (`reports/ai_earning_research_2026-12-03.md`) every credible developer income story got its first client through a relationship.
  - `job`: Hacker News "Who is hiring" posts open to India, plus Reddit hiring A tier.
  - `partner`: agencies and consultants with clients who need a paid builder, and founders with paying customers who need a developer
    (`src/intelligence/partner_leads.py`; about 3 a month across r/AiAutomations, r/AI_Agents, r/n8n, r/SaaS and the hiring subs).
    Commission-only, revenue-split, sales-partner and "developer offering services" posts are skipped.
  - `service`: operators whose problem matches a fixed-price offer in `config/offers.json`; edit names, prices and scope there.
  - `ai_eval`: AI-training / code-review contracts, shown with a vendor checklist.

  Follow-ups due come first; a lead skipped on three days is retired.
- **Removed posts:** Reddit removes about 9% of recent lead-subreddit posts after we store them. Before a lead is shown it is re-checked
  against the Arctic Shift archive's second crawl (`src/intelligence/liveness.py`); removed or deleted posts are dropped and hidden
  (`is_ghost = 1`). `today --offline` skips the check.
- **Reddit spam safety:** at most `reddit_actions_per_day` Reddit actions a day (default 3, `config/user_profile.json`; HN leads are not
  capped), no links in first Reddit messages, flags when the post says "no DMs" / "apply via" / "email us", and flags for subreddits whose
  AutoModerator removes comments from new or low-karma accounts.
- `daily_minutes` in `config/user_profile.json` sets the queue length (about 6 minutes an action). Check `proof_of_work` there before sending.

## CLI Reference & Usage

All features are accessible via `python -m src.cli.main <subcommand>`.

### 1. Ingestion & Classification

#### Ingest Reddit Posts
Fetch posts from Arctic Shift into the local SQLite database:
```powershell
# Ingest single subreddit for past 14 days
python -m src.cli.main ingest --subreddit developers_hire --days 14

# Ingest all configured V1 subreddits
python -m src.cli.main ingest --all-v1 --days 14
```

#### Run Classifier Pipeline
Process unclassified posts through heuristic filtering, deduplication, and the commitment classifier:
```powershell
python -m src.cli.main classify --limit 5000
```

---

### 2. Side-Gig Discovery

#### View Immediate Weekend Opportunities
Lists actionable freelance gigs scored for weekend feasibility:
```powershell
python -m src.cli.main weekend --limit 10
```

#### Filter Surfaced Opportunities
Filter canonical opportunities by intent, action priority, or CV match:
```powershell
# Show actionable direct-hiring opportunities matching CV
python -m src.cli.main opportunities --intent A --action DM_NOW --limit 15

# Show fixed-scope freelance projects
python -m src.cli.main opportunities --type FIXED_SCOPE_FREELANCE --limit 15
```

#### Inspect Detailed Opportunity Record
Examine extracted facts, inferences, verification signals, and why an opportunity matched:
```powershell
python -m src.cli.main detail opp_1wotlm7
```

---

### 3. Consultative Prospecting & Decision Engine (High Leverage / Low Burden)

Surfaces posts that may describe a buyer's own software problem or a direct request. The buyer-signal gate is conservative, but every result still needs manual verification. Playbook pricing, work hours, effective rates, and payback figures are hypothetical scenarios, not observed earnings or guaranteed ROI.

#### Scan & Filter High-ROI Prospects
```powershell
# Scan commercial subreddits and list top prospects
python -m src.cli.main prospects --scan --limit 15

# Filter for low maintenance burden side businesses (≤3-5h/month)
python -m src.cli.main prospects --max-burden LOW --limit 10

# Filter by proven playbook
python -m src.cli.main prospects --playbook PLAYBOOK_3_SPREADSHEET_TO_SAAS
```

#### Inspect Full Prospect Decision Dossier
Shows a proposed playbook and scenario estimates. Verify the diagnosis, scope, budget, and buyer identity from the original post before making an offer:
```powershell
python -m src.cli.main prospect 1ws9mmv
```

#### Validate a business idea in the web dashboard

Run `python -m src.cli.main prospects --scan` after ingesting new posts, start the
dashboard with `python -m src.cli.main web`, then open
`http://127.0.0.1:8765/career-intel`. The first
section shows recent source-linked posts and audits the citations behind the ten
saved ideas. Direct requests and first-person problems are separate labels;
neither label verifies a buyer's identity, budget, or willingness to pay.

Record **VERIFIED**, **CONTACTED**, **REPLIED**, **CALL**, **PROPOSAL**, **PAID**, or
**REJECTED** beside a post. Only a **PAID** outcome with a positive amount appears
as recorded revenue. Review notes and outcomes stay attached to the original
Reddit post even when the prospect scan is refreshed. Keep currencies separate.

The saved idea cards contain proposed fees, hours, and support effort. They are
offer hypotheses. Review the linked posts and confirm scope and price with an
actual buyer before using them for income planning.

Use `python -m src.cli.main requests --days 30 --limit 15` for direct technical
roles and project requests. This feed does not require a side-business playbook;
it groups contract/project posts separately from full-time roles and flags
possible location restrictions. The dashboard combines these direct requests
with first-person problem posts and keeps a follow-up history after a rescan.

The Lead Dispatch Lab stores its 20 saved candidate reviews in
`seed_candidate_reviews`. It does not create an opportunity when you record a
validation result. The freshness line on the dashboard shows the last ingestion
and prospect scan times; run `prospects --scan` when it says a rescan is needed.

#### Extract recurring problems from Reddit

Open `http://127.0.0.1:8765/problem-insights` after starting the web server.
The Problem Evidence page groups first-person problem statements by theme,
links to each original post, counts independent authors, separates business
posts from technical practitioner posts, and shows possible spend and workaround
mentions. Mark source excerpts relevant or irrelevant and record what you
verified. Two relevant independent authors promote a theme to a human-reviewed
repeated pattern. This is a prompt for interviews or a small paid service test,
not proof of demand or willingness to pay. The comment coverage count reveals
when discussions have not been ingested; absence of comments cannot corroborate
the theme.

---

### 4. Career Intelligence Pipeline

#### Browse Direct Full-Time & Contract Roles
Query hiring posts filtered by technical skill; confirm role and location details with the original source:
```powershell
# Direct Node/React roles
python -m src.cli.main career jobs --skill node --limit 15

# Remote-only engineering roles
python -m src.cli.main career jobs --remote --limit 15
```

#### Internal Employee Referrals
Surface referral offers that still require identity and availability checks:
```powershell
python -m src.cli.main career referrals
```

#### Technical Interview Experiences & OA Questions
Review real candidate interview debriefs, online assessment (OA) questions, and round breakdowns:
```powershell
# Search by topic (e.g. system design, dsa, event loop)
python -m src.cli.main career interviews --topic dsa --limit 10

# Search by company
python -m src.cli.main career interviews --company amazon
```

#### Developer Learnings & Technical Patterns
Extract common technical hurdles and interview pain points:
```powershell
python -m src.cli.main career learnings --skill postgres
```

#### Market Compensation & CTC Benchmarks
Aggregate real LPA (Lakhs Per Annum) compensation brackets across Indian tech communities:
```powershell
python -m src.cli.main career market --skill node --location bangalore
```

#### Lead digest: who is actually hiring (use this instead of `opportunities` / `weekend`)
```powershell
python -m src.cli.main refresh                    # fetch the last 7 days of lead subreddits, then rebuild everything below
python -m src.cli.main leads --days 45            # rebuild from stored posts: reports/leads_<date>.md + lead_replies_<date>.md
python -m src.cli.main leads --enrich 0           # skip the comment-thread step (no network)

# close the loop: record what you did, and the next digest hides it and nudges you to follow up
python -m src.cli.main lead mark <reddit link or id> CONTACTED --notes "replied publicly, DM sent"
python -m src.cli.main lead mark <link> PAID --amount 20000 --currency INR
python -m src.cli.main lead funnel                # contacted -> replied -> call -> proposal -> paid, by lead type, plus follow-ups due
python -m src.cli.main lead draft <link>          # print a reply draft for one post
```
**What the digest adds beyond tiers:** *Thread* column (read from the comments: did the poster reply, did anyone already
pitch, did they say it's solved, so you can skip crowded or finished threads); a **NEW** badge for leads first seen this run;
a **Follow-ups due** queue; your outreach **funnel**; and a **Recurring problems** table. `lead_replies_<date>.md` holds a
drafted public reply (useful advice, no pitch) and DM per lead, with `[brackets]` for what only you can fill in. Drafts use
the `proof_of_work` list in `config/user_profile.json`: edit it, it speaks on your behalf. Status is stored in the existing
`prospect_reviews` table, so the web dashboard shows the same records.
Rule-based scorer in `src/intelligence/lead_scoring.py`. Tier **A** = explicit hiring intent, a developer
role in the title, your stack or posted pay, nothing that blocks India, and it fits you (experience you have,
backend/full-stack in your stack, pay at or above the floor, remote, under 21 days old; tune via an optional
`lead_fit` block in `config/user_profile.json`). **B** = real but needs vetting or misses on fit
(AI-training vendors, marketplaces, early-stage or unclear pay, repeat posters; `fit:` flags say what does not match). **NEED** = a specific
technical ask in the poster's own words. Every row shows why it was tiered and what to be careful about.
Measured by hand (single judge, small samples): the older classifier's `DM_NOW` was 2 genuine of 13 and its
`RESEARCH_FIRST` about 5% genuine, while A-tier leads read as genuine hiring posts in 20 of 21 (A-tier size
varies by window). Genuine leads are rare (a few percent of hiring-board posts), so most posts are rejected on purpose.

The same digest has a **Problem leads** section (`src/intelligence/problem_leads.py`): operators who describe a
manual process, broken integration or outage without ever writing "hiring". It drops sellers, vendors
"researching" demand, practitioners, consumers asking for free help, legal/tax topics, and near-identical
stories posted from different accounts (usually a vendor seeding demand). Hand-checked: about 7 of 12 in the
PROBLEM tier and roughly a quarter of the top WATCH rows were genuine, about one or two a week. It does not
prove willingness to pay; send a helpful, specific reply rather than a pitch.

#### Career report: pay benchmarks, skills demand, hiring channels
```powershell
# Recompute compensation, skills, location and experience for rows already stored
# (writes a backup copy first; add --hide-noise to hide ad/advice rows from interview queries)
python -m src.cli.main reextract

# Write reports/career_report_<date>.md (add --print to also show it)
python -m src.cli.main report --days 180

# Widen the pay sample: backfill history, optionally with comment threads (slow)
python -m src.cli.main ingest --subreddit developersIndia --days 180 --comments
```
The report extracts INR pay (current / offer / expected, with bonuses, expenses, past jobs and
other people's pay removed), groups it by years of experience and company tier, compares your
profile target, ranks skills seen in hiring posts against your stack, and lists India-eligible
postings with posted pay. Every table shows its sample size and hides cells under n=5. All
figures are unverified self-reports; the audit sample at the end of the report lets you check
the labelling. Extraction logic lives in `src/intelligence/extractors.py`.

---

### 4. Outcome Funnel & Tracking

Track real-world outreach outcomes and calculate empirical conversion rates:
```powershell
# Record outreach feedback for an opportunity
python -m src.cli.main outcome --opp-id opp_1wotlm7 --status CONTACTED --notes "Sent proposal on Reddit DM"

# Record project payment
python -m src.cli.main outcome --opp-id opp_1wotlm7 --status PAID --amount 200 --currency USD

# View the empirical conversion funnel
python -m src.cli.main outcomes
```

#### View Database Statistics
Display high-level dataset metrics, classification breakdown, and verification health:
```powershell
python -m src.cli.main stats
```

---

## Empirical Subreddit Density Insights

During validation, candidate subreddits were audited for actual opportunity density ($\frac{\text{Paid Relevant Gigs}}{\text{Total Posts}}$) before ingestion:

| Subreddit | Total Sample | Hiring Posts | Node/React Tech | Weekend Fit | Paid Relevant Density | Conclusion |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **`r/developers_hire`** | 100 | **10%** | **3%** | **4%** | **5.0%** |  **Benchmark** (Direct buyers, high signal) |
| `r/remotejs` | 100 | 35% | 13% | 13% | ~1.5% *(net)* | ⚠️ Aggregator bot listicles (`omnijobs.io`) |
| `r/jobbit` | 100 | 99% | 8% | 6% | ~0.0% *(net)* | ❌ 60%+ moderator-removed posts & spam |
| `r/freelance_forhire` | 100 | 44% | 1% | 6% | 0.0% | ❌ Non-tech (Virtual assistants & illustrators) |
| `r/reactjs` | 100 | 0% | 0% | 0% | 0.0% | ❌ Strictly technical discussions |
| `r/node` | 100 | 0% | 0% | 0% | 0.0% | ❌ Strictly technical discussions |
| `r/webdev` | 100 | 0% | 0% | 0% | 0.0% | ❌ Subreddit rules ban hiring posts in feed |

**Conclusion:** Side-gig ingestion must remain strictly focused on verified developer-hiring boards (`r/developers_hire`, `r/FullStackDevelopers`, `r/hiredev`, and filtered `r/forhire`). Pure discussion boards dilute discovery with 100% non-commercial content.

---

## License

Internal Research Project — Local Use Only.
