# How people actually earn money with AI — Reddit + web, 2026-12-03

**Question:** how are people earning with AI, and which of those ways fits a 3-year backend developer (Node / Python) in India?

**Data:** 160,465 posts from the last 120 days in 22 subreddits (r/SaaS, r/developersIndia, r/smallbusiness, r/AI_Agents, r/microsaas,
r/passive_income, r/AiAutomations, r/Upwork, r/EntrepreneurRideAlong, r/SideProject, r/n8n, r/automation, r/indiehackers, r/sidehustle,
r/freelance, r/beermoney and others), pulled from the Arctic Shift archive. I read the top comments of the six key "is anyone actually
making money" threads, and ran four web searches. Everything people say about income is self-reported and unverified.

## The numbers first

| | Posts |
|---|---|
| Pulled | 160,465 |
| Still up (not removed or deleted) | 73,501 (46%) |
| About AI (AI, ChatGPT, Claude, n8n, agents, automation, vibe coding...) | 28,930 |
| Contain a first-person income figure that is not marketing | ~80 |
| Contain an income figure that reads as marketing (course, agency pitch, "drop your X", same story in several subs) | ~230 |

- **More than half of the posts in these subreddits get removed.** The spam problem is worse here than in the lead subreddits.
- **For every real income report there are about three that are advertising.** Even the ~80 "real" ones still include someone else's
  numbers, projections and salaries once read by hand. Most AI posts are questions ("how do I find clients?", "is anyone actually making money?").
- A separate hand count posted in r/passive_income coded 284 answers from people making $2k+/month online. 47% sell their own work:
  freelance / consulting / agencies (67) and local services (67). Only 11 ran software and 14 sold digital products. The median time to
  get there was **3 years**. AI-training contract work came up 9 times at $20–50/hour.

## What is working (with real examples)

**1. Selling a specific, reliable system to a business you already have a way into.** This is the common thread in every credible
developer income story:

- A backend developer at a fintech built a phone voice agent after hours and gave it free for a few weeks to a friend who runs a
  collections call centre (8k outbound calls a month). He then quoted **$6k/month** and closed at **$5k/month** (r/AI_Agents, 149 upvotes).
  The top comment: "how do you find clients?" (20 upvotes); his first client was a friend.
- A self-taught engineer met, through a Reddit post, the founder of a German software company that serves 500+ hotels. He built an agent
  that reads reservation emails and extracts dates, rooms and guests. Earned **up to €3,600/month**. In his words, the hard part was
  making it reliable, not building it.
- An Indian developer's past freelance client offered them a **$200k remote role** (r/developersIndia, 290 upvotes).
- Consulting / web firms using AI to deliver more work: $74K in a month redesigning websites; $30k/month in engagements with an automated intake process.

The pattern: one measurable business problem (dead calls, manual emails), a free trial or proof first, then a monthly fee. And **the
first client came through a relationship** (a friend, a past client, a founder met online), not cold outreach. The hotels case also
shows a shortcut: sell to a software company that already serves hundreds of businesses, instead of to the businesses one by one.

**2. AI-training / code-evaluation contracts.** These are real but unreliable:

- A recent graduate in India was offered a Mercor project at **$45–75/hour plus a bonus**. The catch: their employment contract
  forbids paid outside work. Check yours before taking one.
- Developers in r/developersIndia about micro1, Handshake and similar: "payout is legit" (about ₹400/hour mentioned), but "you will
  waste hours... take an AI interview only to get ghosted", "contracts pause anytime", "it used to be easy a year back", and they ask for a lot of personal data.
- Web sources put coding work at roughly $40–150/hour on [DataAnnotation](https://dataannotation.tech/blog/dataannotation-alternatives) and
  [Mercor](https://mercor.com/resources/experts/ai-trainer-salary-hourly-rates/). Some listings adjust pay to your country.
- Verdict: worth applying to two or three as a cash buffer, but don't plan on steady hours.

**3. Small software products (micro-SaaS) built with AI.** These are real but small and slow. Typical honest reports: $68, $175, $420,
$931, $1,200 or $2,000 a month in revenue. Warning signs come up often: "Stripe says $2,800 MRR and has charged $0" (all trials), 20%
monthly churn, "$175 MRR but $42 went to API and hosting". The big ($18k–$35k MRR) stories exist but are rare and took years.

## What is not working

**Cold-pitching a generic "AI automation agency" offer to small businesses.** This is the most common plan in these subreddits and
the most common failure story:

- "I've pitched 150+ businesses in 3 months and made exactly $0." The product was a WhatsApp AI receptionist for clinics built on n8n.
  They tried 100 cold WhatsApp messages, 25 hand-researched emails to UK dentists (zero interested), two build-while-you-sell
  partnerships (the sales partner went silent both times) and cold calls. One clinic took a free trial, but the owner never got on a call.
- "I made over 100 cold outreach attempts selling n8n automations and closed nothing."
- "I can build the workflows but I can't find the buyers."
- "There's no business here. Anything people needed you for two years ago, they can do themselves for free" (top comment).
  Another: "every YouTube video, Udemy, Skool is pushing the same n8n, ChatGPT, WhatsApp packages... the business owners you'd pitch are
  already getting DMs."
- A cold-calling web builder landed a $4k and a $500 website on day one, then "numerous rounds of cold calling and cold text outreach... all fall flat".

**AI content (influencers, faceless YouTube, stock images).** An honest four-month report: **$2,147 total**, about 60 hours in the
first month for zero revenue, and the money came from a direction they never planned. One YouTube channel made about $15K in its first year.

**Generic development work is being eaten by AI on the client side.** "I lost my 3 years old client and everything to AI"
(r/developersIndia, 548 upvotes): a freelancer on retainer for three years building dashboards, websites and scripts. The client found
he could maintain and extend everything himself with the newest models and asked for the code and credentials back.

**Avoid:** the "support" / proxy jobs offered in r/developersIndia comments (secretly doing someone's US job for them while they use
fake experience) are fraud. Also treat "I make $4k/month making websites with AI" posts with a builder link as advertising.

## What the reliability stories say

"My n8n instance quietly dropped leads for 30 hours and I just lost my only client" got 99 comments in r/n8n and 84 more in
r/freelance. In the voice-agent thread the most upvoted technical replies were about legal calling limits and retries. Buyers are
burned by fragile automations. **Reliability is what someone with real backend skills (queues, retries, monitoring, idempotency)
can sell that the no-code crowd cannot.**

## What this means for you

1. **Warm network first.** Every credible developer story started with someone they already knew. List 20 people you know who own or
   run a business, or work somewhere with a manual, repetitive process (past employers, friends' family businesses, past clients).
   Ask each about one painful task. That is more likely to land a first paid client than the Reddit service channel.
2. **Sell to software companies and agencies, not to small businesses one by one.** Like the hotels case, one company that already
   has hundreds of customers can bring you more work than hundreds of cold small-business pitches. AI agencies that sell but cannot
   build reliably are also buyers ("if anyone runs an agency and needs someone for n8n workflows" shows up constantly; you'd be
   competing with that crowd, so lead with reliability and real backend work).
3. **One specific, countable problem.** Dead calls, reservation emails, failed payments, dropped leads. Free or cheap trial, then a
   setup fee plus a monthly maintenance fee. Your existing `payments_fix` (webhook / payment reliability) offer fits this pattern.
4. **Apply to two or three AI-training platforms** (Mercor, micro1, DataAnnotation) for fast cash, expecting ghosting and pauses.
   Check your employment contract first.
5. **Skip:** a generic AI agency, AI content, and prompt or template selling. These are the most crowded and least proven.

## Caveats

- All income figures are self-reported. The counts come from keyword rules, so treat them as rough.
- I read comments for six threads only. The Arctic Shift archive returned nothing for r/aiagency and fewer posts than expected for r/Entrepreneur and r/sidehustle.
- Web sources are mostly marketing or platform pages: [Upwork Future Workforce Index 2026](https://www.upwork.com/research/research-future-workforce-index-2026),
  [Staffing Industry](https://www.staffingindustry.com/news/global-daily-news/skilled-ai-freelancing-becomes-more-abundant-lucrative),
  [Second Talent India AI rates](https://www.secondtalent.com/developer-rate-card/ai-engineer-india/),
  [betonai (no method published)](https://betonai.net/how-much-money-can-you-actually-make-selling-ai-services-in-2026-real-revenue-data-from-50-freelancers/).
