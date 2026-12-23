from dataclasses import dataclass, field
from datetime import datetime
from typing import List, NamedTuple, Optional, Tuple


@dataclass
class Job:
    company: str
    platform: str
    board: str
    id: str
    title: str
    url: str
    location: str
    posted_at: Optional[datetime]  # always timezone-aware UTC; None if the feed has no date
    remote: bool = False
    description: str = ""
    min_years: Optional[int] = None

    @property
    def key(self) -> str:
        return f"{self.platform}:{self.board}:{self.id}"


@dataclass
class Score:
    score: int
    reason: str
    matches: List[str] = field(default_factory=list)
    gaps: List[str] = field(default_factory=list)
    skill_match: float = 0.0  # share of the listed skills you have, 0 to 1


class Match(NamedTuple):
    job: Job
    score: Score
    is_new: bool
    profiles: Tuple[str, ...] = ()  # best fit first
