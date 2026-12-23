"""Cheap, explainable rules that run before any scoring."""
import re
from datetime import datetime
from typing import Optional

from .config import Preferences
from .models import Job
from .text import first_phrase, normalize

# "Chief of Staff" and "Lead Generation" are not senior by themselves.
_SENIOR_TITLE = re.compile(
    r"\b(?:s[eêé]nior|sr|principal|director|vice president|vp|svp|evp|head|president|(?<!chief of )staff|lead(?! generation))\b",
    re.IGNORECASE,
)
_SEVERAL_PLACES = re.compile(r"\d+ Locations")  # Workday lists; the details name them

_OPEN_REMOTE = {"", "remote", "anywhere", "global", "worldwide", "remote global", "remote worldwide"}

_YEARS = re.compile(
    r"(?<![\d.$])(\d{1,2})(?:\.\d)?\s*(?:\+|(?:-|–|—|to)\s*\d{1,2}(?:\.\d)?\s*\+?)?\s*"
    r"(?:years?\b|yrs?\b\.?)",
    re.IGNORECASE,
)

# Ads that never say "experience": "B.E/B.Tech, 5+ years" or "2-4 years in analytics".
_DEGREE = re.compile(r"\b(?:b\.?e|b\.?\s?tech|m\.?e|m\.?\s?tech|mca|bca|b\.?sc|m\.?sc|bachelor\S*|master\S*|ece|eee|eie|e&i|cse?)\b", re.IGNORECASE)
_WORK = re.compile(r"\s*(?:in|as|building|working|developing|designing|managing|leading)\b", re.IGNORECASE)


def required_years(description: str, title: str = "") -> Optional[int]:
    """Years asked for: any in the title, else the first 'N years' in a phrase about experience.

    Job ads state the overall requirement before narrower ones, so the first mention is the
    best single guess. Returns None when nothing is stated.
    """
    in_title = _YEARS.search(title.replace("_", " "))
    if in_title:
        return int(in_title.group(1))
    for match in _YEARS.finditer(description):
        # Stay inside the sentence, so "10 years in business. Your experience..." is not a match.
        before = re.split(r"[.;]", description[max(0, match.start() - 45):match.start()].lower())[-1]
        after = re.split(r"[.;\n]", description[match.end():match.end() + 80].lower())[0]
        if re.search(r"\bexp(?:erience)?\b", before) or re.search(r"\bexp(?:erience)?\b", after):
            return int(match.group(1))
    for match in _YEARS.finditer(description):
        if not re.search(r"\+|-|–|—|to", match.group(0)):
            continue  # a bare "4 years" is usually a degree or a contract length
        before = description[max(0, match.start() - 60):match.start()]
        if _DEGREE.search(before) or _WORK.match(description[match.end():]):
            return int(match.group(1))
    return None


def location_ok(job: Job, prefs: Preferences) -> bool:
    if first_phrase("worldwide", prefs.locations) or first_phrase(job.location, prefs.locations):
        return True
    if _SEVERAL_PLACES.fullmatch(job.location):
        return True
    # "Remote" alone is worth showing; "Remote, US" is not.
    return prefs.include_remote and job.remote and normalize(job.location) in _OPEN_REMOTE


def title_match(title: str, prefs: Preferences) -> Optional[str]:
    """'listed' for a title you named, 'variant' for a topic plus a role, else None."""
    if first_phrase(title, prefs.titles_include):
        return "listed"
    variants = prefs.title_variants
    if variants and first_phrase(title, variants.topics) and first_phrase(title, variants.roles):
        return "variant"
    return None


def reject_reason(job: Job, prefs: Preferences, now: datetime) -> Optional[str]:
    """Why a job is dropped using list data alone, or None to keep it."""
    if not title_match(job.title, prefs):
        return "different role"
    if first_phrase(job.title, prefs.titles_exclude) or (
        prefs.exclude_senior_titles and _SENIOR_TITLE.search(job.title)
    ):
        return "too senior or excluded title"
    if not location_ok(job, prefs):
        return "other location"
    if job.posted_at is None:
        return "no posting date"
    if (now - job.posted_at).total_seconds() > prefs.max_age_days * 86400:
        return "too old"
    return None
