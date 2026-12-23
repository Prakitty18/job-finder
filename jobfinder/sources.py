"""Readers for the public job feeds of the hiring platforms companies use.

Each platform has `list_jobs` (every open job) and, where the list leaves the description
out, a detail call that is made only for jobs that already passed the cheap filters.
"""
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote

from .models import Job
from .net import FetchError, fetch_json
from .text import html_to_text


def _iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _join(*parts: Any) -> str:
    seen: List[str] = []
    for part in parts:
        part = str(part).strip() if part else ""
        if part and part.lower() not in " | ".join(seen).lower():
            seen.append(part)
    return ", ".join(seen)


def greenhouse(company: str, board: str) -> List[Job]:
    data = fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(board)}/jobs")
    return [
        Job(
            company=company, platform="greenhouse", board=board, id=str(item["id"]),
            title=item["title"].strip(), url=item["absolute_url"],
            location=(item.get("location") or {}).get("name") or "",
            # updated_at changes on any edit, so it would make old jobs look recent.
            posted_at=_iso(item.get("first_published")),
            remote="remote" in ((item.get("location") or {}).get("name") or "").lower(),
        )
        for item in data["jobs"]
    ]


def greenhouse_detail(job: Job) -> str:
    data = fetch_json(
        f"https://boards-api.greenhouse.io/v1/boards/{quote(job.board)}/jobs/{quote(job.id)}"
    )
    return html_to_text(data.get("content") or "", escaped=True)


def lever(company: str, board: str) -> List[Job]:
    data = fetch_json(f"https://api.lever.co/v0/postings/{quote(board)}?mode=json")
    jobs = []
    for item in data:
        categories = item.get("categories") or {}
        places = categories.get("allLocations") or [categories.get("location")]
        country = "India" if item.get("country") == "IN" else item.get("country")
        sections = [item.get("descriptionPlain") or ""]
        for block in item.get("lists") or []:
            sections.append(f"{block.get('text', '')}\n{html_to_text(block.get('content', ''))}")
        sections.append(item.get("additionalPlain") or "")
        created = item.get("createdAt")
        jobs.append(Job(
            company=company, platform="lever", board=board, id=item["id"],
            title=item["text"].strip(), url=item["hostedUrl"], location=_join(*places, country),
            posted_at=datetime.fromtimestamp(created / 1000, timezone.utc) if created else None,
            remote=item.get("workplaceType") == "remote",
            description="\n\n".join(s.strip() for s in sections if s.strip()),
        ))
    return jobs


def ashby(company: str, board: str) -> List[Job]:
    data = fetch_json(f"https://api.ashbyhq.com/posting-api/job-board/{quote(board)}")
    jobs = []
    for item in data["jobs"]:
        if item.get("isListed") is False:
            continue
        address = (item.get("address") or {}).get("postalAddress") or {}
        others = [place.get("location") for place in item.get("secondaryLocations") or []]
        jobs.append(Job(
            company=company, platform="ashby", board=board, id=item["id"],
            title=item["title"].strip(), url=item["jobUrl"],
            location=_join(item.get("location"), *others, address.get("addressCountry")),
            posted_at=_iso(item.get("publishedAt")),
            remote=bool(item.get("isRemote")),
            description=(item.get("descriptionPlain") or "").strip(),
        ))
    return jobs


def smartrecruiters(company: str, board: str) -> List[Job]:
    base = f"https://api.smartrecruiters.com/v1/companies/{quote(board)}/postings?limit=100&offset="
    first = fetch_json(f"{base}0")
    offsets = range(100, first.get("totalFound", 0), 100)
    with ThreadPoolExecutor(6) as pool:  # large employers have dozens of pages
        pages = [first, *pool.map(lambda offset: fetch_json(f"{base}{offset}"), offsets)]
    jobs: List[Job] = []
    for item in (item for page in pages for item in page["content"]):
        place = item.get("location") or {}
        country = "India" if place.get("country") == "in" else place.get("country")
        jobs.append(Job(
            company=company, platform="smartrecruiters", board=board, id=str(item["id"]),
            title=item["name"].strip(),
            url=f"https://jobs.smartrecruiters.com/{quote(board)}/{item['id']}",
            location=_join(*(place.get("fullLocation") or "").split(",")) or _join(place.get("city"), country),
            posted_at=_iso(item.get("releasedDate")),
            remote=bool(place.get("remote")),
        ))
    return jobs


def smartrecruiters_detail(job: Job) -> str:
    data = fetch_json(
        f"https://api.smartrecruiters.com/v1/companies/{quote(job.board)}/postings/{quote(job.id)}"
    )
    sections = (data.get("jobAd") or {}).get("sections") or {}
    order = ("jobDescription", "qualifications", "additionalInformation", "companyDescription")
    return "\n\n".join(
        html_to_text((sections.get(name) or {}).get("text") or "") for name in order
    ).strip()


class PoliteGate:
    """Keeps requests to Workday slow, and stops when it objects.

    Workday's sites sit behind a bot check. When it steps in, asking again or pretending to
    be a browser would be wrong. Sites in the same server group ("wd5") object together, so
    the whole group is left alone for the rest of the run.
    """

    def __init__(self, seconds_between: float = 0.4) -> None:
        self._seconds = seconds_between
        self._lock, self._next, self._closed = threading.Lock(), 0.0, set()

    def _wait_for_turn(self, group: str) -> None:
        with self._lock:
            start = max(time.monotonic(), self._next)
            self._next = start + self._seconds
        time.sleep(max(0.0, start - time.monotonic()))
        if group in self._closed:
            raise FetchError("the site asked automated visitors to stop; left alone until the next run")

    def fetch_json(self, board: str, url: str, payload: Optional[Any] = None) -> Any:
        group = board.split("/")[0].split(".")[-1]
        self._wait_for_turn(group)
        try:
            return fetch_json(url, payload=payload, retries=0)
        except FetchError as error:
            if error.status in (403, 429):
                self._closed.add(group)
            raise


_workday_gate = PoliteGate()


def _workday_date(text: str, now: datetime) -> Optional[datetime]:
    """Workday lists only say 'Posted 3 Days Ago'; the job's own page has the exact date."""
    text = (text or "").lower()
    if "today" in text:
        return now
    if "yesterday" in text:
        return now - timedelta(days=1)
    match = re.search(r"(\d+)(\+?) days? ago", text)
    if not match:
        return None
    return now - timedelta(days=int(match.group(1)) + (1 if match.group(2) else 0))


LISTERS: Dict[str, Callable[[str, str], List[Job]]] = {
    "greenhouse": greenhouse, "lever": lever, "ashby": ashby, "smartrecruiters": smartrecruiters,
}
_DETAILS: Dict[str, Callable[[Job], str]] = {
    "greenhouse": greenhouse_detail, "smartrecruiters": smartrecruiters_detail,
}


def list_jobs(company: str, platform: str, board: str) -> List[Job]:
    try:
        return LISTERS[platform](company, board)
    except (KeyError, TypeError, AttributeError) as error:
        raise FetchError(f"unexpected {platform} feed format ({error!r})") from error


def load_description(job: Job) -> None:
    if not job.description and job.platform in _DETAILS:
        job.description = _DETAILS[job.platform](job)
