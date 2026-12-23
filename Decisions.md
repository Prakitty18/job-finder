# Decisions

Major design choices, newest first, with what was rejected and why.

## 2026-12-23: Google Sheet as the app
**Chosen:** a Google Sheet with a small script inside it. It is the place to read jobs, the memory that prevents repeats, and the late-run check.
**Why:** free, works on a phone, and you can add a status and notes without us building anything.
**Rejected:**
- *A website on GitHub Pages:* a page there is public, and free accounts can't publish from a private repository.
- *A program on localhost:* only works while the laptop is on.
- *Saving a database file in the repository:* a commit every 3 hours, and job history in git.
- *The official Google Sheets API:* needs a Google Cloud project and a key file. The script needs one URL and one password.

## 2026-12-23: The late-run check lives outside GitHub
**Chosen:** the Google script checks every hour whether a run finished in the last 5 hours.
**Why:** GitHub says scheduled runs can be delayed or dropped. A check that runs on GitHub would be delayed with them.
**Rejected:** *healthchecks.io*, which works well but is one more account.

## 2026-12-23: Record first, alert second
**Chosen:** a job is written to the sheet, sent to Telegram, and only then marked as alerted.
**Why:** if Telegram fails, the job stays unmarked and the next run sends it. In the worst case an alert arrives twice; it never goes missing.

## 2026-12-23: Topic + role instead of AI title matching
**Chosen:** accept unlisted titles that contain a topic and a role, if the ad also names enough matching skills.
**Why:** it catches titles such as "Decisioning Analyst" and "Associate - Data & AI", and you can see and edit why.
**Rejected:** *an AI embedding model:* a very large download on every cloud run, and hard to explain when it is wrong. Worth another look if good titles are still missed.

## 2026-12-23: Keep a job when the wording is unclear
**Chosen:** deal-breakers only fire on clear requirements. "PhD preferred" and "Master's or PhD" are kept.
**Why:** a wrongly kept job costs a glance; a wrongly dropped one is never seen.

## 2026-12-23: Senior titles are blocked by one rule
**Chosen:** `exclude_senior_titles`, on top of the listed phrases.
**Why:** a list of exact phrases misses "Sr. Business Analyst" or "Senior Technical Product Manager". "Chief of Staff" and "Lead Generation" are not treated as senior.

## 2026-12-23: Read only the newest Workday jobs, slowly
**Chosen:** the last 3 days per company, at most 5 requests every 2 seconds in total, and leave a server group alone after its first refusal. Ads already read are remembered for 30 days. A job whose ad is refused for a day is listed as "Unchecked" instead of being lost.
**Why:** reading every page of 19 companies took about 770 requests plus 800 ads. Workday's bot check (Cloudflare) stepped in, a run took 17 minutes, and 284 ads could not be opened. The newest pages need about 100 requests, and a run every 3 hours still sees each new job.
**Rejected:**
- *Looking like a normal browser, or retrying until it works:* that is getting around a bot check, and it can get you blocked.
- *Workday's sitemaps:* one request per company, but they have no dates and some stop at 100 jobs.
- *Cisco:* its list is not sorted by date, so reading the newest pages would miss jobs.

## 2026-12-23: One row per job, even when it fits two profiles
**Chosen:** the best-scoring profile is listed first under "Fits".
**Rejected:** *a separate history per profile:* the same job would appear twice.

## Earlier: free and offline scoring
**Chosen:** fixed scoring rules. **Rejected:** a paid AI scorer, removed in commit `0155f66`.
