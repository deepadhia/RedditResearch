import sqlite3

conn = sqlite3.connect('data/reddit_intel.db')
c = conn.cursor()

print('=== Priority Tier Distribution ===')
for row in c.execute('SELECT priority_tier, COUNT(*) FROM opportunities GROUP BY priority_tier ORDER BY priority_tier'):
    print(f'  {row[0]}: {row[1]}')

print('\n=== Competition Level Distribution ===')
for row in c.execute('SELECT competition_level, COUNT(*) FROM opportunities GROUP BY competition_level ORDER BY competition_level'):
    print(f'  {row[0]}: {row[1]}')

print('\n=== Action Distribution ===')
for row in c.execute('SELECT action, COUNT(*) FROM opportunities GROUP BY action ORDER BY action'):
    print(f'  {row[0]}: {row[1]}')

print('\n=== Actions by Priority Tier ===')
for row in c.execute('SELECT priority_tier, action, COUNT(*) FROM opportunities GROUP BY priority_tier, action ORDER BY priority_tier, action'):
    print(f'  {row[0]} | {row[1]}: {row[2]}')

import sys
import codecs
sys.stdout = codecs.getwriter('utf-8')(sys.stdout.detach())

print('\n=== All DM_NOW Leads (Current) ===')
for row in c.execute("""
    SELECT o.priority_tier, p.subreddit, o.id, o.competition_level, o.competition_confidence, o.engagement_velocity, p.num_comments, o.differentiation_angle, p.title 
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.action = 'DM_NOW' 
    ORDER BY o.priority_tier, o.id
"""):
    title = row[8].encode('ascii', errors='replace').decode('ascii')
    print(f'  {row[0]} | {row[1]} | {row[2]} | {row[3]}({row[4]}) | {row[5]:.2f} v/h | {row[6]} comments | diff: {row[7]} | {title[:40]}')

print('\n=== P1 Opportunities Breakdown ===')
for row in c.execute("""
    SELECT o.id, p.subreddit, o.action, o.competition_level, p.num_comments, p.title 
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.priority_tier = 'P1' 
    ORDER BY o.action, o.id
"""):
    title = row[5].encode('ascii', errors='replace').decode('ascii')
    print(f'  {row[0]} | {row[1]} | action: {row[2]} | {row[3]} | {row[4]} comm | {title[:40]}')

print('\n=== P3 Opportunities Breakdown ===')
for row in c.execute("""
    SELECT o.id, p.subreddit, o.action, o.competition_level, o.differentiation_angle, p.title 
    FROM opportunities o
    JOIN raw_posts p ON o.canonical_post_id = p.reddit_post_id
    WHERE o.priority_tier = 'P3' 
    ORDER BY o.action, o.id
"""):
    title = row[5].encode('ascii', errors='replace').decode('ascii')
    print(f'  {row[0]} | {row[1]} | action: {row[2]} | {row[3]} | diff: {row[4]} | {title[:40]}')

conn.close()
