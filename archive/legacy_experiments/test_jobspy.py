from jobspy import scrape_jobs
import pandas as pd

print("Testing JobSpy scraper...")
try:
    jobs = scrape_jobs(
        site_name=["indeed", "zip_recruiter", "glassdoor"],
        search_term="Node.js developer",
        location="Remote",
        results_wanted=5,
        hours_old=48,
        country_indeed='USA'
    )
    print(f"Successfully scraped {len(jobs)} jobs!")
    if not jobs.empty:
        for idx, row in jobs[['site', 'title', 'company', 'location', 'min_amount', 'max_amount', 'job_url']].head(5).iterrows():
            salary = f"${row.get('min_amount')}-${row.get('max_amount')}" if pd.notna(row.get('min_amount')) else "Not listed"
            print(f"- [{row['site']}] {row['title']} @ {row['company']}")
            print(f"  Salary: {salary} | Location: {row['location']}")
            print(f"  URL: {row['job_url']}\n")
except Exception as e:
    print(f"JobSpy test error: {e}")
