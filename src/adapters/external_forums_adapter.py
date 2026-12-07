"""Multi-source external developer opportunities adapter.

Fetches public unauthenticated JSON feeds from:
1. Discourse job boards (Make.com Hire Help, n8n Community Jobs)
2. Hacker News Seeking Freelancer / Hiring threads (Algolia API)
3. Bounty Radar (funded GitHub issue bounties via bounties.json)

Filters and tags code-capable tasks (Python, Node.js, TypeScript, React, Stripe, REST APIs, Webhooks)
while flagging pure no-code drag-and-drop workflows so developers who don't use n8n aren't flooded.
"""
import re
import json
import hashlib
import logging
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from html import unescape
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

CODE_SKILL_REGEX = re.compile(
    r"\b(python|fastapi|django|flask|node\.?js|nodejs|typescript|javascript|"
    r"react|next\.?js|postgres|postgresql|mysql|mongodb|sql|stripe|"
    r"rest\s+api|webhook|webhooks|graphql|redis|docker|playwright|supabase|auth)\b",
    re.IGNORECASE
)

NOCODE_ONLY_REGEX = re.compile(
    r"\b(n8n|make\.com|integromat|zapier)\b",
    re.IGNORECASE
)

US_ONLY_REGEX = re.compile(
    r"\b(us\s+only|usa\s+only|united\s+states\s+only|us\s+citizens?\s+only|w-?2\s+only)\b",
    re.IGNORECASE
)

COMP_REGEX = re.compile(
    r"\$\s*(\d[\d,]*)(?:\s*[-–to]+\s*\$?\s*(\d[\d,]*))?\s*(/hr|/hour|hr|hour|/mo|/month|month|mo|k)?",
    re.IGNORECASE
)


def _strip_html(text: str) -> str:
    """Convert basic HTML snippets into clean readable text."""
    cleaned = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.I)
    cleaned = re.sub(r"</p>|</li>", "\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return re.sub(r"[ \t]+", " ", unescape(cleaned)).strip()


def _extract_comp_and_tier(text: str) -> Dict[str, Any]:
    """Extract normalized numeric compensation, interval, and rate tier."""
    m = COMP_REGEX.search(text or "")
    if not m:
        return {"min_amount": None, "max_amount": None, "interval": "fixed", "rate_tier": "TIER_UNKNOWN"}

    try:
        low = float(m.group(1).replace(",", ""))
        high = float(m.group(2).replace(",", "")) if m.group(2) else low
    except ValueError:
        return {"min_amount": None, "max_amount": None, "interval": "fixed", "rate_tier": "TIER_UNKNOWN"}

    unit = (m.group(3) or "").lower().lstrip("/")
    if unit == "k":
        low *= 1000.0
        high *= 1000.0
        interval = "yearly" if low >= 20000 else "fixed"
    elif unit in {"hr", "hour"}:
        interval = "hourly"
    elif unit in {"mo", "month"}:
        interval = "monthly"
    else:
        interval = "fixed"

    if interval == "hourly":
        tier = "TIER_A_HIGH_VALUE" if high >= 50 else ("TIER_B_MARKET" if high >= 20 else "TIER_C_LOWBALL")
    elif interval == "monthly":
        tier = "TIER_A_HIGH_VALUE" if high >= 1500 else ("TIER_B_MARKET" if high >= 500 else "TIER_C_LOWBALL")
    elif interval == "yearly":
        tier = "TIER_A_HIGH_VALUE" if high >= 100000 else ("TIER_B_MARKET" if high >= 40000 else "TIER_C_LOWBALL")
    else:
        tier = "TIER_A_HIGH_VALUE" if high >= 800 else ("TIER_B_MARKET" if high >= 150 else "TIER_C_LOWBALL")

    return {"min_amount": low, "max_amount": high, "interval": interval, "rate_tier": tier}


def _http_get_json(url: str, timeout: int = 10) -> Any:
    """Fetch JSON over HTTPS with a standard browser-like User-Agent."""
    req = urllib.request.Request(url, headers={"User-Agent": "RedditIntelBot/1.0 (+local-research)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


class ExternalForumsAdapter:
    """Fetches coding contracts, agency subcontracting, and GitHub bounties outside Reddit."""

    def fetch_discourse_jobs(
        self,
        base_url: str,
        site_name: str,
        category_path: str,
        max_topics: int = 20,
        code_only: bool = False
    ) -> List[Dict[str, Any]]:
        """Fetch active hiring topics from a Discourse category JSON endpoint."""
        url = f"{base_url.rstrip('/')}{category_path}"
        if not url.endswith(".json"):
            url += ".json"

        try:
            listing = _http_get_json(url)
        except Exception as e:
            logger.warning(f"Failed fetching Discourse listing {url}: {e}")
            return []

        topics = listing.get("topic_list", {}).get("topics", [])
        results: List[Dict[str, Any]] = []

        for t in topics:
            if t.get("pinned") or t.get("closed"):
                continue
            title = t.get("title", "").strip()
            if not title or "guideline" in title.lower() or "want to hire an expert?" in title.lower():
                continue

            tid = t.get("id")
            slug = t.get("slug", "topic")
            topic_url = f"{base_url.rstrip('/')}/t/{slug}/{tid}"
            body_text = ""

            try:
                detail = _http_get_json(f"{base_url.rstrip('/')}/t/{tid}.json")
                posts = detail.get("post_stream", {}).get("posts", [])
                if posts:
                    body_text = _strip_html(posts[0].get("cooked", ""))
            except Exception:
                body_text = title

            full_text = f"{title}\n{body_text}"
            if US_ONLY_REGEX.search(full_text):
                continue

            code_skills = sorted(set(s.lower() for s in CODE_SKILL_REGEX.findall(full_text)))
            has_nocode = bool(NOCODE_ONLY_REGEX.search(full_text))
            is_nocode_only = has_nocode and not code_skills

            if code_only and is_nocode_only:
                continue

            # Skip pure freelancer self-promotions
            if re.search(r"^\s*(?:\[for\s*hire\]|looking\s+for\s+(?:projects|clients|work)|available\s+for)", title, re.I):
                continue

            comp = _extract_comp_and_tier(full_text)
            rate_tier = comp["rate_tier"]
            if is_nocode_only:
                rate_tier = "TIER_NOCODE_ONLY"

            skills = code_skills if code_skills else (["nocode_only"] if is_nocode_only else ["api"])
            uid = f"ext_{site_name}_{tid}"
            results.append({
                "id": uid,
                "site": site_name,
                "title": title,
                "company": t.get("last_poster_username") or site_name,
                "location": "Remote",
                "job_url": topic_url,
                "job_url_direct": topic_url,
                "min_amount": comp["min_amount"],
                "max_amount": comp["max_amount"],
                "currency": "USD",
                "interval": comp["interval"],
                "is_remote": 1,
                "description": body_text[:2000],
                "skills_json": json.dumps(skills),
                "rate_tier": rate_tier,
                "emails_json": "[]",
                "posted_at": t.get("created_at")
            })
            if len(results) >= max_topics:
                break

        logger.info(f"Fetched {len(results)} jobs from {site_name} ({url})")
        return results

    def fetch_hn_freelancers(self, max_hits: int = 25) -> List[Dict[str, Any]]:
        """Fetch recent Hacker News 'Who is hiring' / 'Seeking freelancer' comments matching dev stack."""
        queries = [
            "seeking freelancer",
            "freelance remote python node typescript"
        ]
        seen_ids = set()
        results: List[Dict[str, Any]] = []

        for q in queries:
            encoded = urllib.parse.quote(q)
            url = f"https://hn.algolia.com/api/v1/search_by_date?query={encoded}&tags=comment&hitsPerPage=30"
            try:
                data = _http_get_json(url)
            except Exception as e:
                logger.warning(f"Failed fetching HN Algolia ({q}): {e}")
                continue

            for h in data.get("hits", []):
                oid = h.get("objectID")
                if not oid or oid in seen_ids:
                    continue
                seen_ids.add(oid)

                text = _strip_html(h.get("comment_text", ""))
                if len(text) < 60:
                    continue
                # Exclude developer "Seeking work" self-ads; keep hiring employers
                if re.search(r"\b(seeking\s+work|available\s+for\s+hire|years\s+of\s+experience\s+looking)\b", text[:200], re.I) and not re.search(r"\b(hiring|looking\s+for\s+(?:a|an|freelance|contract)|seeking\s+freelancer)\b", text[:250], re.I):
                    continue
                if US_ONLY_REGEX.search(text):
                    continue

                code_skills = sorted(set(s.lower() for s in CODE_SKILL_REGEX.findall(text)))
                if not code_skills:
                    continue

                comp = _extract_comp_and_tier(text)
                first_line = text.splitlines()[0][:110]
                item_url = f"https://news.ycombinator.com/item?id={oid}"
                results.append({
                    "id": f"ext_hn_{oid}",
                    "site": "hackernews",
                    "title": f"HN Contract/Freelance: {first_line}",
                    "company": h.get("author") or "HN Poster",
                    "location": "Remote",
                    "job_url": item_url,
                    "job_url_direct": item_url,
                    "min_amount": comp["min_amount"],
                    "max_amount": comp["max_amount"],
                    "currency": "USD",
                    "interval": comp["interval"],
                    "is_remote": 1,
                    "description": text[:2000],
                    "skills_json": json.dumps(code_skills),
                    "rate_tier": comp["rate_tier"],
                    "emails_json": "[]",
                    "posted_at": h.get("created_at")
                })
                if len(results) >= max_hits:
                    return results

        logger.info(f"Fetched {len(results)} freelance/contract posts from Hacker News")
        return results

    def fetch_bounty_radar(
        self,
        min_usd: float = 50.0,
        max_age_days: int = 21,
        max_competing_prs: int = 1,
        limit: int = 25
    ) -> List[Dict[str, Any]]:
        """Fetch funded GitHub issue bounties from Bounty Radar JSON feed."""
        url = "https://muhib-karim.github.io/bounty-radar/bounties.json"
        try:
            payload = _http_get_json(url)
        except Exception as e:
            logger.warning(f"Failed fetching Bounty Radar ({url}): {e}")
            return []

        bounties = payload.get("bounties", []) if isinstance(payload, dict) else []
        results: List[Dict[str, Any]] = []

        for b in bounties:
            amt = float(b.get("amountUsd") or 0.0)
            age = int(b.get("ageDays") or 0)
            prs = int(b.get("openCompetingPrs") or 0)
            if amt < min_usd or age > max_age_days or prs > max_competing_prs:
                continue

            title = b.get("title", "").strip()
            repo = b.get("repo", "")
            org = b.get("org", "")
            issue_url = b.get("url", "")
            if not issue_url:
                continue

            text = f"{title} {org}/{repo}"
            skills = sorted(set(s.lower() for s in CODE_SKILL_REGEX.findall(text)))
            if not skills:
                skills = ["github_bounty"]

            rate_tier = "TIER_A_HIGH_VALUE" if amt >= 500 else ("TIER_B_MARKET" if amt >= 100 else "TIER_C_LOWBALL")
            uid = f"ext_bounty_{hashlib.md5(issue_url.encode('utf-8')).hexdigest()[:10]}"
            results.append({
                "id": uid,
                "site": "bounty_radar",
                "title": title,
                "company": f"{org}/{repo}",
                "location": "Remote (GitHub Bounty)",
                "job_url": issue_url,
                "job_url_direct": issue_url,
                "min_amount": amt,
                "max_amount": amt,
                "currency": "USD",
                "interval": "fixed",
                "is_remote": 1,
                "description": (
                    f"GitHub Bounty ({b.get('source', 'github')}) | Amount: ${amt:.0f} | "
                    f"Open Competing PRs: {prs} | Escrow: {b.get('escrow', 'verify')} | "
                    f"Repo pushed {b.get('repoPushedDaysAgo')}d ago"
                ),
                "skills_json": json.dumps(skills),
                "rate_tier": rate_tier,
                "emails_json": "[]",
                "posted_at": b.get("first_seen")
            })

        # Sort highest bounty & fewest competing PRs first
        results.sort(key=lambda x: (x["max_amount"] or 0.0), reverse=True)
        sliced = results[:limit]
        logger.info(f"Fetched {len(sliced)} funded GitHub bounties from Bounty Radar")
        return sliced
