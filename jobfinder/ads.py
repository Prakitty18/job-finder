"""Remembers the full text of ads already read, so each run only asks for new ones.

Without this, every run would read the same hundreds of ads again just to turn most of
them down again, which is slow for us and a burden on the sites.
"""
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, List

from .models import Job

KEEP_DAYS = 30  # then read it again, in case the ad was edited
GIVE_UP_AFTER = timedelta(hours=24)  # then list the job without having read its ad


class AdCache:
    def __init__(self, path: Path, now: datetime) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._now = now
        self._db = sqlite3.connect(str(path))
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS ads "
            "(key TEXT PRIMARY KEY, read_at TEXT, posted_at TEXT, location TEXT, remote INTEGER, description TEXT)"
        )
        self._db.execute("CREATE TABLE IF NOT EXISTS refused (key TEXT PRIMARY KEY, since TEXT)")
        with self._db:
            self._db.execute("DELETE FROM ads WHERE read_at < ?", ((now - timedelta(days=KEEP_DAYS)).isoformat(),))

    def close(self) -> None:
        self._db.close()

    def fill(self, job: Job) -> bool:
        """Complete the job from memory. Returns whether it was there."""
        row = self._db.execute(
            "SELECT posted_at, location, remote, description FROM ads WHERE key = ?", (job.key,)
        ).fetchone()
        if not row:
            return False
        job.posted_at = datetime.fromisoformat(row[0]) if row[0] else job.posted_at
        job.location, job.remote, job.description = row[1], bool(row[2]), row[3]
        return True

    def given_up(self, jobs: List[Job]) -> List[Job]:
        """Of the jobs whose ad could not be opened now, those that have been refused for a day."""
        with self._db:
            self._db.executemany(
                "INSERT OR IGNORE INTO refused VALUES (?, ?)", [(j.key, self._now.isoformat()) for j in jobs]
            )
        since = dict(self._db.execute("SELECT key, since FROM refused"))
        return [j for j in jobs if self._now - datetime.fromisoformat(since[j.key]) >= GIVE_UP_AFTER]

    def save(self, jobs: Iterable[Job]) -> None:
        with self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO ads VALUES (?, ?, ?, ?, ?, ?)",
                [(j.key, self._now.isoformat(), j.posted_at.isoformat() if j.posted_at else None,
                  j.location, int(j.remote), j.description) for j in jobs],
            )
