import argparse
import sys
import time
import webbrowser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import schedule
from .ads import AdCache
from .config import Config, ConfigError, load
from .discover import discover
from .filters import required_years
from .matching import Matcher, first_reason, judge_all, merge_same_ad
from .models import Job, Match
from .net import FetchError
from .notify import NotifyError, Telegram, build_messages, open_telegram
from .report import render_html, render_text
from .resume import ResumeError, read_resume
from .schedule import ScheduleError
from .scoring import Scorer, skills_text
from .sources import list_jobs, load_description
from .store import LocalStore, SheetStore, StoreError, open_store, to_row

# The requests go to many different sites, so this stays gentle on each one.
COMPANIES_AT_ONCE = 20
ADS_AT_ONCE = 32


def fetch_all(config: Config) -> Tuple[List[Job], Dict[str, str]]:
    jobs: List[Job] = []
    failures: Dict[str, str] = {}
    with ThreadPoolExecutor(COMPANIES_AT_ONCE) as pool:
        futures = [(c, pool.submit(list_jobs, c.name, c.platform, c.id)) for c in config.companies]
        for company, future in futures:
            try:
                jobs += future.result()
            except FetchError as error:
                failures[company.name] = str(error)
    return jobs, failures


def shortlist(
    jobs: List[Job], matchers: List[Matcher], now: datetime, ads: AdCache
) -> Tuple[List[Match], Counter]:
    """Drop what no profile wants, read the full ad of the rest, then judge those."""
    dropped: Counter = Counter()
    kept = []
    for job in {j.key: j for j in jobs}.values():
        reasons = [m.might_fit(job, now) for m in matchers]
        if None in reasons:
            kept.append(job)
        else:
            dropped[first_reason(reasons)] += 1

    def describe(job: Job) -> bool:
        try:
            load_description(job)
        except FetchError:
            return False
        return True

    unread = [job for job in kept if not job.description and not ads.fill(job)]
    with ThreadPoolExecutor(ADS_AT_ONCE) as pool:
        described = list(pool.map(describe, unread))
    ads.save(job for job, ok in zip(unread, described) if ok)
    refused = [job for job, ok in zip(unread, described) if not ok]
    given_up = ads.given_up(refused)
    for job in given_up:
        job.ad_read = False
    waiting = {job.key for job in refused} - {job.key for job in given_up}
    dropped["could not be opened (will retry)"] = len(waiting)
    ready = [job for job in kept if job.key not in waiting]
    for job in ready:
        job.min_years = required_years(job.description, job.title)
    matches, more_dropped = judge_all(ready, matchers, now)
    return matches, +(dropped + more_dropped)


def fetch_when_online(config: Config, attempts: int = 6, pause: int = 60) -> Tuple[List[Job], Dict[str, str]]:
    """For the daily run: a Mac that just woke up may need a moment to get online."""
    for attempt in range(attempts):
        jobs, failures = fetch_all(config)
        if len(failures) * 2 < len(config.companies) or attempt == attempts - 1:
            break
        print(f"Most companies could not be reached; trying again in {pause} seconds.")
        time.sleep(pause)
    return jobs, failures


def build_matchers(config: Config, only: Optional[str] = None) -> List[Matcher]:
    profiles = [p for p in config.profiles if only in (None, p.name)]
    if not profiles:
        raise ConfigError(f"no profile named '{only}'; you have: {', '.join(p.name for p in config.profiles)}")
    return [Matcher(p, Scorer(read_resume(p.resume), p.preferences)) for p in profiles]


def write_report(folder: Path, page: str, now: datetime) -> Path:
    folder.mkdir(exist_ok=True)
    path = folder / f"jobs-{now.astimezone():%Y-%m-%d-%H%M%S}.html"
    path.write_text(page, encoding="utf-8")
    return path


def send_alerts(store: Any, telegram: Telegram, now: datetime) -> int:
    """Send every listed job that has not been sent yet, including any an earlier run failed to send."""
    rows = store.pending()
    if rows:
        for message in build_messages(rows, store.link):
            telegram.send(message)
        store.mark_alerted([row["id"] for row in rows], now)
    return len(rows)


def run(args: argparse.Namespace) -> int:
    config_path = Path(args.config).resolve()
    config = load(config_path)
    if args.days is not None:
        for profile in config.profiles:
            profile.preferences = replace(profile.preferences, max_age_days=args.days)
    matchers = build_matchers(config, args.profile)
    telegram = open_telegram()
    now = datetime.now(timezone.utc)
    only_new = args.only_new or args.daily or args.cloud
    store = open_store(config_path.parent / "data")
    ads = AdCache(config_path.parent / "data" / "ads.db", now)
    try:
        if args.cloud and (telegram is None or not isinstance(store, SheetStore)):
            raise ConfigError("--cloud needs the Google Sheet and Telegram settings; see README.md")
        known = store.known()

        print(f"{now.astimezone():%d %b %Y, %H:%M}. Checking {len(config.companies)} companies...")
        jobs, failures = fetch_when_online(config) if args.daily else fetch_all(config)
        for name, reason in failures.items():
            print(f"  could not read {name}: {reason}")
        if not jobs:
            print("No jobs could be read. Check your internet connection and config.yaml.")
            return 1
        total = len(jobs)
        if only_new:  # skip known jobs early, so their full ads are not read again
            jobs = [job for job in jobs if not known.has(job, now)]
        found, dropped = shortlist(jobs, matchers, now, ads)
        found = [m._replace(is_new=not known.has(m.job, now)) for m in found]
        if only_new:
            found = [m for m in found if m.is_new]
        home = [place for m in matchers for place in m.prefs.home_locations]
        # New and already listed ads are merged apart, so a new city is never hidden by an old one.
        matches = [m for state in (True, False) for m in merge_same_ad([f for f in found if f.is_new is state], home)]
        matches.sort(key=lambda m: (-m.score.score, -m.job.posted_at.timestamp(), m.job.key))
        print(f"Read {total:,} open jobs; {len(matches)} {'new ones ' if only_new else ''}fit your criteria.")
        if dropped:
            print("  left out: " + ", ".join(f"{count:,} {reason}" for reason, count in dropped.most_common()))

        path = None
        if matches and not args.cloud or not only_new:
            days = max(m.prefs.max_age_days for m in matchers)
            page = render_html(matches, failures, total, len(config.companies) - len(failures), days, now)
            path = write_report(config_path.parent / "reports", page, now)
        store.add([to_row(m, now) for m in matches if m.is_new])
        sent = send_alerts(store, telegram, now) if telegram else 0
        store.check_in({"checked": total, "new": len(matches), "unreachable": ", ".join(failures)})
    finally:
        store.close()
        ads.close()
    if sent:
        print(f"Sent {sent} jobs to Telegram.")
    if args.cloud:  # cloud logs may be public, so they show counts only
        return 0
    if only_new and not matches:
        print("No new jobs since the last run.")
        return 0
    print()
    print(render_text(matches, now, args.top) if matches else "No matching jobs this time.")
    print(f"\nFull list ({len(matches)} jobs): {path}")
    if isinstance(store, LocalStore):
        print(f"Sheet of every job so far: {store.sheet}")
    if args.daily:
        webbrowser.open(path.as_uri())
    return 0


def show_skills(args: argparse.Namespace) -> int:
    """Print what scoring sees in each resume, to use in the cloud instead of the resume itself."""
    for matcher in build_matchers(load(Path(args.config).resolve()), args.profile):
        print(f"--- {matcher.profile.name}: copy the line below")
        print(skills_text(sorted(matcher.scorer.have)))
    return 0


def set_schedule(args: argparse.Namespace) -> int:
    if args.off:
        print("Daily run turned off." if schedule.turn_off() else "The daily run was already off.")
        return 0
    config_path = Path(args.config).resolve()
    build_matchers(load(config_path))  # fail now rather than silently every morning
    schedule.turn_on(args.at, config_path)
    print(f"Daily run set for {args.at}. New jobs will open in your browser; quiet days open nothing.")
    print("Turn it off with: python -m jobfinder daily --off")
    return 0


def find_board(args: argparse.Namespace) -> int:
    board, pages = discover(args.website)
    if not board:
        print("No supported job board found.")
        if pages:
            print("Pages read: " + ", ".join(pages))
        print("The company may use another platform, or build its careers page with JavaScript.")
        return 1
    print(f"Found {board.open_jobs} open jobs on {board.platform} (linked from {board.found_on}).")
    print("Add this line under 'companies' in config.yaml:")
    print(f"  - {{name: {args.name or board.id}, platform: {board.platform}, id: {board.id}}}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="jobfinder", description="Find recent jobs that fit your resume.")
    commands = parser.add_subparsers(dest="command", required=True)
    runner = commands.add_parser("run", help="find and rank recent jobs")
    runner.add_argument("--config", default="config.yaml")
    runner.add_argument("--days", type=float, help="only jobs posted in this many days")
    runner.add_argument("--only-new", action="store_true", help="hide jobs shown in an earlier run")
    runner.add_argument("--top", type=int, default=15, help="how many to print here (default 15)")
    runner.add_argument("--profile", help="use only this profile")
    runner.add_argument("--cloud", action="store_true", help="for GitHub Actions: update the sheet and Telegram only")
    runner.add_argument("--daily", action="store_true", help=argparse.SUPPRESS)  # used by the daily run
    runner.set_defaults(handler=run)
    daily = commands.add_parser("daily", help="run automatically every day (Mac only)")
    daily.add_argument("--at", default="09:00", help="time of day, 24-hour (default 09:00)")
    daily.add_argument("--off", action="store_true", help="stop the daily run")
    daily.add_argument("--config", default="config.yaml")
    daily.set_defaults(handler=set_schedule)
    skills = commands.add_parser("skills", help="show the skills found in each resume")
    skills.add_argument("--config", default="config.yaml")
    skills.add_argument("--profile", help="use only this profile")
    skills.set_defaults(handler=show_skills)
    finder = commands.add_parser("discover", help="find a company's job board from its website")
    finder.add_argument("website")
    finder.add_argument("--name", help="company name to use in config.yaml")
    finder.set_defaults(handler=find_board)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (ConfigError, NotifyError, ResumeError, ScheduleError, StoreError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
