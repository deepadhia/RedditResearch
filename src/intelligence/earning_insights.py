"""Earning insights: what people are actually paid for, and which kinds of paid work are growing.

Three parts, all from stored posts:
  1. Earning reports: first-person money figures ("we charged $X", "$X MRR", "landed 70 LPA"), split into service,
     product, job and other. Reddit is full of agency marketing dressed as income stories ("How I'd make my first $10K
     selling X", "I sold 12 chatbots for $5,000 each"); those are detected and listed separately, never counted.
  2. Rising demand: how often each kind of paid work is mentioned in hiring / problem / HN posts in the last 30 days
     against the 90 days before (per 1,000 posts, so a bigger ingest does not look like growth).
  3. Niche checks with counts and links: AI-built app rescue, AI evaluation gigs.
Self-reported numbers are unverified and small samples are labelled; this is a prompt for what to test, not proof.
"""
from __future__ import annotations

import re
import statistics
import time
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional

from src.intelligence.lead_scoring import _PROMO_OPENING, _SEEKER, _SELLER, HIRING_SUBS, LIVE_POST_SQL_CLAUSE
from src.intelligence.problem_leads import _CONTENT_BODY, _CONTENT_TITLE, PROBLEM_SUBS
from src.storage.lead_tracking import post_link


def is_supply(title: str, body: str) -> bool:
    """A post by someone selling work, looking for work, promoting or writing content: supply, not demand.
    The first version of this report counted "[For Hire] ... Shopify" ads as Shopify demand."""
    head = f"{title}\n{(body or '')[:500]}".replace("’", "'")
    return bool(_SELLER.search(head) or _SEEKER.search(title) or _PROMO_OPENING.search(head)
                or _CONTENT_TITLE.search(title) or _CONTENT_BODY.search((body or "")[:600]))

_MONEY = r"(\$\s?\d[\d,.]*(?:\s?[kKmM](?![a-zA-Z]))?|₹\s?\d[\d,.]*\s?(?:k|lakhs?|l|lpa|cr)?|\d[\d,.]*\s?(?:usd|dollars|inr|lakhs?|lpa))"
# words between "I made" and the figure that mean it is not the poster's income ("raised $1M", "people here post $10k MRR")
_NOT_MINE = r"(?:(?!\b(?:raised|raise|funding|valuation|valued|investors?|people|others|they|he|she|someone|everyone|founders|guys|competitors?)\b)[^.\n])"
EARN = re.compile(
    r"\b(?:i|we)\s+(?:(?:have\s+|'ve\s+)?(?:made|make|making|earned|earn|earning|charged|charge|charging|billed|invoiced|closed|landed|sold|"
    r"got\s+paid|get\s+paid|hit|crossed|reached|generated|generating|brought\s+in|pull\s+in|got\s+(?:an?\s+)?offer\s+of))\b" + _NOT_MINE + r"{0,60}?"
    + _MONEY + r"|" + r"\b(?:i|we|my|our)\b" + _NOT_MINE + r"{0,50}?(\$\s?\d[\d,.]*\s?[kK]?)\s*(?:/\s?mo(?:nth)?|per\s+month|a\s+month)?\s*"
    r"(?:mrr|arr|in\s+revenue|retainer|per\s+client|per\s+project)",
    re.I)
# order matters: an MRR figure is product income even when the post also mentions a contractor
KIND = [("product", re.compile(r"\b(?:mrr|arr)\b", re.I)),
        ("job", re.compile(r"\b(?:lpa|ctc|package|salary|offer\s+letter|full[- ]time\s+(?:job|role)|landed\s+(?:a|an|the)\s+\w*\s*(?:job|role|offer))\b", re.I)),
        ("service", re.compile(r"\b(?:clients?|charg\w+|retainer|per\s+project|freelanc\w+|agency|contract\w*|gigs?|invoic\w+|billed)\b", re.I)),
        ("product", re.compile(r"\b(?:saas|subscribers|paying\s+users|customers\s+paying|app\s+store|chrome\s+extension|revenue)\b", re.I))]
# income stories that are really marketing for the poster's agency, course or newsletter
MARKETING = re.compile(
    r"(^\s*how\s+(?:i|we)(?:'d|\s+would)?\b|\bhere'?s\s+how\b|first\s+(?:million|\$?\d+k)|\bget\s+rich\b|\bsteal\s+my\b|\bplaybook\b|"
    r"\bin\s+\d+\s+days\b|^\s*i\s+(?:sold|made|closed)\s+\d+|\bmy\s+agency\b|\bbook\s+a\s+call\b|\bdm\s+me\b|\blink\s+in\s+(?:bio|comments)\b|"
    r"\bnewsletter\b|\bcourse\b)", re.I | re.M)
WORK_TYPES = {
    "AI agents / LLM features": r"\bai\s+agents?\b|\bagentic\b|\bllm\b|\brag\b|\bopenai\s+api\b|\bclaude\s+api\b|\bai\s+features?\b",
    "AI voice / chat bots": r"\bvoice\s+agents?\b|\bai\s+receptionist\b|\bchatbots?\b|\bwhatsapp\s+bot\b",
    "MCP servers / AI tool integrations": r"\bmcp\b|model\s+context\s+protocol",
    "n8n / Zapier / Make automation": r"\bn8n\b|\bzapier\b|\bmake\.com\b|\bworkflow\s+automation\b",
    "AI-built app rescue (Lovable/Replit/Bolt)": r"\b(?:lovable|replit|bolt\.new|vibe[\s-]*cod\w*|cursor)\b",
    "AI evaluation / code review gigs": r"\bai\s+(?:code\s+review|training|evaluation)\b|\brlhf\b|\boutlier\b|\bmercor\b|\bmicro1\b|\bdata\s*annotation\b",
    "Stripe / payments": r"\bstripe\b|\bpayment\s+(?:integration|gateway)\b|\bwebhooks?\b|\brazorpay\b",
    "Shopify / e-commerce dev": r"\bshopify\b|\bwoocommerce\b",
    "Scraping / data extraction": r"\bscrap(?:e|er|ing)\b|\bdata\s+extraction\b|\bpdf\s+(?:parsing|extraction)\b|\bocr\b",
    "Internal tools / dashboards": r"\binternal\s+tools?\b|\bdashboards?\b|\badmin\s+panel\b|\bretool\b",
    "Supabase / Firebase backends": r"\bsupabase\b|\bfirebase\b",
    "Security audits": r"\bsecurity\s+(?:audit|review)\b|\bpen[\s-]*test\w*\b|\bvulnerabilit\w+\b",
    "Chrome extensions": r"\bchrome\s+extensions?\b|\bbrowser\s+extensions?\b",
    "Data engineering / ETL": r"\betl\b|\bdata\s+pipelines?\b|\bdbt\b|\bairflow\b",
}
_WORK_RX = {k: re.compile(v, re.I) for k, v in WORK_TYPES.items()}
_PAID_SIGNAL = re.compile(r"\$\s?\d|₹\s?\d|\bbudget\b|\bpaid\b|\bper\s+hour\b|/hr\b|\blpa\b|\b(?:we|i)(?:'re|\s+am|\s+are)?\s+(?:hiring|paying)\b", re.I)
_RESCUE_NEED = re.compile(r"\b(?:broken|stuck|not\s+working|won'?t\s+deploy|deploy\w*|production|security|auth\w*|supabase|stripe|database|"
                          r"migrat\w+|hire|need\s+(?:a\s+)?(?:dev|developer|help)|paid)\b", re.I)


def _amount_usd(s: str) -> float:
    s = s.lower().replace(",", "").replace(" ", "")
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    v = float(m.group(1)) if m else 0.0
    if s.endswith("k"):
        v *= 1000
    elif s.endswith("m") and "$" in s:
        v *= 1_000_000
    if "cr" in s:
        v *= 10_000_000
    elif "lakh" in s or "lpa" in s or s.endswith("l"):
        v *= 100_000
    if "₹" in s or "inr" in s or "lakh" in s or "lpa" in s or "cr" in s:
        v /= 87.0
    return v


def earning_reports(rows: List[Any]) -> List[Dict[str, Any]]:
    """First-person money figures with kind (service/product/job/other) and a marketing flag."""
    out = []
    by_author: Counter = Counter()
    for r in rows:
        text = f"{r['title']}\n{r['body'] or ''}"[:4000]
        m = EARN.search(text)
        if not m:
            continue
        usd = _amount_usd(m.group(1) or m.group(2) or "")
        if not 100 <= usd <= 5_000_000:
            continue
        ctx = text[max(0, m.start() - 100): m.end() + 80]
        kind = next((k for k, rx in KIND if rx.search(ctx)), "other")
        work = [k for k, rx in _WORK_RX.items() if rx.search(text)]
        out.append({"id": r["reddit_post_id"], "sub": r["subreddit"], "author": (r["author"] or "").lower(), "title": r["title"],
                    "usd": usd, "kind": kind, "work": work, "ctx": re.sub(r"\s+", " ", ctx).strip(), "created": r["created_utc"],
                    "link": post_link(r["permalink"]),
                    "marketing": bool(MARKETING.search(r["title"]) or MARKETING.search(text[:1500]) or _SELLER.search(text[:500])
                                      or re.search(r"\bdrop\s+your\b|\bsell\s+your\b", text[:300], re.I))})
        by_author[(r["author"] or "").lower()] += 1
    # the same title in several subreddits, or one author with many income stories, is a promotion campaign
    titles = Counter((e["author"], re.sub(r"\W+", "", e["title"].lower())[:40]) for e in out)
    for e in out:
        if titles[(e["author"], re.sub(r"\W+", "", e["title"].lower())[:40])] > 1 or by_author[e["author"]] >= 3:
            e["marketing"] = True
    return out


def rising_demand(rows: List[Any], now: int, recent_days: int = 30, base_days: int = 90, min_base_posts: int = 30):
    """Demand posts only (sellers, job seekers, promos and content removed), last `recent_days` vs the `base_days` before.

    Growth is mix-adjusted: each subreddit's earlier rate is applied to its own recent post count, so a subreddit that was
    only ingested recently cannot look like growth. Subreddits with fewer than `min_base_posts` earlier posts are left out
    of the growth figure (their recent mentions still count).
    """
    recent_since, base_since = now - recent_days * 86400, now - (recent_days + base_days) * 86400
    posts = defaultdict(lambda: [0, 0])  # sub -> [recent, base]
    hits = defaultdict(lambda: {"recent": 0, "recent_paid": 0, "examples": [], "by_sub": defaultdict(lambda: [0, 0])})
    for r in rows:
        ts = r["created_utc"] or 0
        if ts < base_since or is_supply(r["title"], r["body"]):
            continue
        recent = ts >= recent_since
        sub = r["subreddit"].lower()
        posts[sub][0 if recent else 1] += 1
        text = f"{r['title']}\n{(r['body'] or '')[:2500]}"
        for k, rx in _WORK_RX.items():
            if rx.search(text):
                h = hits[k]
                h["by_sub"][sub][0 if recent else 1] += 1
                if recent:
                    h["recent"] += 1
                    if _PAID_SIGNAL.search(text):
                        h["recent_paid"] += 1
                        if len(h["examples"]) < 3:
                            h["examples"].append({"title": r["title"], "link": post_link(r["permalink"])})
    n_recent = sum(p[0] for p in posts.values())
    n_base = sum(p[1] for p in posts.values())
    comparable = {s for s, p in posts.items() if p[1] >= min_base_posts and p[0] > 0}
    out = []
    for k, h in hits.items():
        actual = sum(h["by_sub"][s][0] for s in comparable)
        expected = sum(posts[s][0] * h["by_sub"][s][1] / posts[s][1] for s in comparable)
        out.append({"work": k, "recent": h["recent"], "recent_paid": h["recent_paid"], "examples": h["examples"],
                    "recent_rate": 1000 * h["recent"] / n_recent if n_recent else 0.0,
                    "growth": (actual / expected) if expected >= 3 else None})
    out.sort(key=lambda x: -(x["recent_paid"] * (x["growth"] or 1.0)))
    return out, n_recent, n_base


def demand_ids(conn, since_ts: int, now: int) -> set:
    """Posts that are real demand, as judged by the repo's tuned scorers rather than by subreddit: hiring posts that score
    A/B/NEED, operator problems that score PROBLEM/WATCH, and HN company posts (not self-ads or filled roles).
    The first version took every post in these subreddits minus a supply regex, which counted news round-ups,
    open-source shares and agency ads as demand (4,831 "demand" posts in 30 days)."""
    from src.intelligence.job_leads import _FILLED, _SELF_AD
    from src.intelligence.lead_scoring import score_leads
    from src.intelligence.problem_leads import find_problem_leads
    ids = {l["id"] for l in score_leads(conn, since_ts, now_ts=now)}
    ids |= {l["id"] for l in find_problem_leads(conn, since_ts)}
    for pid, title, body in conn.execute("SELECT reddit_post_id, title, body FROM raw_posts WHERE subreddit = 'hn_whoishiring' AND created_utc >= ?",
                                         (since_ts,)):
        if not _SELF_AD.search(body or "") and not _FILLED.search(f"{title} {(body or '')[:300]}"):
            ids.add(pid)
    return ids


def build_report(conn, now: Optional[int] = None) -> str:
    now = now or int(time.time())
    date = time.strftime("%Y-%m-%d", time.localtime(now))
    subs = [s.lower() for s in set(HIRING_SUBS) | set(PROBLEM_SUBS)] + ["hn_whoishiring"]
    ph = ",".join("?" * len(subs))
    demand_rows = conn.execute(
        f"SELECT reddit_post_id, subreddit, author, title, body, created_utc, permalink FROM raw_posts "
        f"WHERE lower(subreddit) IN ({ph}) AND {LIVE_POST_SQL_CLAUSE}", subs).fetchall()
    all_rows = conn.execute(
        f"SELECT reddit_post_id, subreddit, author, title, body, created_utc, permalink FROM raw_posts WHERE {LIVE_POST_SQL_CLAUSE} "
        "AND lower(subreddit) NOT IN ('indiagrowthstocks', 'plumbing', 'hvac', 'contractor')").fetchall()
    reports = earning_reports(all_rows)
    credible = [e for e in reports if not e["marketing"]]
    marketing = [e for e in reports if e["marketing"]]
    accepted = demand_ids(conn, now - 120 * 86400, now)
    demand_rows = [r for r in demand_rows if r["reddit_post_id"] in accepted]
    demand, n_recent, n_base = rising_demand(demand_rows, now)
    # owners of AI-built apps asking about their own app (the offer keywords alone also matched job posts and MSP news)
    rescue = [r for r in demand_rows if (r["created_utc"] or 0) >= now - 60 * 86400 and not MARKETING.search(r["title"])
              and r["subreddit"].lower() in ("vibecoding", "lovable", "replit", "nocode")
              and _RESCUE_NEED.search(f"{r['title']}\n{(r['body'] or '')[:1500]}")]

    usd = lambda v: f"${v:,.0f}"
    out = [f"# Earning insights — {date}", "",
           f"From {len(all_rows):,} stored posts (Reddit + Hacker News hiring threads). Self-reported figures are unverified; "
           "small samples are marked. Use this to choose what to test, then let the scoreboard say what pays.", ""]

    # 1. what is growing
    out += ["## 1. Paid work buyers are asking for", "",
            f"Demand posts only: posts the lead scorers accept as real hiring (A/B/NEED), operators describing a fixable problem "
            f"(PROBLEM/WATCH) and HN company posts; sellers, job seekers, promotions, news and content posts are not counted. Last 30 days: {n_recent:,} demand posts; the 90 days before: {n_base:,}. \"With money\" = recent posts that "
            "also mention a rate, budget or hiring. Growth compares each subreddit with its own earlier rate (n/a when there is too little "
            "earlier data). Ranked by money mentions times growth.", "",
            "| Work | Mentions (30d) | Per 1k demand posts | With money (30d) | Growth vs before | Examples |", "|---|---|---|---|---|---|"]
    for d in demand[:12]:
        g = f"{d['growth']:.1f}x" if d["growth"] else "n/a"
        ex = "; ".join(f"[{e['title'][:45]}]({e['link']})" for e in d["examples"][:2])
        out.append(f"| {d['work']} | {d['recent']} | {d['recent_rate']:.1f} | {d['recent_paid']} | {g} | {ex or '-'} |")
    out.append("")

    # 2. credible earning reports
    out += ["## 2. What people report earning (marketing removed)", ""]
    by_kind = defaultdict(list)
    for e in credible:
        by_kind[e["kind"]].append(e["usd"])
    if by_kind:
        out += ["| Kind | Reports | Median | Range (25th-75th) |", "|---|---|---|---|"]
        for k, vals in sorted(by_kind.items(), key=lambda kv: -len(kv[1])):
            v = sorted(vals)
            note = " (small sample)" if len(v) < 10 else ""
            out.append(f"| {k}{note} | {len(v)} | {usd(statistics.median(v))} | {usd(v[len(v) // 4])}–{usd(v[3 * len(v) // 4])} |")
        out.append("")
    out += ["Most recent credible reports (figures are what the poster said, in USD; MRR, project fees and salaries are mixed, read the quote):", ""]
    for e in sorted(credible, key=lambda e: -e["created"])[:25]:
        out.append(f"- {time.strftime('%Y-%m-%d', time.gmtime(e['created']))} · {e['kind']} · {usd(e['usd'])} · "
                   f"[{e['title'][:80]}]({e['link']}) — “…{e['ctx'][:170]}…”")
    out += ["", f"**Not counted: {len(marketing)} income stories that read as agency/course marketing** (\"how I'd make $10K selling X\", "
            "the same story in several subreddits, or one author with many income posts). Treat their numbers as advertising:", ""]
    for e in sorted(marketing, key=lambda e: -e["created"])[:10]:
        out.append(f"- [{e['title'][:90]}]({e['link']}) (r/{e['sub']})")
    out.append("")

    # 3. niches
    out += ["## 3. Niche checks", "",
            f"**AI-built app rescue** (last 60 days): {len(rescue)} owners in r/vibecoding, r/lovable, r/replit or r/nocode "
            "describing their own app with a deploy, auth, database, payments or security problem. Your backend skills fit this directly; see the `vibe_rescue` offer in config/offers.json.", ""]
    for r in sorted(rescue, key=lambda r: -(r["created_utc"] or 0))[:8]:
        out.append(f"- {time.strftime('%Y-%m-%d', time.gmtime(r['created_utc']))} [{r['title'][:90]}]({post_link(r['permalink'])})")
    ai = next((d for d in demand if d["work"].startswith("AI evaluation")), None)
    if ai:
        out += ["", f"**AI evaluation / code-review gigs:** {ai['recent']} mentions in the last 30 days ({ai['recent_paid']} with a rate or budget). "
                "Fastest cash for a backend developer; the daily queue lists them with a vendor checklist.", ""]

    # 4. so what
    top = [d for d in demand if d["recent_paid"] >= 3][:3]
    out += ["## 4. What to try next", ""]
    for d in top:
        out.append(f"- **{d['work']}**: {d['recent_paid']} demand posts with money in the last 30 days"
                   + (f", {d['growth']:.1f}x its earlier rate" if d["growth"] else "") + ".")
    out += ["- Pick at most one new kind of work per month, add it as an offer in config/offers.json, and judge it by the scoreboard "
            "after about 20 contacts, not by how good it sounds here.", ""]
    return "\n".join(out)
