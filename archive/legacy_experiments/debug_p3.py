from datetime import datetime, timezone
from src.pipeline.classifier import OpportunityClassifier
clf = OpportunityClassifier()
now_ts = int(datetime.now(timezone.utc).timestamp())
post_p3 = {
    'reddit_post_id': 'p3_post',
    'subreddit': 'forhire',
    'author': 'busy_founder',
    'title': '[Hiring] $1,000 for Stripe webhook architecture & Node billing (10 days)',
    'body': 'Need an expert to architect our Stripe webhook idempotency, billing subscriptions, and Node backend. Estimated 20 hours of work.',
    'num_comments': 20,
    'created_utc': now_ts - 7200
}
opp = clf.classify(post_p3)
for k, v in opp.items():
    print(f"{k}: {v}")
