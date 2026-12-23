"""Remembers which jobs you have been shown, so later runs can point out the new ones."""
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterable

from .models import Job


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path))
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS shown "
            "(key TEXT PRIMARY KEY, company TEXT, title TEXT, url TEXT, first_shown TEXT)"
        )

    def close(self) -> None:
        self._db.close()

    def was_shown(self, job: Job) -> bool:
        return self._db.execute("SELECT 1 FROM shown WHERE key = ?", (job.key,)).fetchone() is not None

    def mark_shown(self, jobs: Iterable[Job], now: datetime) -> None:
        with self._db:
            self._db.executemany(
                "INSERT OR IGNORE INTO shown VALUES (?, ?, ?, ?, ?)",
                [(j.key, j.company, j.title, j.url, now.isoformat()) for j in jobs],
            )
