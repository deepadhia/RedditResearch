# RedditResearch: session handoff (2026-11-30)

Written for whoever picks this up next (you, or a future Claude session). Everything here was true at the end of the session; the
numbers marked *hand-judged* come from one reviewer (the assistant) on small samples, so treat them as rough.

## 1. Goal and where it stands

**Goal (user's words):** find real people who have problems a developer can fix and will pay for, from authentic data (not ghost
postings like LinkedIn), and learn things useful for career growth and earning (India-based, backend-focused full-stack, 3 years,
target 15-20 LPA, 1,00,000+ INR/month freelance).

**Starting point:** a Reddit pipeline with 11.7k posts, **0 paid outcomes, 1 contacted, 4 reviewed**, a regex-only classifier, empty
compensation / skills / pain-cluster tables, and no feedback loop.

**End state:** the extraction layer is rebuilt and measured, a career report exists, and there is a full lead workflow (score ->
read threads -> draft replies -> track outreach -> follow up). **No outreach has been logged yet (`prospect_reviews` has 0 rows), so
nothing proves any of this earns money.** The next step that matters is the user replying to a few leads.

**Nothing is committed.** The folder is not a git repository (`git init` first if version history is wanted).

## 2. What was built, by area

| Area | Files | What it does |
|---|---|---|
| Shared extraction | `src/intelligence/extractors.py` | INR/USD pay with current/offer/expected/past/component/delta labels, years of experience, company + tier, skills, India eligibility, AI-training-gig detection, interview-debrief cues |
| Engines | `job_engine.py`, `interview_engine.py` (edited) | Now fill compensation/location/skills; interview gate needs several narrative cues + "interview/round" in the title |
| Career report | `src/intelligence/career_report.py`, CLI `report`, `reextract` | Pay by experience/company tier, offer ladder, comparables with links, pay by skill, skills demand, interview debriefs, channels, audit sample, CSV export |
| Comment ingest | `src/pipeline/ingest.py`, adapter `fetch_comments` (paginated), CLI `ingest-comments` | Fetches comment threads only for pay-bearing posts; resumable |
| Hiring leads | `src/intelligence/lead_scoring.py` | Tiers A / B / NEED with reasons and flags (seller, seeker, roundup, geo, unpaid, vendor, marketplace, low pay...) |
| Problem leads | `src/intelligence/problem_leads.py` | Operators describing a fixable problem without saying "hiring"; astroturf/duplicate-story detection; vendor/researcher/consumer/legal filters |
| Thread enrichment | `src/intelligence/lead_enrichment.py` | From comments: OP replied? says solved? how many pitched/applied? |
| Reply drafts | `src/intelligence/reply_drafts.py` | Public reply (useful advice, no pitch) + DM, or an application message; category-specific tips/questions; proof of work from the profile |
| Tracking | `src/storage/lead_tracking.py` | Status (reuses `prospect_reviews`), `lead_seen` (NEW badges), follow-ups, funnel |
| Digest | `src/intelligence/lead_digest.py` | Composes digest + replies doc, hides actioned/solved, freshness scoring, recurring-problems table |
| CLI | `src/cli/main.py` | New: `report`, `reextract`, `ingest-comments`, `leads`, `lead mark/list/funnel/draft`, `refresh`; `ingest --comments` |
| Config | `config/user_profile.json` | Added `proof_of_work` (see section 7: **needs the user's verification**) |
| Tests | `tests/test_extractors.py`, `test_lead_scoring.py`, `test_problem_leads.py`, `test_lead_workflow.py`, `test_comment_ingest.py`, `tests/fixtures/pay_gold.json` | **109 pass** (the 56 pre-existing plus new) |
| Docs | `README.md` | Documents the new commands; stale test count fixed |

## 3. How to run it

```powershell
python -m src.cli.main refresh                       # fetch last 7 days of lead subreddits, rebuild digest + reply drafts (slow: public API, rate limited)
python -m src.cli.main leads --enrich 0              # rebuild from stored posts, no network (~70 s of scoring)
python -m src.cli.main lead mark <reddit link> CONTACTED --notes "..."
python -m src.cli.main lead funnel                   # funnel + follow-ups due
python -m src.cli.main lead draft <reddit link>      # draft for one post
python -m src.cli.main report --days 180             # career report + pay CSV
python -m src.cli.main reextract                     # recompute stored job/interview rows (timestamped backup first)
python -m pytest tests -q
```

Outputs land in `reports/`: `leads_<date>.md`, `lead_replies_<date>.md`, `career_report_<date>.md`, `pay_observations_<date>.csv`.
Long commands (`refresh`, `leads` with enrichment) take 5-10 minutes; run them in the background and set `PYTHONUNBUFFERED=1` if
logging to a file, otherwise stdout looks empty until exit.

## 4. Measured results (all *hand-judged*, single reviewer, small samples)

| Thing | Before | After |
|---|---|---|
| Pay figures fully correct (value + label) | 76% (held-out, n=50) | 88% (fresh sample, n=50); 92% valid as pay. Gold set `pay_gold.json`: 155 items, 152 pass, test floor 95% |
| Comment-derived pay | 52% valid | 78% with a strict first-person filter, but only ~200 usable figures: **pay lives in posts, not comments** |
| Interview-debrief precision | ~14% | ~86%, with ~5% of real debriefs lost to veto filters |
| Old `DM_NOW` | 2 genuine of 13 | replaced by `lead_scoring.py` |
| Old `RESEARCH_FIRST` | ~5% genuine | replaced |
| Unbiased sample of 68 lead-sub posts | 0 genuine hiring leads | n/a: genuine leads are a few percent at most |
| Hiring A tier | n/a | 20 of 21 read as genuine hiring posts (tuned on the same posts) |
| Problem leads | 2-5% of problem posts genuine | PROBLEM tier ~7 of 12; top ~45 about a third; **~1-2 real problem leads a week** |
| Fresh-data check (19 leads that arrived after tuning stopped) | n/a | about half of the top tiers genuine; misses (founders asking "feedback", a school-ERP vendor) were fixed afterwards |

Biggest bug found: company regexes written lowercase with `flags=0` never matched capitalised names (TCS, Cognizant, EY, IBM...),
which had inverted the company-tier table. Fixed; TCS mentions went from 11 to 118.

## 5. Findings worth keeping

- 3-5 YoE (India, self-reported, developersIndia): offers median ~19-20 LPA vs current ~14; best offer vs stated current pay ~+40%.
  At ~3 YoE the peer median is ~13 LPA and ~45% report >= 15 LPA. Selection bias runs upward.
- AI evaluation / code-review contracts ($25-100/hr, some India-eligible) are a real recurring hiring channel; vendors (micro1 etc.) need vetting.
- Reddit pain subreddits are mostly sellers, vendors "researching" demand, practitioners, consumers asking for free help, and
  **astroturf**: the same story posted under two accounts (caught by word-set Jaccard plus shared rare words, e.g. an invented product name).
- Genuine problem leads look like: a finance/ops person with manual wire transfers, a Shopify + Royal Mail sync, order consolidation
  across three platforms, a spreadsheet + four Zaps, a production CRM outage.
- Willingness to pay is **unproven** for every lead; most people ask for a tool or advice, not a developer.

## 6. State of the data and database (`data/reddit_intel.db`, ~80 MB)

- `raw_posts` 32,675 (newest 2026-11-30), `raw_comments` 32,331. Lead subreddits were refreshed on 2026-11-30 (hiring boards had been
  stale since 25 Nov). developersIndia backfilled to 2026-06-03.
- `interview_intelligence`: **131 visible, 337 hidden** (`is_ghost=1`, reversible; nothing deleted). 118 genuine debriefs were inserted.
- `lead_seen`: 178 rows, the baseline recorded by the last run, so the **next** `refresh` shows genuine NEW badges. If a run is made just to
  test, it consumes that baseline.
- `prospect_reviews`: 0 rows (no outreach logged).
- Backups: `data/reddit_intel.pre-reextract-20261130-155131.db` (timestamped, the one to restore from) and an older, untimestamped
  `data/reddit_intel.pre-reextract.db`. Safe to delete the untimestamped one. A pre-backfill copy may remain in the session scratchpad.
- Most stored posts were never run through `classify` (the old opportunity classifier). The new lead and report code reads `raw_posts`
  directly, so this does not matter for them. The old `opportunities` / `weekend` / `prospects` commands and the web dashboard were
  **left untouched** and reflect only posts classified before this session.
- `pytest` was installed into the user's Python (the README lists it as a prerequisite).

## 7. Decisions and items waiting on the user

1. **Verify `proof_of_work` in `config/user_profile.json`.** Reply drafts quote it on the user's behalf. It was seeded from the local
   `stripe-webhook-reliability` README and package description only. Edit, extend or delete it. (The session ended with this question unanswered.)
2. **Nothing is committed**, and the user's standing rule is never to commit or push without being asked. The folder is not a git repo.
3. **Scheduling the refresh** was offered more than once and never accepted, so it was not set up. Do not offer it again unless asked;
   `refresh` is one command if they want to schedule it themselves.
4. The 337 hidden interview rows were hidden without an explicit yes (the user's request was to fix accuracy gaps). It is reversible via the backup.

## 8. Open work, in priority order

1. **User replies to leads and logs them** with `lead mark`. This is the only thing that creates evidence. After ~20 contacts the funnel
   rates start to mean something. Suggested kill rule given: if ~20 real replies produce no conversation or paid work in ~4 weeks, Reddit is not the channel.
2. Re-measure on a fresh hand-judged sample (pay extraction, lead tiers) before quoting accuracy again; the lead scorer has only had one small held-out check.
3. Validate the reply drafts with real recipients and adjust tone/length based on what gets answered.
4. Extend thread reading beyond the top 30 leads (needs network time), or cache more threads.
5. Recover missing experience levels (~1,300 pay figures had none) and grow the company list (76 of 131 debriefs have no recognised company).
6. International pay: r/ExperiencedDevs and r/cscareerquestions are configured but have no posts ingested (profile prefers remote/international).
7. A time trend (6 months of posts now exist) for offers and skill demand.
8. Housekeeping: hiring-board skills data comes from the small, skewed set of Reddit boards; use `jobs-hunt` (JobSpy) for broader demand.

## 9. Gotchas for the next session

- **Backslash collapsing:** in Bash/Python heredocs run through the tool, a double backslash became a single one, producing silent corruption
  (`\b` turned into a literal backspace in a regex; `"\n"` turned into a real newline inside a string). Prefer the Edit/Write tools for
  anything containing backslashes, and grep for `\x08` after patching regexes.
- Edit requires a fresh Read if the file changed on disk, including through your own scripts.
- Windows console is cp1252: print with `sys.stdout.reconfigure(encoding="utf-8")`. `python -I` ignores `PYTHONIOENCODING`.
- Do **not** mark real leads CONTACTED to test anything: it pollutes the funnel. The workflow tests use throwaway databases.
- `ingest` skips posts with body < 40 chars; Arctic Shift subreddit names are case-insensitive (checked); the API is slow and returns
  "422 slow down" under load, which the adapter retries.
- Pay figures are unverified self-reports; every number in the career report carries a sample size and cells under n=5 are suppressed.
- Extraction rules were tuned on the same samples used to judge them (except the held-out checks noted above), so expect slightly lower accuracy on new data.

## 10. Memory

The project state is also recorded in `C:\Users\DeepJAdhia\.claude\projects\D--Personal-Projects\memory\reddit-research-state.md`
(indexed in `MEMORY.md`), which a future session loads automatically.

## 11. Update 2026-12-02: fit gates and problem-lead leak fixes

- **Hiring A tier now means "fits you", not just "real hiring".** `lead_scoring.fit_misses()` demotes a genuine hiring post to B with
  `fit:` flags when it asks for more than your years + 1, has a senior/lead title with no range stated, has a non-matching main stack in
  the title (.NET, PHP, WordPress, Craft CMS, Java, Go...) or an off-role title (DevOps, ML/AI, data) without a core term (Node, Python,
  backend, full-stack...), pays under the floor (80% of the low end of `ctc_inr_lpa` = 12 LPA, about $1,149/mo, $12/hr), or is
  on-site/hybrid. `score_leads` also demotes A posts older than 21 days. Defaults come from `config/user_profile.json`; an optional
  `lead_fit` block there overrides any of them (`yoe`, `min_inr_lpa`, `min_usd_month`, `min_usd_hour`, `min_usd_year`, `remote_only`, `max_age_days`).
- **Problem leads:** new rejections for "I've built <product>" / "Selling my", content-marketing and story posts, research for SaaS ideas,
  venting, subscription cost-sharing, processor price shopping, and financing topics; one author's cross-posts merge into one lead
  (flag "also posted in r/...").
- Effect on stored data (100-day window, same posts): A 22 -> 5 (all 17 demotions checked; the experience parses were real stated
  requirements); PROBLEM+WATCH 105 -> 93, the 12 removed were all the junk listed in the 2026-12-02 review. 120 tests pass.
- The `reports/leads_2026-11-30.md` file was not regenerated (that would consume the `lead_seen` baseline); the next `refresh` uses the new rules.

## 12. Update 2026-12-02 (evening): first refresh with fit gates, three more leaks closed

- `refresh` ran (7 days fetched, 45-day window). Leaks found by reading the posts, now fixed with tests (121 pass): "equity based" is
  unpaid (C); two or more out-of-scope terms in the body (computer vision, OCR, OpenCV, FFmpeg, model training...) are a `fit:` miss (B);
  "We help businesses ..." is a seller; ad spend / Meta ads / SEO / ROAS count as non-developer topics; "since I posted / I showed my X"
  is a launch post.
- Today's digest was rebuilt offline (`refresh --no-ingest`) after deleting only the `lead_seen` rows today's runs had added, so NEW badges are kept.
  Result: A 3, B 38, PROBLEM 11, WATCH 62, 14 new. The previous version is kept only in the session scratchpad.
- The top ~16 problem leads read as real operators; the tail of WATCH (CPA questions, security news, "here's my stack" posts) is still noisy.

## 13. Update 2026-12-02 (night): money workflow, HN jobs, liveness and spam safety

User asked to turn the repo into something that earns, for ~30 minutes a day, across four paths: remote jobs/contracts, fixed-price
service offers, AI-eval / code-review gigs, and an earning-insights report. Built (all uncommitted, 137 tests pass):

- `src/adapters/hn_hiring.py`: latest two "Ask HN: Who is hiring?" threads via the Algolia API, stored in `raw_posts` as
  `hn_whoishiring` / `hn_<id>` (upsert, so edits like "filled" refresh). The "Freelancer? Seeking freelancer?" threads had zero client
  posts in six months and are not fetched. `src/intelligence/job_leads.py` scores them: location gate (REMOTE US / EEA / "AMER time
  zones" / "REMOTE (Brazil)" = not eligible), onsite-mentions-remote, filled, self-ads, fit gates. About 7-12 usable roles a month.
- `config/offers.json` + `src/intelligence/offers.py`: five fixed-price offers; a PROBLEM lead needs a specific keyword to match one.
- `src/storage/ledger.py`: `effort_log`, `lead_events`, `queue_log`; `scoreboard` (7/30/all windows, ₹ per hour, per-channel verdict
  that says "too early" until 20 contacts). PAID marks and `log income` for the same lead count once.
- `src/intelligence/daily_queue.py` + CLI `today`: follow-ups, then a rotation job/service/job/ai_eval..., capped to `daily_minutes`.
- `src/intelligence/liveness.py`: Reddit's JSON endpoints return 403; Arctic Shift `/api/posts/ids` `_meta` (`removal_type`,
  `was_deleted_later`, `retrieved_2nd_on`) tells removed/deleted/live/unverified. Front 25 of each pool checked per run, cached 20 h;
  removed posts get `is_ghost = 1`. First real run dropped 4 leads, including the freight post that was #2 in the first queue.
  `restricted_subreddits` counts AutoModerator karma/account-age notices (forhire, WebDeveloperJobs, shopify, ecommerce).
- Reddit cap (`reddit_actions_per_day`, default 3), `_CONTACT_RULE` flags, no links in first Reddit DMs.
- `src/intelligence/earning_insights.py` + CLI `earnings` (~1.5 min). Demand = posts the tuned scorers accept (`demand_ids`), not
  every post in a subreddit: the first version counted 4,831 "demand" posts in 30 days, mostly news and agency ads; now 317 (110 in the
  90 days before). Earnings regex needs first person and rejects "raised $1M" / "people here post $10k MRR"; fixed `$550 MRR` being
  read as $550M. Findings: AI agents / LLM features is the biggest paid-demand bucket (26 posts with money in 30 days); AI-built app
  rescue is thin (2 genuine owners in 60 days), so the `vibe_rescue` offer should not be the main bet.
- Also fixed: HN filled check now reads the title; ALBERT-style "max N years" / new-grad roles are a fit miss.
- Not yet verified: whether any of this produces replies. Outreach logged so far: 0. Judge by the scoreboard after ~20 contacts per channel.

## 14. Update 2026-12-03: warm-network and partner channels

Built after `reports/ai_earning_research_2026-12-03.md` (160k posts from 22 subreddits) found that every credible developer income story
got its first client through a relationship, and that cold-pitching a generic AI automation offer is the most common failure story.
All uncommitted; 143 tests pass.

- `src/storage/warm_network.py` + CLI `contact add | import | list`: people you know, ids `warm_<n>`. Each gets a stub `raw_posts` row
  (subreddit `warm_network`, empty body, `is_ghost = 1`) so `lead mark`, follow-ups, funnel and scoreboard work unchanged, while every
  digest and legacy pipeline skips it (they filter ghosts or short bodies). Follow-ups show the contact's `reach` as the link.
  The draft asks about one painful task and for intros; it never pitches.
- `src/intelligence/partner_leads.py`: PARTNER (agency / consultant with clients needs a paid builder), FOUNDER (paying customers,
  product needs a developer), NEW (agency with no clients yet, flagged). Rejects commission-only, revenue split, sales partners,
  "developer offering services to agencies", advice/reflection posts, learning buddies, tool testers. Flags location preferences,
  10+ years asks and website-design (WordPress/Webflow/Framer) work. Tuned by hand on the 120-day pull: 11 leads, all read as genuine,
  but that is the tuning set (no held-out check). About 3 a month. `today --fetch` now also ingests r/AiAutomations and r/AI_Agents
  (30 days backfilled 2026-12-03: 494 + 2,160 posts).
- `daily_queue`: rotation warm, job, partner, service, job, warm, ai_eval, partner, job, service; `is_reddit()` (no "_" in the id)
  decides what counts toward the Reddit allowance; an empty warm list puts an "Add people you know" section at the top of the report.
- `draft_partner` leads with reliability (integrations, webhooks, retries, monitoring) and asks for one small paid project first.
- Ledger channels now: warm, job, partner, service, ai_eval, other.
- Not verified: reply rates for any channel. 0 outreach logged; the warm list is empty until the user adds people.
