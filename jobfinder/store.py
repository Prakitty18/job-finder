"""Remembers which jobs you have been shown, and past scores so none is paid for twice."""
import json
import sqlite3
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional

from .models import Job, Score


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path))
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS shown (
                key TEXT PRIMARY KEY, company TEXT, title TEXT, url TEXT, first_shown TEXT
            );
            CREATE TABLE IF NOT EXISTS scores (
                key TEXT, fingerprint TEXT, payload TEXT, PRIMARY KEY (key, fingerprint)
            );
        """)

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

    def get_score(self, job: Job, fingerprint: str) -> Optional[Score]:
        row = self._db.execute(
            "SELECT payload FROM scores WHERE key = ? AND fingerprint = ?", (job.key, fingerprint)
        ).fetchone()
        return Score(**json.loads(row[0])) if row else None

    def save_score(self, job: Job, fingerprint: str, score: Score) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO scores VALUES (?, ?, ?)",
                (job.key, fingerprint, json.dumps(asdict(score))),
            )
