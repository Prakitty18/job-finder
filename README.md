# Job Finder

Finds recent job postings that fit your resume, straight from companies' own job boards, and gives you a ranked list with links.

```
Checking 60 companies...
Read 14,608 open jobs; 14 fit your basic criteria.
```

## How it works

1. **Fetch.** Reads every open job from the public feeds of the hiring platforms companies use: Greenhouse, Lever, Ashby and SmartRecruiters. No scraping of LinkedIn or other job sites.
2. **Filter.** Keeps jobs with the right title and location, posted recently, that don't ask for more experience than you set.
3. **Score.** Rates each remaining job from 0 to 100 against your resume, with matching skills and gaps.
4. **Report.** Writes an HTML page of ranked jobs with links. Jobs you haven't been shown before are marked **New**.

Only step 3 uses AI. Links, dates and locations always come from the company's feed, so they are never made up.

## Setup

Needs Python 3.9 or later.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp config.example.yaml config.yaml
```

Edit `config.yaml`: point `resume` at your file, then adjust titles, locations and companies.

## Use

```bash
.venv/bin/python -m jobfinder run               # find and rank jobs
.venv/bin/python -m jobfinder run --only-new    # hide jobs shown before
.venv/bin/python -m jobfinder run --days 7      # only the last week
.venv/bin/python -m jobfinder discover https://company.com   # find a company's job board
```

`discover` follows the careers links on a company's website and prints the line to add to `config.yaml`.

## Scoring

| Engine | What it does | Cost |
|---|---|---|
| `basic` | Compares skill keywords, title and experience. A rough guide. | Free, offline |
| `claude` | Claude reads the full posting and your resume and explains the fit. | Paid Anthropic API |

The default, `auto`, uses Claude when it is set up and `basic` otherwise. To set it up:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

The default model is Claude Opus 5.6, which requires 30-day data retention. Scores are saved, so the same job isn't paid for twice, and `max_jobs_per_run` limits the cost of a run.

## Privacy

`config.yaml`, resumes, job history and reports are ignored by git. With the `claude` engine, your resume text is sent to the Anthropic API after email addresses, links and phone numbers are removed. The `basic` engine sends nothing.

## Limits

- Companies on other platforms (Workday, for example) or with fully custom careers pages aren't supported yet.
- `discover` can't read careers pages that load their jobs with JavaScript.
- Required experience is read from the ad's wording and can be missed when it is phrased unusually.
- Some companies keep "evergreen" ads open without a specific vacancy.

## Tests

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest
```
