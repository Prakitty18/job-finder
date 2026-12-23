"""The memory of every job you have been given, so nothing is listed twice.

Two versions share the same methods: a file on this computer, and a Google Sheet for the
cloud run (a cloud machine is wiped after each run, so its memory must live elsewhere).
"""
import csv
import hashlib
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional
from urllib.parse import quote

from .models import Job, Match
from .net import FetchError, fetch_json
from .text import normalize

# The same company, title and place under a new id is a re-post. After this long it is
# treated as a new opening.
REPOST_DAYS = 60

COLUMNS = ("first_seen", "score", "fits", "title", "company", "location", "posted", "link",
           "why", "have", "gaps", "alerted_at", "id")


class StoreError(Exception):
    pass


class Known(NamedTuple):
    """Every id and re-post mark already listed, with the time it was first seen."""
    seen: Dict[str, datetime]

    def has(self, job: Job, now: datetime) -> bool:
        if id_mark(job) in self.seen:
            return True
        reposted = self.seen.get(repost_mark(job))
        return reposted is not None and now - reposted < timedelta(days=REPOST_DAYS)


def id_mark(job: Job) -> str:
    return quote(job.key, safe=":/")


def repost_mark(job: Job) -> str:
    text = "|".join(normalize(part) for part in (job.company, job.title, job.location))
    return "same:" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def to_row(match: Match, now: datetime) -> Dict[str, Any]:
    job, score = match.job, match.score
    marks = [mark for j in match.jobs for mark in (id_mark(j), repost_mark(j))]
    return {
        "first_seen": now.isoformat(timespec="seconds"), "score": score.score,
        "fits": ", ".join(match.profiles), "title": job.title, "company": job.company,
        "location": match.places, "posted": f"{job.posted_at:%Y-%m-%d}" if job.posted_at else "",
        "link": job.url, "why": score.reason, "have": ", ".join(score.matches),
        "gaps": ", ".join(score.gaps), "alerted_at": "", "id": " ".join(dict.fromkeys(marks)),
    }


def _known(rows: List[Any]) -> Known:
    seen: Dict[str, datetime] = {}
    for marks, first_seen in rows:
        when = datetime.fromisoformat(str(first_seen).replace("Z", "+00:00"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        for mark in str(marks).split():
            seen[mark] = max(when, seen.get(mark, when))
    return Known(seen)


class LocalStore:
    """A database file, plus listings.csv: a copy you can open in Excel."""

    link: Optional[str] = None

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.sheet = path.parent / "listings.csv"
        self._db = sqlite3.connect(str(path))
        self._db.execute(f"CREATE TABLE IF NOT EXISTS listings ({', '.join(COLUMNS[:-1])}, id TEXT PRIMARY KEY)")

    def close(self) -> None:
        self._db.close()

    def known(self) -> Known:
        rows = self._db.execute("SELECT id, first_seen FROM listings").fetchall()
        if self._db.execute("SELECT 1 FROM sqlite_master WHERE name = 'shown'").fetchone():
            # Written by the first version of this project.
            rows += [(quote(key, safe=":/"), when) for key, when in self._db.execute("SELECT key, first_shown FROM shown")]
        return _known(rows)

    def add(self, rows: List[Dict[str, Any]]) -> None:
        with self._db:
            self._db.executemany(
                f"INSERT OR IGNORE INTO listings VALUES ({', '.join('?' * len(COLUMNS))})",
                [tuple(row[c] for c in COLUMNS) for row in rows],
            )
        self._write_sheet()

    def _write_sheet(self) -> None:
        shown = COLUMNS[:-2]
        rows = self._db.execute(f"SELECT {', '.join(shown)} FROM listings ORDER BY first_seen DESC, score DESC")
        try:
            with self.sheet.open("w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                writer.writerow(c.replace("_", " ").capitalize() for c in shown)
                writer.writerows([_plain_text(value) for value in row] for row in rows)
        except PermissionError:
            print(f"  {self.sheet.name} is open in another program, so it was not updated. The next run will update it.")

    def pending(self) -> List[Dict[str, Any]]:
        rows = self._db.execute("SELECT * FROM listings WHERE alerted_at = '' ORDER BY score DESC").fetchall()
        return [dict(zip(COLUMNS, row)) for row in rows]

    def mark_alerted(self, ids: List[str], now: datetime) -> None:
        with self._db:
            self._db.executemany("UPDATE listings SET alerted_at = ? WHERE id = ?", [(now.isoformat(), i) for i in ids])

    def check_in(self, summary: Dict[str, Any]) -> None:
        pass  # nothing watches runs on your own computer


def _plain_text(value: Any) -> Any:
    """Stop Excel from running text that looks like a formula; ads are written by strangers."""
    return f"'{value}" if isinstance(value, str) and value[:1] in ("=", "+", "-", "@") else value


class SheetStore:
    """The Google Sheet, reached through the small script in google/Code.gs."""

    def __init__(self, url: str, secret: str) -> None:
        self._url, self._secret = url, secret
        self.link: Optional[str] = None

    def close(self) -> None:
        pass

    def _call(self, action: str, **data: Any) -> Dict[str, Any]:
        try:
            answer = fetch_json(self._url, payload={"secret": self._secret, "action": action, **data}, timeout=90)
        except FetchError as error:
            raise StoreError(f"the Google Sheet did not answer ({error})") from error
        if not isinstance(answer, dict) or not answer.get("ok"):
            reason = answer.get("error") if isinstance(answer, dict) else "unexpected answer"
            raise StoreError(f"the Google Sheet refused '{action}': {reason}")
        return answer

    def known(self) -> Known:
        answer = self._call("known")
        self.link = answer.get("link")
        return _known(answer["rows"])

    def add(self, rows: List[Dict[str, Any]]) -> None:
        for start in range(0, len(rows), 200):
            self._call("add", rows=rows[start:start + 200])

    def pending(self) -> List[Dict[str, Any]]:
        return self._call("pending")["rows"]

    def mark_alerted(self, ids: List[str], now: datetime) -> None:
        self._call("mark_alerted", ids=ids, at=now.isoformat(timespec="seconds"))

    def check_in(self, summary: Dict[str, Any]) -> None:
        self._call("check_in", **summary)


def open_store(folder: Path):
    """The Google Sheet when it is set up, otherwise a file in `folder`."""
    url, secret = os.environ.get("ROLE_RADAR_SHEET_URL"), os.environ.get("ROLE_RADAR_SHEET_SECRET")
    if url and secret:
        return SheetStore(url, secret)
    return LocalStore(folder / "jobs.db")
