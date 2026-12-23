"""Decide whether a job fits each profile, and merge the answers into one listing per job."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple, Union

from .config import Profile
from .dealbreakers import find_dealbreaker
from .filters import reject_reason, title_match
from .models import Job, Match, Score
from .scoring import Scorer, split_optional
from .text import normalize

_STRETCH_MIN_SKILLS = 6  # "8 of 10 skills" is an exceptional fit; "1 of 1" is not


@dataclass
class Matcher:
    profile: Profile
    scorer: Scorer

    @property
    def prefs(self):
        return self.profile.preferences

    def might_fit(self, job: Job, now: datetime) -> Optional[str]:
        """Cheap check on the job list alone. Returns why it is dropped, or None."""
        return reject_reason(job, self.prefs, now)

    def judge(self, job: Job, now: datetime) -> Union[Score, str]:
        """Full check once the description is known: a score, or why the job is dropped."""
        reason = reject_reason(job, self.prefs, now)  # details can correct the date and location
        if reason:
            return reason
        required_text, _ = split_optional(job.description)
        reason = find_dealbreaker(job, required_text, self.prefs)
        if reason:
            return reason
        score = self.scorer.score(job)
        if title_match(job.title, self.prefs) == "variant":
            if len(score.matches) < self.prefs.title_variants.min_skill_matches:
                return "similar title but few matching skills"
        if job.min_years is not None and job.min_years > self.prefs.max_years_required:
            if not self._exceptional(job, score):
                return "asks for more experience"
            score.reason = f"Stretch: {score.reason}"
        if not job.ad_read:
            score.reason = "Unchecked: the ad could not be opened, so read its requirements yourself."
        return score

    def _exceptional(self, job: Job, score: Score) -> bool:
        return (
            job.min_years <= self.prefs.stretch_max_years
            and len(score.matches) >= _STRETCH_MIN_SKILLS
            and score.skill_match >= self.prefs.stretch_min_match
        )


def first_reason(reasons: Iterable[str]) -> str:
    """One reason to report when every profile rejects a job: the one that got furthest."""
    reasons = list(reasons)
    return next((r for r in reasons if r != "different role"), reasons[0])


def judge_all(jobs: List[Job], matchers: List[Matcher], now: datetime) -> Tuple[List[Match], Counter]:
    """Score each job against every profile; the best score wins, so a job is listed only once."""
    matches, dropped = [], Counter()
    for job in jobs:
        answers = {m.profile.name: m.judge(job, now) for m in matchers}
        scores = {name: a for name, a in answers.items() if isinstance(a, Score)}
        if not scores:
            dropped[first_reason(answers.values())] += 1
            continue
        fits = sorted(scores, key=lambda name: -scores[name].score)
        matches.append(Match(job, scores[fits[0]], True, tuple(fits)))
    return matches, dropped


def merge_same_ad(matches: List[Match], home: List[str]) -> List[Match]:
    """Companies post one ad per city. Show it once, linking to a home location when there is one."""
    from .text import first_phrase

    groups: Dict[Tuple[str, str], List[Match]] = {}
    for match in matches:
        groups.setdefault((match.job.company, normalize(match.job.title)), []).append(match)
    merged = []
    for group in groups.values():
        group.sort(key=lambda m: (not first_phrase(m.job.location, home), -m.score.score, m.job.key))
        merged.append(group[0]._replace(also=tuple(m.job for m in group[1:])))
    return merged
