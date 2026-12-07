# Product Opportunity Discovery — Experimental Research Report

**Experiment Date:** 2026-12-03  
**Isolation Guarantee:** Read-only read from `data/reddit_intel.db` (`r/smallbusiness`, `r/Shopify`, `r/bookkeeping` only); all new ingestion, filtering, clustering, and scoring ran inside `scratch/product_discovery/experiment.db`. Production freelance scanner, classifiers, and digests were untouched.  
**Total Dataset Collected:** `5,027` items across `20` sources → `140` multi-signal pain candidates after rejecting `4,887` showcases, demand-fishing surveys, vendor promos, celebrations, and weak-signal posts, then manually audited for independent author evidence.

---

## 1. Research Coverage Report (20 Target Sources)

| Source | Method | Status | Fetched | Kept (Valid >=60 chars, Non-Removed) | Actual Span Covered | Limitations / Failures Observed |
|---|---|---|---:|---:|---:|---|
| `r/smallbusiness` | Prod DB (Read-Only) | `OK_FROM_PROD_DB_RO` | 1,837 | 1,837 | 180d slice (`~68d` dense) | Pre-filtered `is_ghost=0` |
| `r/Rag` | Arctic Shift (`>=48h` aged) | `OK` | 400 | 327 | ~34d | Occasional 422 rate-limit backoff (resolved) |
| `r/Accounting` | Arctic Shift (`>=48h` aged) | `OK` | 400 | 323 | ~5d | Very high post volume (mostly career/CPA talk) |
| `r/CreditCardsIndia` | Arctic Shift (`>=48h` aged) | `OK` | 400 | 312 | ~3d | High daily velocity; only 3 days fit in 400 posts |
| `r/Shopify` | Prod DB (Read-Only) | `OK_FROM_PROD_DB_RO` | 297 | 297 | ~28d | Pre-filtered `is_ghost=0` |
| `r/excel` | Arctic Shift (`>=48h` aged) | `OK` | 400 | 288 | ~20d | Many free-formula Q&A posts |
| `r/sysadmin` | Arctic Shift (`>=48h` aged) | `OK` | 400 | 285 | ~10d | High velocity; many news/rant threads |
| `r/LocalLLaMA` | Arctic Shift (`>=48h` aged) | `OK` | 400 | 261 | ~4d | Model release/hardware heavy |
| `r/algotrading` | Arctic Shift (`>=48h` aged) | `OK` | 400 | 235 | ~37d | Heavy backtest/crypto strategy tinkering |
| `r/ObsidianMD` | Arctic Shift (`>=48h` aged) | `OK` | 400 | 219 | ~14d | Heavy plugin announcements |
| `r/PKMS` | Arctic Shift (`>=48h` aged) | `OK` | 400 | 202 | ~109d | Clean multi-month window |
| `r/productivity` | Arctic Shift (`>=48h` aged) | `OK` | 400 | 156 | ~16d | Mostly personal habit/procrastination posts |
| `r/selfhosted` | Arctic Shift (`>=48h` aged) | `OK` | 400 | 72 | ~5d | Many link/image posts (<60 char selftext) |
| `GitHub Issues & Discussions` | Unauthenticated GitHub Search API | `PARTIAL_OK` | 65 (+31 targeted OSS) | 96 | 180d | Initial `sort=reactions-+1` failed HTTP 422; fixed with `sort=comments` and repo-scoped queries (`actual`, `ragflow`, `paperless-ngx`, `immich`). **GitHub Discussions omitted** (requires GraphQL auth). Global `sort=comments` pulled 2,500-comment agent-coordination bot threads (`StegVerse-Labs`, `CYRIS`) which were excluded manually. |
| `r/bookkeeping` | Prod DB (Read-Only) | `OK_FROM_PROD_DB_RO` | 58 | 58 | ~28d | Small high-signal subreddit |
| `Hacker News Ask HN` | HN Algolia Search API | `OK` | 60 | 56 | 180d | Clean `points > 5–15` stories |
| `r/ExperiencedDevs` | Arctic Shift (`>=48h` aged) | `OK (Low survival)` | 200 | 17 | ~90d window | Strict AutoMod removes non-qualifying posts (`1up/147c` threads survive) |
| `r/ClaudeAI` | Arctic Shift (`>=48h` aged) | `OK (Low survival)` | 200 | 15 | ~90d window | Diagnostic check of 50 posts: 47 flagged `removed_by_category`, 30 `<60` chars |
| `r/dataengineering` | Arctic Shift (`>=48h` aged) | `OK (Degraded yield)` | 200 | 3 | ~90d window | Diagnostic check of 50 posts: 47 `removed_by_category`, 42 `<60` chars/link-only |
| `r/IndiaInvestments` | Arctic Shift (`>=48h` aged) | `OK (Degraded yield)` | 200 | 1 | ~90d window | Diagnostic check of 50 posts: 49 `removed_by_category`, 48 `<60` chars/link-only |

---

## 2. Top 20 Concrete Customer Problems (Structured Evidence)

> **Integrity note:** Fields not explicitly stated in the observed posts are marked `Not stated`. Posts suspected of vendor/founder market-research framing are explicitly flagged `Medium (founder-research risk)`.

### P1. Multi-Page PDF / Merged Table Parsing Corruption in RAG Pipelines
- **Target Customer:** Applied AI / RAG developers and operations teams indexing complex contracts or invoices.
- **Specific Problem:** Merged table cells, two-column PDFs, and layout analyzers scramble row-to-number relationships before the LLM even runs.
- **Frequency / Loss:** Ongoing across production workloads (`7,400–7,500` contracts in `1y3r18p`; *"Most RAG quality problems I've debugged turned out to be parsing problems"* in `1y9omnq`).
- **Workaround / Attempted Tools:** Benchmarking MarkItDown, Docling, MinerU, PyMuPDF4LLM, RagFlow.
- **Remaining Dissatisfaction:** `MinerU` and `DeepDoc` fail on tables (`ragflow#16060`); PDF slices stop building chunks (`ragflow#17173`).
- **Explicit WTP:** Not stated. **AI Necessary?** Yes (hybrid layout/vision parsing + deterministic validation). **Confidence:** High.
- **Independent Supporting Posts:**
  1. `hyeonsang010716` (`2026-12-01`, `r/Rag`): *"Most RAG quality problems I've debugged turned out to be parsing problems. A merged table cell comes loose and the model can't tell which row a number belongs to..."* — [1y9omnq](https://www.reddit.com/r/Rag/comments/1y9omnq/i_benchmarked_5_documenttomarkdown_converters_on/)
  2. `AI_Explorer_82` (`2026-11-23`, `r/Rag`): *"I have roughly 7,400–7,500 contract..."* inconsistent contract PDFs — [1y3r18p](https://www.reddit.com/r/Rag/comments/1y3r18p/has_anyone_successfully_built_rag_over_thousands/)
  3. `arindammondal` (`2026-10-31`, `r/Rag`): *"Best PDF parser / OCR for extracting structured data from invoices"* — [1xkb6p7](https://www.reddit.com/r/Rag/comments/1xkb6p7/best_pdf_parser_ocr_for_extracting_structured/)
  4. `infiniflow/ragflow` (`GitHub Issues`): *"MinerU failed to parse the table and The DeepDoc layout analyzer failed"* — [ragflow#16060](https://github.com/infiniflow/ragflow/issues/16060)

### P2. Hallucinated Figures & Unverifiable Citations in Long-Form / Financial RAG
- **Target Customer:** Finance, compliance, legal, and membership-org teams generating LLM answers/reports from source documents.
- **Specific Problem:** LLMs hallucinate connective tissue on long documents, drop exact financial figures, or produce citations users cannot blindly trust.
- **Frequency / Loss:** Every report/query; *"A wrong number can sink an application"* (`1xlacmo`).
- **Workaround / Attempted Tools:** CustomGPT, relational DB + LLM hybrids (`1xpw1pq`), loss-bounded compression (`1xyphyw`).
- **Remaining Dissatisfaction:** Standard RAG hits ~70–80% relevance without deterministic verification against original text/numbers (`1xpw1pq`, `1y9r5zv`).
- **Explicit WTP:** Not stated. **AI Necessary?** Yes (generation + retrieval), paired with **deterministic numeric/span verification**. **Confidence:** High.
- **Independent Supporting Posts:**
  1. `alatmaca` (`2026-11-01`, `r/Rag`): *"Every financial figure must be correct and traceable to its original source. A wrong number can sink an application."* — [1xlacmo](https://www.reddit.com/r/Rag/comments/1xlacmo/how_do_you_balance_freeform_llm_writing_with/)
  2. `ALexiosK11` (`2026-11-17`, `r/Rag`): *"standard RAG for long-form reading is fundamentally broken... it just gives you a 'gist' and hallucinates connective tissue."* — [1xyphyw](https://www.reddit.com/r/Rag/comments/1xyphyw/how_i_fixed_rag_hallucinations_on_1000page_books/)
  3. `Kendall-Kaiser95` (`2026-12-01`, `r/Rag`): *"How much can you trust RAG chatbot citations when working with internal..."* — [1y9r5zv](https://www.reddit.com/r/Rag/comments/1y9r5zv/how_much_can_you_trust_rag_chatbot_citations_when/)

### P3. Developers Ignoring Noisy AI PR Reviewers & Struggling to Review Multi-File AI Agent Sessions
- **Target Customer:** Senior software engineers and teams using Claude Code / Cursor / Codex.
- **Specific Problem:** Multi-file AI coding sessions produce large change sets hard to audit cleanly, while automated cloud PR review bots spam noisy/pedantic comments developers ignore.
- **Frequency / Loss:** Daily / every PR (`1y5bh5q` has `147` comments; `1y8oqpl`).
- **Workaround / Attempted Tools:** Prompting the coding agent to self-review; ignoring PR review bots.
- **Remaining Dissatisfaction:** Cloud bots create noise fatigue and send code externally (privacy/training anxiety seen in `HN 50352757`).
- **Explicit WTP:** Not stated directly on threads (existing market pays `$24–$72/dev/mo` for CodeRabbit). **AI Necessary?** Partial (static AST/test gates first, AI second for intent check). **Confidence:** High.
- **Independent Supporting Posts:**
  1. `fragzt0r` (`2026-11-25`, `r/ExperiencedDevs`, `147` comments): *"How do you review code changes that Claude Code wrote during a session?"* — [1y5bh5q](https://www.reddit.com/r/ExperiencedDevs/comments/1y5bh5q/how_do_you_review_code_changes_that_claude_code/)
  2. `koochi10` (`2026-11-29`, `r/ExperiencedDevs`): *"Is anyone else ignoring the automated AI code review comments on pull requests? I find most dev's completely ignore them."* — [1y8oqpl](https://www.reddit.com/r/ExperiencedDevs/comments/1y8oqpl/ai_code_review_is_terrible/)
  3. `user052919` (`2026-11-03`, `Hacker News`, `536up/163c`): *"OpenAI seems to be silently re-enabling model training on Codex chats"* — [50352757](https://news.ycombinator.com/item?id=50352757)

### P4. QuickBooks / Jobber / Open-Banking Disconnections, Duplicate Entries & Silent Missing Transactions
- **Target Customer:** Bookkeepers, accounting teams, and SMB service operators (`Jobber`, `Housecall Pro`, `QBO`, `Actual Budget`).
- **Specific Problem:** Linked bank feeds disconnect or spawn duplicate accounts; field-service invoicing tools don't match QuickBooks deposits; double-clicks or API bugs duplicate or drop booked transactions.
- **Frequency / Loss:** Monthly close disruption (*"every month... like whack a mole"* in `1xswlwc`).
- **Workaround / Attempted Tools:** Manual statement comparison and duplicate cleanup inside QBO/Actual.
- **Remaining Dissatisfaction:** Silent skips (`actual#9063`) and duplicate syncs corrupt books without pre-import validation.
- **Explicit WTP:** Not stated directly (bookkeepers already pay `$200/mo` for Keeper). **AI Necessary?** Mostly **No** (deterministic integer-cent matching + webhook/idempotency rules; AI only for fuzzy merchant memo matching). **Confidence:** High.
- **Independent Supporting Posts:**
  1. `cpamama6969` (`2026-11-10`, `r/bookkeeping`): *"A second bank account was created and duplicate activity synced up into QBO. The other account did not have any activity after mid-month pushed over."* — [1xswlwc](https://www.reddit.com/r/Bookkeeping/comments/1xswlwc/quickbooks_linked_accounts/)
  2. `Spirited_Standard_54` (`2026-12-02`, `r/smallbusiness`): *"clients on Jobber or Housecall Pro always had QuickBooks that didn't quite match. Duplicate invoices, deposits that didn't line up..."* — [1yalus8](https://www.reddit.com/r/smallbusiness/comments/1yalus8/does_your_invoicing_software_ever_not_match_your/)
  3. `actualbudget/actual` (`GitHub Issues`): *"Enable Banking: booked transaction returned by the API is silently skipped"* — [actual#9063](https://github.com/actualbudget/actual/issues/9063) & [actual#9325](https://github.com/actualbudget/actual/issues/9325)

### P5. Bookkeeping / Tax Firms Missing Deadlines & Paying Penalties When Clients Ghost on Documents
- **Target Customer:** Small bookkeeping and multi-state tax accounting firms (`10–50+` clients).
- **Specific Problem:** Tracking multi-state tax extension rules and chasing non-responsive clients for monthly-close documents via memory/email causes missed deadlines and thousands in penalties.
- **Frequency / Loss:** Monthly close / quarterly tax deadlines; *"resulting penalties ran into the thousands"* and *"nearly lost a multi-state client"* (`1xnwv3b`).
- **Workaround / Attempted Tools:** Manual willpower, email reminders; Content Snare (`$35–$215/mo` capped by active requests), TaxDome (`$1,500/yr`), Karbon (`$59–$89/user/mo`).
- **Remaining Dissatisfaction:** Existing practice suites are over-engineered or charge per-seat/active-request penalties.
- **Explicit WTP:** Implied by commercial spend on existing tools. **AI Necessary?** Optional (AI extracts document type/date/missing fields from client replies; scheduling/reminders are deterministic). **Confidence:** High.
- **Independent Supporting Posts:**
  1. `D513_user` (`2026-11-04`, `r/bookkeeping`): *"relying on memory and willpower to track multi-state sales tax deadlines for dozens of clients just wasn't sustainable... resulting penalties ran into the thousands."* — [1xnwv3b](https://www.reddit.com/r/Bookkeeping/comments/1xnwv3b/how_is_your_firm_protecting_against_missed_tax/)
  2. `the_secret_my_gf_dk` (`2026-11-26`, `r/smallbusiness`): Growing Montreal restaurant outpacing family spreadsheet bookkeeping — [1y68z3q](https://www.reddit.com/r/smallbusiness/comments/1y68z3q/looking_for_accounting_advices_no_tax_advice/)

### P6. Shopify Stocky Discontinuation Leaving Multi-Location Merchants Without Supplier/PO Tools
- **Target Customer:** Multi-location Shopify & Shopify POS merchants.
- **Specific Problem:** Shopify shut down Stocky (`Aug 31, 2026`, export window closing Nov 2026), removing built-in forecasting/low-stock/PO workflows without migrating supplier records or historical POs into native Shopify Admin.
- **Frequency / Loss:** Ongoing weekly purchasing/transfers (`1y2x27h`, `1ya7yff`).
- **Workaround / Attempted Tools:** Manual CSV exports; evaluating Prediko (GMV-scaled pricing), Katana/Cin7 (expensive ERPs), or IFH (`$25+/mo`).
- **Remaining Dissatisfaction:** Shopify native Admin lacks velocity reorder points and supplier lead-time tracking; supplier records could not be exported from Stocky.
- **Explicit WTP:** Merchants migrating from free-with-POS Stocky resist high GMV-percentage pricing. **AI Necessary?** No for core math (optional for parsing PDF supplier quotes/invoices). **Confidence:** High.
- **Independent Supporting Posts:**
  1. `FloorwalkByMSPJ` (`2026-11-22`, `r/smallbusiness`): *"Stocky stopped working on August 31... Shopify doesn't move Stocky history into Shopify for you, and supplier records can't be exported or imported."* — [1y2x27h](https://www.reddit.com/r/smallbusiness/comments/1y2x27h/stockys_export_window_is_closing_heres_how_we/)
  2. `AntiochRoad` (`2026-12-01`, `r/Shopify`): *"Handling preorders with 3PL"* without breaking inventory restock workflows — [1ya7yff](https://www.reddit.com/r/shopify/comments/1ya7yff/handling_preorders_with_3pl/)

### P7. Small Shopify Stores Losing Access to Open Order & Customer Data When Accounts Are Flagged
- **Target Customer:** Independent Shopify merchants without external CRM/ERP sync.
- **Specific Problem:** Automated risk/compliance flags lock merchants out of customer/order fulfillment views with slow support turnaround (`1xw24p6`), mirrored on mobile platforms (`HN 50697631`: Apple dev account suspended 69 days with no human response).
- **Frequency / Loss:** Catastrophic event; *"Lost customers (cant see their order and further details)"*.
- **Workaround / Attempted Tools:** Regretting never syncing Shopify to Google Sheets or an external CRM.
- **Remaining Dissatisfaction:** Zero default off-platform live mirror for independent merchants.
- **Explicit WTP:** Not stated. **AI Necessary?** No (event-driven webhook + API sync). **Confidence:** High.
- **Independent Supporting Posts:**
  1. `securecyberdata` (`2026-11-14`, `r/Shopify`): *"Shopify has flagged my store and I have some orders to fulfilled... I never integrated Shopify with any outside CRM/Google Sheets... Lost customers(cant see their order and further details)."* — [1xw24p6](https://www.reddit.com/r/shopify/comments/1xw24p6/store_flagged/)
  2. `Moseyonouttahere` (`2026-11-14`, `r/smallbusiness`): 6-year Shopify jeweler hit by Shopify Balance account fraud/lockout — [1xwgfgt](https://www.reddit.com/r/smallbusiness/comments/1xwgfgt/small_businesses_beware_shopify_payments_theft/)
  3. `spichakovda` (`2026-11-30`, `Hacker News`, `701up/229c`): Apple suspended dev membership 69 days with zero human response — [50697631](https://news.ycombinator.com/item?id=50697631)

### P8. Shopify Backend Draft Orders Missing Real-Time Carrier Rate Estimation
- **Target Customer:** Custom-order / event-based Shopify merchants (`1y69o91`) and international SMB shippers (`1y2uzqq`).
- **Specific Problem:** Creating custom draft orders requires quoting shipping externally on UPS/carrier retail sites (higher than Shopify label rates, causing customer sticker shock) and hand-building international customs invoices (`30%` non-US orders delayed at borders).
- **Frequency / Loss:** Daily / per custom or international order.
- **Workaround / Attempted Tools:** Checking retail UPS website manually; filling commercial invoices by hand (`1y2uzqq`).
- **Remaining Dissatisfaction:** Manual steps leak margin and delay border clearance.
- **Explicit WTP:** Not stated. **AI Necessary?** No (deterministic carrier/customs APIs, optional HS-code lookup assist). **Confidence:** High.
- **Independent Supporting Posts:**
  1. `corgis_are_assholes` (`2026-11-26`, `r/Shopify`): *"I don't see anywhere in the shopify backend draft order section to estimate shipping costs. I do it on the official UPS site, but it's obviously more expensive than buying labels through Shopify."* — [1y69o91](https://www.reddit.com/r/shopify/comments/1y69o91/is_there_an_easy_way_to_estimate_shipping_costs/)
  2. `r/ecommerce` (`2026-11-22`, from stored leads): *"About 30% of our orders go outside the US now and customs paperwork is eating our afternoons."* — [1y2uzqq](https://reddit.com/r/ecommerce/comments/1y2uzqq/international_shipping_software_for_ecommerce/)

### P9. Small-Merchant 3PL & Freight Invoice Overcharges Going Unaudited (`400`-Row Monthly Bills)
- **Target Customer:** Small DTC / Shopify merchants using 3PL warehouses.
- **Specific Problem:** Monthly 3PL invoices arrive as 400-row CSVs/PDFs mixing pick/pack/box/dimensional surcharges; checking lines against contracted rate cards manually takes hours so owners just pay blindly.
- **Frequency / Loss:** Monthly; Loop competitor benchmark notes freight overcharges typically average `2–5%` of spend.
- **Workaround / Attempted Tools:** Rough visual total check; enterprise tools (`Loop`, `Cass`) target `$50k–$100k+/mo` freight shippers with custom enterprise contracts.
- **Explicit WTP:** Not stated. **AI Necessary?** Hybrid (AI extracts unstructured rate-card rules + PDF lines; deterministic math verifies overcharges). **Confidence:** **Medium (Provisional — founder-research risk: `1y4utf9` & `1yal01k` both read like SaaS idea-discovery framing).**
- **Independent Supporting Posts:**
  1. `novarix_` (`2026-11-25`, `r/smallbusiness`): *"How do you audit recurring 3PL, freight, or supplier invoices for hidden overcharges without spending half a day in Excel?"* — [1y4utf9](https://www.reddit.com/r/smallbusiness/comments/1y4utf9/how_do_you_audit_recurring_3pl_freight_or/)
  2. `SilentFrostBorn` (`2026-12-02`, `r/smallbusiness`): *"You get a 400-row spreadsheet or PDF full of pick fees, pack fees, box charges, and random surcharges."* — [1yal01k](https://www.reddit.com/r/smallbusiness/comments/1yal01k/how_do_you_guys_check_your_monthly_3pl_invoices/)

### P10. LLM Bank Statement PDF-to-CSV Converters Failing Deterministic Integer-Cent Math
- **Target Customer:** Bookkeepers, SMBs converting PDF bank/card statements to CSV (`1y7c5cx`, `1wqorrx`).
- **Specific Problem:** AI PDF-to-CSV wrappers hallucinate digits, drop rows on 400-row multi-currency statements, and fail running-balance checks, taking longer to debug than manual entry.
- **Frequency / Loss:** Monthly statement close.
- **Workaround / Attempted Tools:** Manual copy-paste/cleaning, generic PDF converters.
- **Explicit WTP:** Not stated. **AI Necessary?** Hybrid (OCR/layout extraction + mandatory deterministic running-balance `start + credits - debits == end` invariant check). **Confidence:** Medium (2 posts; `1y7c5cx` reads practitioner-authored).
- **Independent Supporting Posts:**
  1. `Searcher-505` (`2026-11-28`, `r/Accounting`): *"When you run a 400-row corporate statement or a multi-currency PayPal/Stripe export through them, they routinely break in ways that cost more time to debug than keying the ledger manually."* — [1y7c5cx](https://www.reddit.com/r/Accounting/comments/1y7c5cx/why_llmbased_bank_statement_converters_fail_on/)
  2. `SyedHussainSaber` (`2026-09-26`, `r/smallbusiness`): *"Convert/extract the transactions -> Fix dates and descriptions -> Check debit/credit columns..."* — [1wqorrx](https://www.reddit.com/r/smallbusiness/comments/1wqorrx/whats_the_most_annoying_part_of_working_with_bank/)

### P11. Field Contractors Losing Faded Thermal Receipts & Refusing Bloated Accounting Apps
- **Target Customer:** Trades, field contractors, mobile service businesses (`1xum6ll`, `1wrdg2b`).
- **Specific Problem:** Thermal receipts fade in truck gloveboxes before tax season (`"ended up overpaying on taxes"`), while QuickBooks/Expensify mobile apps require too many taps/logins on-site with dirty hands.
- **Frequency / Loss:** Daily purchases; lost tax write-offs annually.
- **Workaround / Attempted Tools:** Glovebox pile, QuickBooks, Expensify, printable logbooks (`1yb1z8x`).
- **Explicit WTP:** Not stated. **AI Necessary?** Yes (vision receipt OCR + WhatsApp/SMS instant intake requiring zero app login). **Confidence:** High.
- **Independent Supporting Posts:**
  1. `MishaBuilds` (`2026-11-12`, `r/smallbusiness`, `39` comments): *"QuickBooks and Expensify feel way too bloated when I'm standing in the parking lot with dirty hands—I'm never going to open an app, log in, and pick categories manually."* — [1xum6ll](https://www.reddit.com/r/smallbusiness/comments/1xum6ll/how_do_you_guys_keep_track_of_home_depot_gas/)
  2. `RepresentativeNeck13` (`2026-09-27`, `r/smallbusiness`): Wants lightweight `Client -> Service -> Payment` tracking without bloated ERP/accounting — [1wrdg2b](https://www.reddit.com/r/smallbusiness/comments/1wrdg2b/looking_for_a_simple_client_service_payment/)

### P12. Brittle Legacy Excel VBA Payroll/Invoicing Macros & Multi-Schema CSV Merges
- **Target Customer:** SMB finance/operations staff trapped on inherited Excel workbooks (`r/excel`).
- **Specific Problem:** Core company payroll/invoicing runs on decade-old undocumented VBA macros only one person understands (`1xt5s6o`), or Power Query breaks when incoming vendor files change column names (`1y4947c`) or lock corporate execution (`1xvmujd`).
- **Frequency / Loss:** Weekly/monthly payroll & reporting cycles (`320up/51c` on `1xt5s6o`).
- **Workaround / Attempted Tools:** VBA macros, Power Query, manual copy-paste.
- **Explicit WTP:** Not stated (companies expect Excel/internal tooling). **AI Necessary?** Optional (AI schema-mapping suggestions; core execution must be deterministic Python/SQL). **Confidence:** High.
- **Independent Supporting Posts:**
  1. `irish_burke` (`2026-11-11`, `r/excel`, `320up/51c`): *"payroll at my company still runs through VBA macros I wrote... I became the only person who touches our systems"* — [1xt5s6o](https://www.reddit.com/r/excel/comments/1xt5s6o/confession_payroll_at_my_company_still_runs/)
  2. `Harrison88` (`2026-11-24`, `r/excel`, `46up/15c`): *"I have multiple data sources that need to be cleaned and merged into a single table. Each source has different column names..."* — [1y4947c](https://www.reddit.com/r/excel/comments/1y4947c/power_query_merge_multiple_data_sources_with/)
  3. `LowResolution99` (`2026-11-16`, `r/excel`, `19up/30c`): Built custom VBA duplicate checker for manual team review — [1xxlhji](https://www.reddit.com/r/excel/comments/1xxlhji/did_i_overcomplicate_excel_duplicate_checking_by/)

### P13. Non-Technical SMBs / Teams Forced Into Local Privacy-First RAG Without DevOps Expertise
- **Target Customer:** Healthcare clinics, legal teams, and SMBs that cannot send sensitive internal docs to SaaS clouds (`1xttqet`, `1xpw1pq`).
- **Specific Problem:** Companies demand fully local document Q&A chatbots over private internal docs, dumping hardware/vector/chunking/eval decisions on inexperienced staff/interns.
- **Frequency / Loss:** Increasing adoption blocker (`1xttqet`, `26up/41c`).
- **Workaround / Attempted Tools:** Ollama + RAGFlow + local vector DBs; Relational DB + FTS/SQL hybrids (`1xpw1pq`).
- **Explicit WTP:** Not stated. **AI Necessary?** Yes. **Confidence:** High (though monetizing local single-binary tools is hard vs services/team licenses).
- **Independent Supporting Posts:**
  1. `Clear-Ad6193` (`2026-11-11`, `r/Rag`, `26up/41c`): *"My company wants a chatbot that can answer staff questions from their internal documents... everyone else is from a non-technical, medical background"* — [1xttqet](https://www.reddit.com/r/Rag/comments/1xttqet/fresher_intern_asked_to_build_a_fully_local_rag/)
  2. `Maleficent_Mess6445` (`2026-11-07`, `r/Rag`): *"managing synchronization, and paying for dedicated high-RAM servers to get a marginal lift in relevance is often a waste of capital for standard internal tools."* — [1xpw1pq](https://www.reddit.com/r/Rag/comments/1xpw1pq/the_vector_db_is_an_overkill_for_almost_all_rag/)

### P14. India Credit Card Users Losing Cashback/Milestone Value to Opaque Caps & MCC Exclusions
- **Target Customer:** Multi-card Indian urban consumers (`r/CreditCardsIndia`).
- **Specific Problem:** Monthly cashback caps, sudden MCC exclusions (e.g., jewellery surcharge paid expecting 1% cashback that returned 0%), disappearing partner points (`AU x CheQ`), and statement cashback reconciliation mismatches (`HSBC Live+`).
- **Frequency / Loss:** Monthly statement cycles (`₹1,000+` fees, missed rewards, `1%` surcharges).
- **Workaround / Attempted Tools:** Manual spreadsheets, SaveSage, CheQ, CardInsider.
- **Remaining Dissatisfaction:** `1y84lwl` notes SaveSage cap tracking arrived late; `1y9utd2` reports CheQ points disappearing; `1y9t4xk` can't reconcile HSBC cashback math.
- **Explicit WTP:** Very weak/skeptical (sarcastic criticism of paid `SaveSage` subscription in `1y84lwl`; preference for free/offline `1y75tgw`). **AI Necessary?** Minimal (rule engine + deterministic statement parser). **Confidence:** High on problem, **Low on commercial monetization**.
- **Independent Supporting Posts:**
  1. `KnowledgeIsBlessing` (`2026-11-30`, `r/CreditCardsIndia`): *"Paid 1% extra as credit card charge thinking will get 1% cashback from SBI... realised SBI CASHBACK doesn't give cashback for jewellery purchase."* — [1y8wxf5](https://www.reddit.com/r/CreditCardsIndia/comments/1y8wxf5/paid_1_extra_as_credit_card_charge_thinking_will/)
  2. `risingstar612` (`2026-12-01`, `r/CreditCardsIndia`): *"every month when I try to reconcile the cashback it never matches."* — [1y9t4xk](https://www.reddit.com/r/CreditCardsIndia/comments/1y9t4xk/hsbc_credit_card_is_the_15_cashback_on_all/)
  3. `Electronic-Door-9976` (`2026-11-29`, `r/CreditCardsIndia`, `189up/43c`): Critique of `SaveSage` subscription vs delayed cap counting — [1y84lwl](https://www.reddit.com/r/CreditCardsIndia/comments/1y84lwl/savesage_saved_me_money_before_i_even_subscribed/)
  4. `Prithaa490` (`2026-12-01`, `r/CreditCardsIndia`): `AU Bank x CheQ` `4,700` points disappeared — [1y9utd2](https://www.reddit.com/r/CreditCardsIndia/comments/1y9utd2/au_bank_x_cheq_credit_card_4700_cheq_points/)

### P15. Unverified Cloud AI Privacy / Silent Training Opt-Ins & False "Distillation" Flagging
- **Target Customer:** Software teams and startups building on OpenAI/Gemini/Anthropic APIs.
- **Specific Problem:** Frontier providers silently flip data-sharing/training behavior (`HN 50352757`, `HN 50363461`) or falsely accuse legitimate API workloads of distillation with zero audit transparency (`HN 50630809`).
- **Frequency / Loss:** Company-wide IP exposure / risk of API suspension (`487–738` HN upvotes).
- **Workaround / Attempted Tools:** Local models (`r/LocalLLaMA`), zero-retention enterprise tiers.
- **Explicit WTP:** Companies pay for ZDR/local hosting (`536up`). **AI Necessary?** No (local proxy/audit logging/PII redaction). **Confidence:** High.
- **Independent Supporting Posts:**
  1. `user052919` (`2026-11-03`, `Hacker News`, `536up/163c`) — [50352757](https://news.ycombinator.com/item?id=50352757)
  2. `jameslk` (`2026-11-04`, `Hacker News`, `738up/202c`) — [50363461](https://news.ycombinator.com/item?id=50363461)
  3. `weli` (`2026-11-24`, `Hacker News`, `487up/365c`): *"Anthropic is accusing me and my company of using their API for distillation. How can I prove..."* — [50630809](https://news.ycombinator.com/item?id=50630809)

### P16. Cloud Backup Corruption Surprises, Immutability Billing Traps & Self-Hosted Upload/Sync Errors
- **Target Customer:** MSPs, SMB sysadmins (`r/sysadmin`), and self-hosters (`r/selfhosted`).
- **Specific Problem:** S3/Wasabi bucket corruption alerts force full Veeam re-uploads doubling 90-day immutable storage bills (`1y4yme1`); MSP restore mishaps cost jobs (`1y2bkz7`); mobile sync/uploads fail silently (`immich#30756`).
- **Frequency / Loss:** Periodic high-impact incidents (double storage bills for 4 months; job/data loss).
- **Workaround / Attempted Tools:** Veeam SureBackup, manual bucket checks.
- **Explicit WTP:** High in B2B MSPs, low in hobby self-hosting. **AI Necessary?** No. **Confidence:** High.
- **Independent Supporting Posts:**
  1. `Brave_Recognition798` (`2026-11-25`, `r/sysadmin`): *"our bucket may have data corruption and they suggest we re-upload everything from Veeam, ignoring... immutable backup period, this will basically double our bill for four months"* — [1y4yme1](https://www.reddit.com/r/sysadmin/comments/1y4yme1/did_wasabi_just_corrupt_anybody_else_elses_bucket/)
  2. `Apartheid20` (`2026-11-22`, `r/sysadmin`, `889up/342c`): MSP PowerCLI restore mistake — [1y2bkz7](https://www.reddit.com/r/sysadmin/comments/1y2bkz7/powercli_multiple_default_server_mode_just_cost/)
  3. `immich-app/immich` (`GitHub Issues`): iOS `PathNotFoundException` upload failures — [immich#30756](https://github.com/immich-app/immich/issues/30756)

### P17. PKM App Churn, Obsidian Sync Duplicate Corruption & Mixed-Media Capture Overload
- **Target Customer:** Knowledge workers, researchers, writers (`r/PKMS`, `r/ObsidianMD`).
- **Specific Problem:** Users cycle through 6+ apps over years (`1x6fq57`), struggle to combine plaintext notes with scanned PDFs/images (`1y0zl1o`), or suffer Obsidian sync duplicate-note bugs (`1y0vmus`), while cloud AI PKMs (`Mem.ai`, `Khoj Cloud`) are shutting down.
- **Frequency / Loss:** Chronic switching overhead (`18` independent authors in cluster).
- **Workaround / Attempted Tools:** Obsidian + Sync, Notion, Reflect (`$10/mo`), Reor, Smart Connections (`$30/mo`).
- **Explicit WTP:** Proven weak (Mem.ai & Khoj Cloud sunsetting; Notion free-tier refugees `1y8nkrk`; explicit *"NO AI"* sentiment in `1y0ttnc` and `1w41j89`). **AI Necessary?** Mixed / actively resisted by many Obsidian users. **Confidence:** High (and confirms **low commercial attractiveness**).
- **Independent Supporting Posts:**
  1. `Local_Chapter9` (`2026-10-15`, `r/PKMS`): *"Evernote -> Bear -> Roam -> Obsidian -> Tana -> Notion... officially done with proprietary databases."* — [1x6fq57](https://www.reddit.com/r/PKMS/comments/1x6fq57/evernote_bear_roam_obsidian_tana_notion_after_a/)
  2. `Dweebsmcbeebs` (`2026-11-20`, `r/ObsidianMD`): *"Obsidian generates duplicate notes when typing... makes 2-3 copies that usually don't have the data that i just put in"* — [1y0vmus](https://www.reddit.com/r/ObsidianMD/comments/1y0vmus/help_obsidian_generates_duplicate_notes_when/)
  3. `al78sp` (`2026-11-20`, `r/PKMS`): Mixed text + doctor prescription PDFs + Excel notes — [1y0zl1o](https://www.reddit.com/r/PKMS/comments/1y0zl1o/help_choosing_a_notes_app/)

### P18. Fragile Multi-Zap / Spreadsheet Ops & Manual Wire Payouts Breaking Monthly
- **Target Customer:** Small SaaS/ops teams and multi-contractor studios (`r/smallbusiness`, `r/automation`, `r/replit`).
- **Specific Problem:** Replacing manual bank wire portals (`30` contractor wires/month, `3` bounced in `1xtud3j`) and stitching forms/emails/LinkedIn leads without fragile Zapier setups (`1y84kdw`).
- **Frequency / Loss:** Weekly/monthly ops drag.
- **Explicit WTP:** Not stated. **AI Necessary?** Mostly **No** (reliable workflow/API code + idempotency). **Confidence:** High.
- **Independent Supporting Posts:**
  1. `Striking-Debt8898` (`2026-11-11`, `r/smallbusiness`, from stored DB): 3 of 30 manual international contractor bank wires bounced — [1xtud3j](https://reddit.com/r/smallbusiness/comments/1xtud3j/3_of_30_manual_wire_transfers_to_international/)
  2. `LittleMissTampuhin` (`2026-11-29`, `r/automation`): Startup leads split across forms/emails/LinkedIn/referrals — [1y84kdw](https://reddit.com/r/automation/comments/1y84kdw/how_do_you_balance_modular_workflows_and/)

### P19. B2B SaaS Teams Blocked From Enterprise Deals by Custom ERP / NetSuite Webhook Requests
- **Target Customer:** Small B2B SaaS engineering teams (`$860k ARR` in `1whf7cw`; `1y7o49l`).
- **Specific Problem:** Larger customers demand custom NetSuite sync, custom webhook formats, or MCP integrations before signing, threatening to derail the core SaaS product roadmap.
- **Frequency / Loss:** Per enterprise deal negotiation.
- **Workaround / Attempted Tools:** Building ad-hoc integration sidecars (`1y7o49l`), Zapier/webhook hacks (`1whf7cw`).
- **Explicit WTP:** High implied deal value (unblocking enterprise ACV). **AI Necessary?** Optional (AI schema-mapping helper; deterministic sidecar runtime). **Confidence:** Medium (`2` explicit posts).
- **Independent Supporting Posts:**
  1. `r/SaaS` (`2026-11-28`, from stored leads): *"A bigger customer is ready to sign, but they need the product to sync with their NetSuite setup, or send webhooks in a format their middleware already..."* — [1y7o49l](https://reddit.com/r/SaaS/comments/1y7o49l/the_integration_sidecar_pattern/)
  2. `r/nocode` (`2026-09-15`): `$860k ARR` 3-person SaaS getting customer requests for MCP/API integrations — [1whf7cw](https://reddit.com/r/nocode/comments/1whf7cw/how_to_create_your_apps_mcp_with_no_code/)

### P20. Algorithmic Trading Look-Ahead Bias & Live Execution Discrepancies
- **Target Customer:** Retail/independent algo traders (`r/algotrading`).
- **Specific Problem:** Backtests show strong simulated returns, only to collapse live from accidental look-ahead bias (`1y5bxjr`), order-book fill assumptions, or multi-strategy portfolio conflicts (`1y5w6ft`).
- **Frequency / Loss:** Capital loss + wasted weeks/months of backtesting.
- **Workaround / Attempted Tools:** Custom Rust/Python audit rewrites, paper trading.
- **Explicit WTP:** Not stated (hobby/DIY-heavy audience). **AI Necessary?** No (deterministic simulation invariants; note `r/algotrading` users prefer writing their own code and distrust third-party black boxes). **Confidence:** High on problem, **Low on SaaS buyer fit**.
- **Independent Supporting Posts:**
  1. `Fearless-Celery3392` (`2026-11-25`, `r/algotrading`): *"caught look-ahead bias in my rust L2 sim after days of tuning. starting..."* — [1y5bxjr](https://www.reddit.com/r/algotrading/comments/1y5bxjr/caught_lookahead_bias_in_my_rust_l2_sim_after/)
  2. `aitorp6` (`2026-11-16`, `r/algotrading`, `54up/91c`): *"the moment you deploy it live, edge cases start popping up that you never accounted for"* — [1xxmikx](https://www.reddit.com/r/algotrading/comments/1xxmikx/nobody_talks_enough_about_how_hard_it_is_to/)
  3. `Mtoodles33` (`2026-11-28`, `r/algotrading`, `5up/49c`) — [1y7b6ux](https://www.reddit.com/r/algotrading/comments/1y7b6ux/do_algorithms_actually_perform_similarly_to/)

---

## 3. Consolidated Cross-Community Clusters (Phase 5)

| Underlying Workflow / Root Cause | Communities Spanned | Verified Independent Signal Strength |
|---|---|---|
| **Unverified AI Document Parsing & Numeric Hallucination** (`P1, P2, P10, P13`) | `r/Rag`, `r/LocalLLaMA`, `r/Accounting`, `GitHub Issues` | High (`90` authors naming PDF/table/citation terms; `6` deep multi-signal posts + OSS issues) |
| **Pre-PR AI Agent Code Diff Overload vs. Noisy Cloud Bots** (`P3, P15`) | `r/ExperiencedDevs`, `r/ClaudeAI`, `Hacker News` | High discussion intensity (`147c`, `163c`, `536up`) on trust, noise & IP leakage |
| **Ledger Sync Fragility, Missing Docs & Thermal Receipts** (`P4, P5, P11`) | `r/bookkeeping`, `r/smallbusiness`, `r/Accounting`, `GitHub Issues` | High (`10+` distinct SMB/bookkeeper operators + `actual` OSS bugs) |
| **Shopify Post-Stocky & Platform Lockout Blind Spots** (`P6, P7, P8`) | `r/Shopify`, `r/smallbusiness`, `Hacker News` | High (`13` multi-signal posts; Stocky discontinuation verified Nov 2026) |
| **Small-Spend 3PL & Supplier Spreadsheet Audits** (`P9, P12`) | `r/smallbusiness`, `r/excel`, `r/bookkeeping` | Mixed (`r/excel` strong DIY VBA pain; `r/smallbusiness` 3PL audit has founder-research risk) |
| **PKM Sync Friction & Consumer CC Optimization** (`P14, P17`) | `r/ObsidianMD`, `r/PKMS`, `r/CreditCardsIndia` | High complaint volume, **poor monetization** (Mem/Khoj shutting down; Indian CC free-app expectations) |

---

## 4. Competitor & Gap Verification Summary (Phase 6)

| Problem Area | Verified Competitors & Pricing | Documented Gaps Leaving Room for Differentiation |
|---|---|---|
| **RAG Table Extraction & Citation Verification** | **Docling** (Apache 2.0, heavy Python/PyTorch/GPU, no built-in claim verifier); **LlamaParse** (10k free, `$50–$500/mo`, 500p / 100MB limit, **silently drops >64KB/page text**, `cite_sources` off by default); **RagFlow** (Docker/MinerU heavy, table/chunk bugs `#16060`, `#17173`); **Vectara** (closed-box SaaS). | Parsers convert docs to Markdown, **none deterministically cross-verify every extracted monetary/numeric claim in an LLM summary against exact PDF coordinates & table arithmetic** in a lightweight drop-in API/UI. |
| **AI Code Review / Agent Diff Verification** | **CodeRabbit** (`$24–$72+/dev/mo`, usage add-ons); **Greptile** (`$1/credit`); **Graphite** (stacked-PR suite lock-in); **Qodo** (no free tier); **Copilot** (`$10/mo+`, shallower review). | Cloud post-PR bots spam low-signal lint/style comments, miss repo-wide runtime test failures, and force proprietary code onto cloud servers unless paying enterprise tiers. **Local pre-commit/pre-PR behavioral diff verification** is underserved. |
| **Shopify Post-Stocky PO & Backup Sync** | **Shopify Native Admin** (free, lacks velocity reorder points & supplier lead-time planning); **Prediko** (GMV-scaled pricing); **Katana / Cin7** (ERP pricing); **IFH / Stockroom** (`$0–$25+/mo`). | Supplier records didn't auto-migrate out of Stocky (`Nov 2026`), and native Shopify lacks an external **flag-resilient order/customer backup mirror** + simple supplier PO bridge. |
| **Bookkeeping Doc Chase & Pre-Ledger Sync** | **Content Snare** (`$35–$215/mo`, active-request caps, Zapier-only QBO); **TaxDome** (`$1,500/yr`, steep curve); **Karbon** (`$59–$89/user/mo`); **Financial Cents** (`$19–$89/user/mo`, 5-seat monthly min); **Keeper** (`~$200/mo` QBO/Xero only). | Existing tools are either full practice suites (`$60–$200/mo`) or bloat mobile workflows for tradespeople; lightweight **SMS/WhatsApp zero-login doc/receipt capture + pre-QBO duplicate check** sits below `$200/mo`. |
| **3PL / Freight Invoice Auditing** | **Loop** (enterprise custom quotes, `$50k–$100k+/mo` freight spend threshold, focused on transportation vs 3PL warehouse pick/pack/box); **Cass / nVision** (BPO minimums); **Cloudsquid** (early inbox extraction). | Sub-`$10k/mo` Shopify merchants get priced out of Loop (`2–5%` recovery doesn't cover enterprise contracts). |
| **AI PKM / Second Brain** | **Obsidian Smart Connections** (free core / `$30/mo` Pro); **Obsidian Copilot** (BYOK free / `$14.99/mo`); **Reflect** (`$10/mo` + OpenAI key); **Reor** (free local); **Mem.ai** (**shutting down Jan 15, 2027**); **Khoj Cloud** (**sunset Apr 15, 2026**). | Two prominent AI PKM SaaS products shut down/sunset cloud in 2026 — proving weak sustainable willingness to pay. |
| **India Credit Card Optimizer** | **SaveSage**, **CheQ** (`1%` devalued Chips + loan cross-sell), **CardInsider** (content/lead gen). | RBI/MDR limits squeeze fintech unit economics; Indian retail users push back hard against SaaS subscriptions (`1y84lwl`). |

---

## 5. Opportunity Evaluation (Phase 7 — Scored Out of 100)

*Rubric weights: Severity (15) + Recurrence (15) + Evidence (15) + Solution Gap (15) + Personal Use (10) + AI Learning (10) + MVP Feasibility (10) + Customer Access (5) + Monetization (5) = 100.*

| Rank | Opportunity | Sev (15) | Rec (15) | Evd (15) | Gap (15) | Use (10) | AI (10) | MVP (10) | Acc (5) | Mon (5) | **Total** | Verdict |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **1** | **TraceVerify:** Deterministic Citation & Numeric Verifier for Financial/Contract RAG | 13 | 12 | 12 | 12 | 7 | 10 | 8 | 3 | 4 | **81** | **GO** |
| **2** | **SessionGuard:** Local Pre-PR AI Agent Diff & Invariant Verifier | 12 | 14 | 10 | 11 | 10 | 9 | 8 | 3 | 2 | **79** | **GO** |
| **3** | **StockGuard:** Post-Stocky Shopify PO + Account-Flag Order Backup | 12 | 12 | 11 | 9 | 5 | 5 | 8 | 4 | 4 | **70** | **LIMITED GO** |
| **4** | **CloseChase:** Zero-Login Receipt/Doc Chase & QBO Pre-Sync Guard *(Provisional)* | 12 | 13 | 11 | 8 | 5 | 6 | 7 | 3 | 4 | **69** | **LIMITED GO** |
| **5** | **ParcelAudit:** Small-Merchant 3PL Invoice Rate-Card Auditor *(Provisional)* | 11 | 10 | 7 | 11 | 4 | 7 | 8 | 3 | 4 | **65** | **LIMITED GO** |
| — | **India CC Cap/Optimizer SaaS** | 8 | 11 | 11 | 6 | 6 | 5 | 6 | 3 | 1 | **57** | **NO GO** |
| — | **Cloud AI PKM / Second Brain** | 7 | 10 | 10 | 4 | 7 | 7 | 7 | 3 | 1 | **56** | **NO GO** |
| — | **Generic Local PDF-to-RAG Wrapper** | 9 | 10 | 9 | 3 | 6 | 6 | 9 | 2 | 1 | **55** | **NO GO** |

---

## 6. Top 5 Differentiated Product Opportunities — Deep Dive (Deliverables 5–9)

### 1. TraceVerify — Deterministic Numerical & Citation Verifier for Document RAG (`81/100` — **GO**)
- **Differentiation:** Does *not* compete with Docling/LlamaParse on raw OCR. Sits **after parsing and LLM generation** as a deterministic verification gate + side-by-side provenance inspector.
- **Recommended MVP (3–4 weeks solo):**
  - **Backend (Python FastAPI + Node/TS SDK or REST API):** Upload PDF + generated LLM summary/JSON (or run retrieval over `PyMuPDF` / `pdfplumber` word-bounding-box extraction + `BM25` + embeddings hybrid).
  - **Deterministic Verification Pass:** Extracts every number, currency, date, and percentage in the LLM response; checks exact/normalized appearance inside cited PDF page coordinates/table cells; flags silent truncation (`>64KB`), ungrounded claims, and column/sum mismatches (`row totals != table total`) with clickable PDF bounding-box highlights in a React viewer.
- **AI Concepts Required:** Hybrid retrieval (`BM25 + dense embeddings + Reciprocal Rank Fusion`), LLM structured outputs (`JSON schema`), claim decomposition, span-grounding / NLI verification scoring, and automated RAG evaluation harnesses (precision/groundedness regression tests).
- **Estimated Infra & API Requirements:** Python FastAPI + `PyMuPDF`/`pdfplumber`, PostgreSQL (`pgvector` optional or SQLite FTS5 for MVP), React + `PDF.js`, BYOK OpenAI/Anthropic/local Ollama (~`$10–$25/mo` baseline VPS/Postgres hosting for multi-tenant SaaS).
- **Major Blockers (Technical / Legal / Data):** Scanned non-OCR image PDFs still need OCR (`Docling`/`Tesseract`); financial/legal buyers require strict data-retention policies (zero LLM training retention / local mode) and clear disclaimers ("verification aid, not legal/CPA audit sign-off").

### 2. SessionGuard — Local Pre-PR AI Agent Diff & Invariant Verifier (`79/100` — **GO**)
- **Differentiation:** Built **specifically for pre-commit / pre-PR local agent sessions** (`Claude Code`, `Cursor`, `Codex`) rather than noisy cloud PR comments. Suppresses all formatting/style remarks and pairs deterministic checks with targeted AI intent verification.
- **Recommended MVP (2–3 weeks solo):**
  - Local CLI + lightweight React/local web UI reading `git diff` + optional user prompt/goal.
  - **Stage 1 (Zero-LLM deterministic checks):** Runs project typecheck/test suite, inspects AST/diff invariants (silently deleted tests/assertions, `catch` blocks swallowing errors, raw-body/auth middleware order changes, unawaited promises, hardcoded secrets).
  - **Stage 2 (Scoped LLM Review via BYOK or Ollama):** Receives *only* the behavioral diff hunks + failing invariant context + intended task prompt, outputting ≤3 high-severity findings grouped by file risk.
- **AI Concepts Required:** Context budgeting / AST-guided repo chunking, prompt-to-diff alignment checking, structured tool outputs, hallucination suppression (must cite exact `file:line` present in diff), and false-positive evaluation benchmarks.
- **Estimated Infra & API Requirements:** TypeScript CLI (`npm` package) + optional Python AST analyzer; `$0` server cost if local BYOK/Ollama; optional `$5–$15/mo` auth/policy server if selling team rules later.
- **Major Blockers:** Monetizing solo developer tools is notoriously hard (low willingness to pay for CLI tools unless packaged as B2B team policy/CI compliance). Huge portfolio/career-switch leverage (`15–24 LPA` product engineering).

### 3. StockGuard — Shopify Post-Stocky PO + Account-Flag Order Backup (`70/100` — **LIMITED GO**)
- **Differentiation:** Combines urgent post-Stocky merchant migration (PO generation + low-stock velocity alerts + supplier lead times) with an **external read-only order/customer mirror** so a Shopify risk flag never blinds fulfillment (`1xw24p6`).
- **Recommended MVP (3 weeks):** Node/TS + Postgres Shopify OAuth App ingesting webhooks (`orders/create`, `orders/updated`, `inventory_levels/update`) idempotently (reusing your `stripe-webhook-reliability` architecture), exporting CSV/PO PDFs, plus optional AI parser for vendor PDF pro-forma invoices.
- **AI Concepts Required:** Minimal (optional structured extraction from messy supplier quote/invoice emails into PO line items).
- **Infra & Blockers:** Shopify App Store approval, GDPR customer-data webhooks (`customers/redact`), and direct competition from existing `$0–$25/mo` lightweight PO apps (`Stockroom`, `IFH`).

### 4. CloseChase — Zero-Login Receipt/Doc Chase & QBO Pre-Sync Guard (`69/100` — **LIMITED GO [PROVISIONAL]**)
- **Differentiation:** Eliminates mobile app friction for field contractors (`WhatsApp/SMS` snap receipt -> extracted & categorized) + pre-screens bank/invoice feeds for duplicates before QuickBooks writes.
- **Recommended MVP:** Email/WhatsApp webhook -> Vision/OCR extraction -> deterministic integer-cent duplicate/deposit checker -> clean CSV/QBO review queue.
- **AI Concepts Required:** Multimodal Vision OCR -> strict JSON schema extraction + confidence gating (low-confidence receipts routed to human confirm).
- **Infra & Blockers:** Meta WhatsApp Business / Twilio compliance, Intuit QuickBooks Developer OAuth security audit (strict), and crowded incumbents (`Keeper`, `Content Snare`, `Expensify`).

### 5. ParcelAudit — Small-Merchant 3PL Invoice Rate-Card Auditor (`65/100` — **LIMITED GO [PROVISIONAL]**)
- **Differentiation:** Self-serve fixed `$29–$79/mo` tier for sub-`$10k/mo` 3PL shippers locked out of enterprise `Loop` contracts.
- **Recommended MVP:** Upload 3PL PDF rate card (AI parses pick/pack/zone fee rules into reviewable JSON) -> upload monthly 400-row CSV/PDF bill -> deterministic Python audit flags duplicate tracking IDs and overcharges.
- **Major Blocker:** Evidence came heavily from founder-research-style posts (`novarix_`, `SilentFrostBorn`). **Do not build** until 5 real Shopify merchants confirm they have 3PL bills and rate cards ready to test.

---

## 7. Ideas Explicitly Recommended NOT to Build (`NO GO`)

1. **AI Personal Knowledge Management / Second-Brain SaaS (`56/100` — `NO GO`):** Both `Mem.ai` (shutting down Jan 2027) and `Khoj Cloud` (sunset Apr 2026) struggled commercially in 2026, free/BYOK Obsidian plugins (`Smart Connections`, `Copilot`, `Reor`) absorb hobbyist demand, and vocal `r/ObsidianMD`/`r/PKMS` users actively reject AI bloat (`1y0ttnc`, `1w41j89`).
2. **Consumer India Credit Card Optimizer / Reward Tracker App (`57/100` — `NO GO` Commercial):** Genuine pain (`r/CreditCardsIndia`), but poor SaaS monetization (Indian users criticize paid subscriptions like `SaveSage` in `1y84lwl`), fragile SMS/statement scraping, and RBI constraints force incumbents into lending cross-sells.
3. **Generic Local PDF-to-RAG Chatbot Wrapper (`55/100` — `NO GO`):** IBM's Apache 2.0 `Granite Docling V2`, `LlamaParse` (`10k` free credits), `RagFlow`, and local desktop apps (`Langolier`) make generic chat-with-PDF completely commoditized.
4. **Enterprise Backup Orchestration / Algo Execution Bots:** `Veeam SureBackup` + S3 Object Lock already own enterprise VM verification, while retail algo trading SaaS carries high legal/financial liability and DIY resistance.

---

## 8. Final Strategic Recommendation (Given Your Background & Goals)

1. **Primary Build Recommendation — `OPP-1: TraceVerify` (`81/100` — `GO`):**
   - **Why #1 overall:** Hits a verified gap left open by `Docling` / `LlamaParse` / `RagFlow` (numerical & citation verification), builds **exactly the applied AI engineering portfolio skills (`hybrid retrieval, structured JSON, grounding verification, evals`) appearing in `29%` (`llm`) and `8%` (`rag`) of hiring demand**, fits your **TypeScript + Python + Postgres** strengths natively, and works both as a standalone developer API/tool and as proof-of-work for `15–24 LPA` product engineering roles.
2. **Strong Secondary / Personal-Leverage Build — `OPP-2: SessionGuard` (`79/100` — `GO`):**
   - **Why #2:** Highest day-1 personal usefulness (`10/10`) while coding daily with AI agents, zero cloud hosting cost in CLI/BYOK mode, strong Hacker News / `ExperiencedDevs` shareability — just don't rely on it for near-term monthly SaaS revenue without B2B team workflows.
3. **Rule Before Writing Code for `OPP-3`/`OPP-4`/`OPP-5` (`LIMITED GO`):**
   - Validate with **5 real operators** (or 5 Shopify/bookkeeping partners from your agency shortlist) before building `StockGuard`, `CloseChase`, or `ParcelAudit`.
