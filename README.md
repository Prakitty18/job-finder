# RoleRadar

Finds new jobs on companies' own career sites, scores them against your resume, and lists each one **once** in a Google Sheet and on Telegram.

**Completely free.** No paid APIs and no AI services.

## How it works

```
 every 3 hours                                        free, on your Google account
┌────────────────┐   new jobs, "I finished"   ┌──────────────────────────────────┐
│ GitHub Actions │ ─────────────────────────► │ Google Sheet: every job, once    │
│ fetch → filter │ ◄───────────────────────── │ hourly check: did a run finish?  │
│ → score        │     jobs already listed    └────────────────┬─────────────────┘
└───────┬────────┘                                             │ "the search is late"
        │ new jobs, "a run failed"                             ▼
        └──────────────────────────────────────────────►  Telegram
```

1. **Fetch** every open job from the public feeds of Greenhouse, Lever, Ashby, SmartRecruiters and Workday.
2. **Filter** by title, location, age, experience and deal-breakers, separately for each profile.
3. **Score** what is left from 0 to 100 against that profile's resume.
4. **List** jobs that are not in the sheet yet, then send them to Telegram.

| File | Job |
|---|---|
| `jobfinder/sources.py` | Reads each hiring platform |
| `jobfinder/filters.py` | Title, location, age and years of experience |
| `jobfinder/dealbreakers.py` | Unpaid work, scams, qualifications you don't have |
| `jobfinder/scoring.py` | Skills list and score |
| `jobfinder/matching.py` | Applies every profile and merges duplicates |
| `jobfinder/store.py` | Remembers listed jobs: Google Sheet, or a file on your computer |
| `jobfinder/ads.py` | Remembers ads already read, so runs are quick and polite |
| `jobfinder/notify.py` | Telegram messages |
| `jobfinder/cli.py` | The commands |
| `google/Code.gs` | The script inside the Google Sheet, including the late-run check |
| `.github/workflows/find-jobs.yml` | The schedule |

Reasons behind these choices are in [Decisions.md](Decisions.md).
