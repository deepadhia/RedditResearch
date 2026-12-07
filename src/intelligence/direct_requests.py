"""Recent technical hiring requests, independent of side-business playbooks."""
import time
import sqlite3
import re

from src.intelligence.prospecting_engine import assess_buyer_signal
from src.pipeline.filter_heuristic import HeuristicFilter


def get_direct_requests(conn: sqlite3.Connection, days: int = 30, limit: int = 25):
    cutoff = int(time.time()) - days * 86400
    posts = conn.execute("""
        SELECT reddit_post_id, subreddit, author, title, body, created_utc
        FROM raw_posts
        WHERE created_utc >= ? AND is_ghost = 0
          AND author NOT IN ('[deleted]', 'AutoModerator', 'reddit', '')
          AND body NOT IN ('[removed]', '[deleted]', '')
          AND length(trim(body)) >= 40
          AND (title LIKE '%Hiring%' OR title LIKE '%seeking%'
               OR title LIKE '%looking for%' OR title LIKE '%need%')
        ORDER BY created_utc DESC
        LIMIT 10000
    """, (cutoff,)).fetchall()
    noise_filter = HeuristicFilter()
    results = []
    seen = set()
    for row in posts:
        post = dict(row)
        identity = (post['author'].casefold(), post['title'].casefold().strip())
        if identity in seen:
            continue
        if noise_filter.is_vendor_noise(post['title'], post['body'])[0]:
            continue
        signal = assess_buyer_signal(post['title'], post['body'])
        if not signal or signal['signal_type'] != 'DIRECT_REQUEST':
            continue
        seen.add(identity)
        post.pop('body')
        post.update(signal)
        opening = f"{post['title']}\n{row['body'][:500]}"
        post['request_type'] = ('FULL_TIME_ROLE' if re.search(r'\b(?:full.time|permanent|salary)\b', opening, re.I)
                                else 'CONTRACT_OR_PROJECT' if re.search(r'\b(?:contract|freelance|part.time|project|sprint|hourly)\b', opening, re.I)
                                else 'TERMS_UNCLEAR')
        post['terms_flag'] = 'CHECK_EQUITY_OR_PROFIT_SHARE' if re.search(r'\b(?:equity|profit.share)\b', opening, re.I) else None
        post['location_flag'] = 'CHECK_LOCATION' if re.search(
            r'\b(?:us|usa|europe|australia)\s+(?:only|preferred)|\b(?:onsite|on.site|hybrid)\b|'
            r'\bmust be (?:in|located)|\bremote[, ]+\s*(?:us|usa|canada|europe)\b',
            opening, re.I) else None
        post['core_stack_match'] = bool(re.search(
            r'\b(?:node(?:\.js)?|typescript|react|python|fastapi|django|flask|postgres|sql|stripe|webhook|shopify|n8n)\b',
            opening, re.I))
        results.append(post)
    results.sort(key=lambda p: (
        p['request_type'] == 'CONTRACT_OR_PROJECT',
        p['core_stack_match'],
        not p['location_flag'],
        not p['terms_flag'],
        p['created_utc'],
    ), reverse=True)
    return results[:limit]
