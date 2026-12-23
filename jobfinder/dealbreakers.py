"""Rules that read the full ad: unpaid work and scams.

When the wording is unclear the job is kept: a wrongly kept job costs a glance, while a
wrongly dropped one is never seen.
"""
import re
from typing import List, Optional, Pattern

from .config import Preferences
from .models import Job


def _words(pattern: str) -> Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


_UNPAID = _words(
    r"\bunpaid (?:\w+ ){0,2}(?:intern(?:ship)?|position|role|opportunity|volunteer|work|traineeship)\b"
    r"|\b(?:position|role|internship|opportunity) is (?:an )?unpaid\b|\bno (?:stipend|salary)\b|\bwithout (?:pay|stipend)\b"
)
_COMMISSION = _words(r"\bcommission[- ]only\b|\b(?:purely|solely|100%|entirely) commission\b|\bcommission[- ]based only\b")
_SCAM = _words(
    r"\b(?:registration|training|application|enrol?lment|processing) fees? (?:of|is|are|will|must|required|payable)\b"
    r"|\b(?:refundable|security) deposit\b[^.]{0,40}\b(?:join|start|onboard|candidate|applicant)"
    r"|\bpay (?:a|the) (?:registration|training|joining) fee\b"
)
_NEGATED = _words(r"\b(?:never|not|no|don't|won't)\b[^.]{0,60}$")


def _sentences(text: str) -> List[str]:
    return [s.strip(" \t-*•·–—") for line in text.split("\n") for s in re.split(r"(?<=[.;!?])\s+", line) if s.strip()]


def _stated(pattern: Pattern[str], sentences: List[str]) -> bool:
    """True when a sentence says it, unless it is denied ("we never ask for a training fee")."""
    for sentence in sentences:
        match = pattern.search(sentence)
        if match and not _NEGATED.search(sentence[:match.start()]):
            return True
    return False


def find_dealbreaker(job: Job, prefs: Preferences) -> Optional[str]:
    """Why an ad is ruled out, or None."""
    if prefs.exclude_unpaid:
        everything = _sentences(f"{job.title}\n{job.description}")
        if _stated(_UNPAID, everything):
            return "unpaid"
        if _stated(_COMMISSION, everything):
            return "commission only"
        if _stated(_SCAM, everything):
            return "asks for money"
    return None
