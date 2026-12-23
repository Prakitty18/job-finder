# Job Finder

Finds recent job postings that fit your resume, straight from companies' own job boards, and gives you a ranked list with links.

**Completely free.** No paid APIs, no accounts, no API keys. Everything runs on your own computer, and your resume never leaves it.

```
Checking 60 companies...
Read 14,600 open jobs; 14 fit your basic criteria.
```

## How it works

1. **Fetch.** Reads every open job from the free public feeds of the hiring platforms companies use: Greenhouse, Lever, Ashby and SmartRecruiters. No scraping of LinkedIn or other job sites.
2. **Filter.** Keeps jobs with the right title and location, posted recently, that don't ask for more experience than you set.
3. **Score.** Rates each remaining job from 0 to 100 against your resume.
4. **Report.** Writes an HTML page of ranked jobs with links, matching skills and gaps. Jobs you haven't been shown before are marked **New**.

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

### Run it every day (Mac)

```bash
.venv/bin/python -m jobfinder daily --at 09:00   # new jobs open in your browser each morning
.venv/bin/python -m jobfinder daily --off        # stop
```

This adds a background item to macOS. On a computer managed by your employer or school, check that this is allowed first. macOS also blocks background programs from reading Downloads, Documents and Desktop, so keep your resume in this folder.

## How scoring works

Scores follow fixed rules, so the same job and resume always give the same score:

- **Skills:** how many of the skills in the ad are on your resume. Optional ("nice to have") skills count for less.
- **Title:** titles in `titles_priority` score higher.
- **Experience:** internships and entry-level jobs score higher. Ads that want an experienced hire score lower.

Treat scores as a guide to what to read first. They compare words and don't understand meaning.

## Privacy

`config.yaml`, resumes, job history and reports are ignored by git. The only thing sent over the internet is the request for each company's public job list.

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
