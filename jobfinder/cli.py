import argparse
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .config import ENGINES, Config, ConfigError, load
from .discover import discover
from .filters import reject_reason, required_years
from .models import Job, Score
from .net import FetchError
from .report import Match, render_html, render_text
from .resume import ResumeError, read_resume, redact_contacts
from .scoring import BasicScorer, ClaudeScorer, ScoringError, fingerprint
from .sources import list_jobs, load_description
from .store import Store


def fetch_all(config: Config) -> Tuple[List[Job], Dict[str, str]]:
    jobs: List[Job] = []
    failures: Dict[str, str] = {}
    with ThreadPoolExecutor(8) as pool:
        futures = [(c, pool.submit(list_jobs, c.name, c.platform, c.id)) for c in config.companies]
        for company, future in futures:
            try:
                jobs += future.result()
            except FetchError as error:
                failures[company.name] = str(error)
    return jobs, failures


def shortlist(jobs: List[Job], config: Config, now: datetime) -> Tuple[List[Job], Counter]:
    prefs = config.preferences
    dropped: Counter = Counter()
    kept = []
    for job in {j.key: j for j in jobs}.values():
        reason = reject_reason(job, prefs, now)
        if reason:
            dropped[reason] += 1
        else:
            kept.append(job)

    def describe(job: Job) -> bool:
        try:
            load_description(job)
        except FetchError:
            return False
        job.min_years = required_years(job.description, job.title)
        return True

    with ThreadPoolExecutor(8) as pool:
        described = list(pool.map(describe, kept))
    dropped["description unavailable"] = described.count(False)
    result = []
    for job, ok in zip(kept, described):
        if ok and job.min_years is not None and job.min_years > prefs.max_years_required:
            dropped["asks for more experience"] += 1
        elif ok:
            result.append(job)
    return result, +dropped


def make_scorer(config: Config, resume: str):
    basic = BasicScorer(resume, config.preferences)
    if config.scoring.engine == "basic":
        return basic, basic
    try:
        return ClaudeScorer(redact_contacts(resume), config.preferences, config.scoring), basic
    except ScoringError:
        if config.scoring.engine == "claude":
            raise
        return basic, basic


def score_all(jobs: List[Job], scorer, basic: BasicScorer, config: Config, resume: str,
              store: Store) -> Tuple[List[Tuple[Job, Score]], List[str]]:
    """Score jobs, best basic match first so a per-run limit spends on the likeliest ones."""
    if scorer is basic:
        return [(job, basic.score(job)) for job in jobs], []
    prints = {job.key: fingerprint(scorer, resume, config.preferences, job) for job in jobs}
    scored: List[Tuple[Job, Score]] = []
    todo: List[Job] = []
    for job in sorted(jobs, key=lambda j: -basic.score(j).score):
        saved = store.get_score(job, prints[job.key])
        if saved:
            scored.append((job, saved))
        else:
            todo.append(job)
    todo = todo[:config.scoring.max_jobs_per_run]
    errors: List[str] = []

    def attempt(job: Job) -> Optional[Score]:
        try:
            return scorer.score(job)
        except ValueError as error:
            errors.append(f"{job.company}, {job.title}: {error}")
            return None

    def record(job: Job, score: Optional[Score]) -> None:
        if score:
            store.save_score(job, prints[job.key], score)
            scored.append((job, score))

    if todo:
        record(todo[0], attempt(todo[0]))  # alone first, so the others reuse its cached resume
        with ThreadPoolExecutor(4) as pool:
            for job, score in zip(todo[1:], pool.map(attempt, todo[1:])):
                record(job, score)
    return scored, errors


def run(args: argparse.Namespace) -> int:
    config_path = Path(args.config).resolve()
    config = load(config_path)
    if args.days is not None:
        config.preferences = replace(config.preferences, max_age_days=args.days)
    if args.engine:
        config.scoring = replace(config.scoring, engine=args.engine)
    resume = read_resume(config.resume)
    scorer, basic = make_scorer(config, resume)
    now = datetime.now(timezone.utc)

    print(f"Checking {len(config.companies)} companies...")
    jobs, failures = fetch_all(config)
    for name, reason in failures.items():
        print(f"  could not read {name}: {reason}")
    if not jobs:
        print("No jobs could be read. Check your internet connection and config.yaml.")
        return 1
    candidates, dropped = shortlist(jobs, config, now)
    print(f"Read {len(jobs):,} open jobs; {len(candidates)} fit your basic criteria.")
    print("  left out: " + ", ".join(f"{count:,} {reason}" for reason, count in dropped.most_common()))
    if scorer.engine == "basic" and config.scoring.engine != "basic":
        print("Claude is not set up, so scores use basic keyword matching.")

    store = Store(config_path.parent / "data" / "jobs.db")
    try:
        scored, errors = score_all(candidates, scorer, basic, config, resume, store)
        for error in errors:
            print(f"  not scored: {error}")
        matches = [Match(job, score, not store.was_shown(job)) for job, score in scored]
        if args.only_new:
            matches = [m for m in matches if m.is_new]
        matches.sort(key=lambda m: (-m.score.score, -m.job.posted_at.timestamp(), m.job.key))
        folder = config_path.parent / "reports"
        folder.mkdir(exist_ok=True)
        path = folder / f"jobs-{now.astimezone():%Y-%m-%d-%H%M%S}.html"
        path.write_text(render_html(
            matches, failures, len(candidates) - len(scored), scorer.engine, len(jobs),
            len(config.companies) - len(failures), config.preferences.max_age_days, now,
        ), encoding="utf-8")
        store.mark_shown([m.job for m in matches], now)
    finally:
        store.close()
    print()
    print(render_text(matches, now, args.top) if matches else "No matching jobs this time.")
    print(f"\nFull list ({len(matches)} jobs): {path}")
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
    runner.add_argument("--engine", choices=ENGINES, help="how to score jobs")
    runner.add_argument("--only-new", action="store_true", help="hide jobs shown in an earlier run")
    runner.add_argument("--top", type=int, default=15, help="how many to print here (default 15)")
    runner.set_defaults(handler=run)
    finder = commands.add_parser("discover", help="find a company's job board from its website")
    finder.add_argument("website")
    finder.add_argument("--name", help="company name to use in config.yaml")
    finder.set_defaults(handler=find_board)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (ConfigError, ResumeError, ScoringError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
