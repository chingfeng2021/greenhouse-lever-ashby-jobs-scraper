# Greenhouse, Lever, Ashby, Workable, SmartRecruiters & Recruitee jobs scraper (Python)

Get **every open job** straight from company career pages hosted on the six most common applicant tracking systems (ATS). Give it company names or careers URLs; get back one clean, uniform JSON/CSV/Excel table.

- **6 ATS platforms, 1 schema** — Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee
- **Auto-detect** — type just `stripe` and the Actor finds which ATS the company uses
- **Fresh, first-party data** — read from the same public job-board feeds the companies' own career sites use, so no stale aggregator copies and no duplicates
- **Filters built in** — title keywords, excluded words, location, remote only, posted within N days
- **Fast and cheap** — no browser, no proxies; hundreds of companies in a single run
- **Full descriptions** as plain text or HTML, plus salary when the company publishes it

## Run it

**Hosted (no setup)** — the same code runs as an Apify Actor: **[apify.com/fireflyai/ats-jobs-scraper](https://apify.com/fireflyai/ats-jobs-scraper)**. Paste company names, press Start, download JSON / CSV / Excel, or call it from code:

```bash
curl -X POST "https://api.apify.com/v2/acts/fireflyai~ats-jobs-scraper/run-sync-get-dataset-items?token=YOUR_APIFY_TOKEN" \
  -H "content-type: application/json" \
  -d '{"companies": ["stripe", "ashby:openai", "https://jobs.lever.co/palantir"], "titleKeywords": ["engineer"], "postedWithinDays": 7}'
```

**As a library** — `src/ats.py` only needs `httpx`:

```python
import asyncio, httpx
from src.ats import Ats, UA

async def main():
    async with httpx.AsyncClient(headers={"User-Agent": UA}, timeout=30, follow_redirects=True) as client:
        provider, slug, jobs = await Ats(client).fetch("stripe")   # auto-detects the ATS
        print(provider, len(jobs), jobs[0]["title"], jobs[0]["url"])

asyncio.run(main())
```

## What can you do with it?

- **Job boards & aggregators** — keep a niche board (remote, AI, climate, crypto…) filled with live postings
- **Sales & lead generation** — hiring is a buying signal: find companies hiring for "RevOps", "Kubernetes" or "Head of Data"
- **Recruiters & job seekers** — watch a list of target companies and get only the new roles each day
- **Market & competitor research** — track headcount plans, new teams and new locations
- **AI agents** — a simple tool for "what is company X hiring for right now?"

## Input

| Field | What it does |
|---|---|
| `companies` (required) | One per line: a careers URL (`https://boards.greenhouse.io/stripe`, `https://jobs.lever.co/palantir`, `https://jobs.ashbyhq.com/openai`, `https://apply.workable.com/huggingface/`), an explicit `provider:slug` (`smartrecruiters:BoschGroup`, `recruitee:bunq`) or just the slug (`stripe`) to auto-detect |
| `titleKeywords` | Keep jobs whose title contains any of these |
| `excludeTitleKeywords` | Drop jobs whose title contains any of these |
| `locationKeywords` | Keep jobs whose location contains any of these |
| `remoteOnly` | Only remote jobs |
| `postedWithinDays` | Only jobs published in the last N days — schedule the Actor daily with `1` to get only new jobs |
| `description` | `text` (default), `html` or `none` |
| `maxJobsPerCompany`, `maxJobs` | Limits (newest first) |

```json
{
  "companies": ["stripe", "ashby:openai", "https://jobs.lever.co/palantir"],
  "titleKeywords": ["engineer"],
  "remoteOnly": true,
  "postedWithinDays": 7
}
```

## Output

One item per job:

```json
{
  "id": "DB4D7C0EC8",
  "title": "Senior Open-Source Python Engineer, ML Developer Tools - EMEA Remote",
  "company": "Hugging Face",
  "companySlug": "huggingface",
  "ats": "workable",
  "location": "France",
  "remote": true,
  "workplaceType": "remote",
  "department": "Product",
  "employmentType": "Full-time",
  "postedAt": "2026-09-21T00:00:00+00:00",
  "updatedAt": null,
  "salary": null,
  "url": "https://apply.workable.com/j/DB4D7C0EC8",
  "applyUrl": "https://apply.workable.com/j/DB4D7C0EC8/apply",
  "description": "…full text…",
  "scrapedAt": "2026-12-19T18:16:33+00:00"
}
```

`salary` is filled when the company publishes it (common on Ashby and Lever). A run summary (jobs found, companies not found) is saved under the `SUMMARY` key of the run's key-value store.

## How do I find a company's slug?

Open the company's careers page and look at the link of any job: `boards.greenhouse.io/<slug>`, `jobs.lever.co/<slug>`, `jobs.ashbyhq.com/<slug>`, `apply.workable.com/<slug>`, `jobs.smartrecruiters.com/<slug>`, `<slug>.recruitee.com`. Or just try the company name — auto-detect checks all six.

## Notes and limits

- SmartRecruiters list feeds do not include the description body; all other fields are returned.
- Greenhouse does not expose employment type or a remote flag; `remote` is then derived from the location and title.
- Only public job postings are read. No login, no personal data of candidates.

## FAQ

**Is this legal?** The Actor reads public job-board feeds that companies publish so their jobs can be listed. It collects no private data.

**Can I run it on a schedule?** Yes — use Apify Schedules with `postedWithinDays` to get only fresh jobs, and send them to Slack, Sheets, Airtable or a webhook with Apify integrations.

**A company is missing or a field looks wrong?** Open an issue in this repository.

## Related

- [Remote Jobs Aggregator](https://apify.com/fireflyai/remote-jobs-aggregator) — Remote OK, We Work Remotely, Himalayas, Jobicy, Working Nomads, Arbeitnow in one feed
- [Website Contact Scraper](https://apify.com/fireflyai/website-contact-scraper) — emails, phones and social links from a list of websites

## License

MIT
