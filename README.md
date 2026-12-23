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

## Run it on your computer

Needs Python 3.9 or later. In PowerShell, from this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item config.example.yaml config.yaml
```

Put your resumes at `resumes/data.pdf` and `resumes/business.pdf`, then:

```powershell
.\.venv\Scripts\python -m jobfinder run                      # every match
.\.venv\Scripts\python -m jobfinder run --only-new           # only jobs not listed before
.\.venv\Scripts\python -m jobfinder run --profile business   # one profile
.\.venv\Scripts\python -m jobfinder run --days 3             # posted in the last 3 days
.\.venv\Scripts\python -m jobfinder discover https://company.com   # find a company's job board
```

Each run writes a page in `reports/` and updates `data/listings.csv`, which opens in Excel. Close the file in Excel before a run. Your edits to it are overwritten, so track applications in the Google Sheet.

On a Mac or Linux, use `.venv/bin/python`. On a Mac, `daily --at 09:00` runs it every morning.

## Run it in the cloud

Do these once. Keep the tokens to yourself: anyone who has them can write to your sheet or chat.

### 1. Telegram bot

1. In Telegram, message **@BotFather**, send `/newbot` and follow the steps. Keep the **token** it gives you.
2. Open your new bot and send it any message. A bot cannot write to you first.
3. Message **@userinfobot** to get your numeric **chat id**.

### 2. Google Sheet

1. Create a blank Google Sheet, then open **Extensions → Apps Script**.
2. Replace the code there with everything in `google/Code.gs`, and save.
3. Under **Project Settings → Script properties**, add:
   - `SECRET`: a long random password that you make up
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
4. Back in the editor, choose the function `setup` and press **Run**. Allow the permissions. A Telegram message confirms that it works.
5. **Deploy → New deployment → Web app**. Set *Execute as* to **Me** and *Who has access* to **Anyone**. Copy the **web app URL**.

"Anyone" lets GitHub reach the script; every request without your `SECRET` is refused. If you change the script later, use **Deploy → Manage deployments → Edit → New version**, which keeps the same URL.

### 3. GitHub

1. Print the skills lists that stand in for your resumes, so that the resumes never leave your computer:

   ```powershell
   .\.venv\Scripts\python -m jobfinder skills
   ```

2. Under **Settings → Secrets and variables → Actions → Secrets**, add:

   | Secret | Value |
   |---|---|
   | `RESUME_DATA` | the `data` line printed above |
   | `RESUME_BUSINESS` | the `business` line printed above |
   | `ROLE_RADAR_SHEET_URL` | the web app URL |
   | `ROLE_RADAR_SHEET_SECRET` | the same `SECRET` as in the script |
   | `TELEGRAM_BOT_TOKEN` | the bot token |
   | `TELEGRAM_CHAT_ID` | the chat id |

3. Open **Actions → Find jobs → Run workflow** to test it.
4. When that works, add a **variable** (the tab next to Secrets) named `ROLE_RADAR_ON` with the value `true`. This turns on the schedule. Delete it to pause.

The cloud uses `config.example.yaml`, so change titles, rules and companies there and push. If you add a profile, also add its resume secret to `find-jobs.yml`.

### What reaches your phone

| Message | Sent by | Means |
|---|---|---|
| 🎯 New jobs | the search | Best 15, with a link to the sheet for the rest |
| ⚠️ A run failed | GitHub | Something broke; the link opens the log |
| ⚠️ Not finished for 5 hours | Google | GitHub is late, skipped runs, or keeps failing. Repeats daily until fixed |
| ✅ Running again | Google | The next run finished |

If Telegram is down, unsent jobs are sent by the next run.

### Using the sheet

- Set **Status** (Applied, Interview, ...) and write **Notes** freely. You can sort, filter and move columns.
- **Don't delete rows or rename columns.** The rows are the memory: a deleted job can be listed again. Mark it *Not interested* and filter it out instead.

### Making the repository private

It keeps running by itself. Secrets, variables and the schedule are kept, and GitHub no longer switches the schedule off after 60 quiet days, which it does for public repositories.

The difference is the free allowance. Public repositories run free without limit. Private ones on GitHub's free plan get $12 of usage a month (checked December 2026), which is 2,000 minutes at $0.006 each. Running every 3 hours is about 240 runs a month, so it stays free while a run takes 8 minutes or less. Without a payment card on file, GitHub stops the runs at the limit instead of charging you, and the late-run message tells you.

To use less, change `*/3` to `*/6` in `find-jobs.yml` and raise `LATE_AFTER_HOURS` in the Google script to 9.

## Settings

Everything is in `config.example.yaml` with comments. Settings under `defaults` apply to every profile, and a profile can override any of them.

- **Titles:** a job is kept when its title contains a phrase from `titles_include`, or a topic *and* a role from `title_variants`. The second kind must also name a few of your skills.
- **Experience:** up to 3 years is preferred, 4 is allowed, and 5 to 7 is kept only for an exceptional fit, marked **Stretch**.
- **Deal-breakers:** ads that clearly require something in `missing_qualifications` are dropped. **Check this list**, and delete anything you do have.

## How scoring works

Fixed rules, so the same job and resume always give the same score. Up to 60 points for skills (optional ones count less), 10 or 25 for the title, and up to 15 for experience. Treat scores as a guide to what to read first: they compare words and don't understand meaning.

## Repeats

A job is a repeat when its id is already in the sheet, or when the same company posts the same title for the same place again within 60 days. One ad posted for many cities becomes one row.

## Limits

- Only the companies in the settings are searched. Add more with `discover`.
- **Workday sites:** only the last 3 days are read, up to 200 jobs per company, because reading everything triggers their bot check. On the first run, older Workday jobs are therefore missing.
- If a Workday site objects to automated visitors, RoleRadar stops asking it until the next run, and never tries to get around the check. When it refuses to show an ad for a full day, the job is listed anyway with **Unchecked** in the *Why* column: only its title, place and date were compared with your rules. If a company is always under *Companies not reached* in the **Runs** tab, Workday doesn't accept visitors from GitHub's machines; remove it from the settings or run the search on your own computer.
- Rules read wording. An oddly phrased requirement can slip through, so read the ad before applying.
- `discover` can't read careers pages that load their jobs with JavaScript.

## Privacy

Resumes, `config.yaml`, job history and reports are ignored by git. The cloud gets a list of skill names, not your resume, and its logs show counts only.

## Tests

```powershell
.\.venv\Scripts\python -m pip install pytest
.\.venv\Scripts\python -m pytest
```

The Google script is tested too when Node.js is installed. Tests never use the internet, your sheet or your chat.
