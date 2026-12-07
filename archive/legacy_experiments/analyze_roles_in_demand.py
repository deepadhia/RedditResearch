import sqlite3
import json
import collections
import sys

sys.stdout.reconfigure(encoding='utf-8')
conn = sqlite3.connect('data/reddit_intel.db')
c = conn.cursor()

# 1. Job intelligence skills
rows = c.execute('SELECT skills_json, frameworks_json, database_json, cloud_json FROM job_intelligence').fetchall()
skills_counter = collections.Counter()
for r in rows:
    for col in r:
        if col:
            try:
                items = json.loads(col) if isinstance(col, str) and col.startswith('[') else [col]
                for it in items:
                    val = it.lower().strip()
                    if val and val not in ('unknown', '[]', 'none'):
                        skills_counter[val] += 1
            except Exception:
                pass

print("=== Top Skills in Job Postings ===")
for k, v in skills_counter.most_common(30):
    print(f"{k}: {v}")

# 2. Roles in interview intelligence
int_rows = c.execute('SELECT role, round_type, company, topic FROM interview_intelligence').fetchall() if 'role' in [col[1] for col in c.execute('PRAGMA table_info(interview_intelligence)').fetchall()] else []
print("\n=== Interview Intelligence Breakdown ===")
int_types = c.execute('SELECT company_type, round_type, technologies_json FROM interview_intelligence').fetchall()
tech_counter = collections.Counter()
comp_counter = collections.Counter()
round_counter = collections.Counter()

for comp, r_type, tech in int_types:
    if comp and comp != 'unknown':
        comp_counter[comp] += 1
    round_counter[r_type] += 1
    if tech:
        try:
            t_list = json.loads(tech) if tech.startswith('[') else [tech]
            for t in t_list:
                val = t.lower().strip()
                if val and val not in ('unknown', '[]', 'none'):
                    tech_counter[val] += 1
        except:
            pass

print("\nTop Interview Tech Requirements:")
for k, v in tech_counter.most_common(20):
    print(f"{k}: {v}")

print("\nTop Interview Rounds:")
for k, v in round_counter.most_common(10):
    print(f"{k}: {v}")

# 3. Look at actual post titles mentioning [Hiring] or hiring discussions
hiring_posts = c.execute("""
    SELECT title, score, subreddit FROM raw_posts 
    WHERE (title LIKE '%[Hiring]%' OR title LIKE '%Hiring%' OR title LIKE '%Looking for%')
    AND subreddit IN ('developersIndia', 'cscareerquestions', 'forhire', 'freelance')
    ORDER BY score DESC LIMIT 25
""").fetchall()

print("\n=== Real Hiring Discussions & Job Posts ===")
for title, score, sub in hiring_posts:
    print(f"[{sub}] (score:{score}) {title}")
