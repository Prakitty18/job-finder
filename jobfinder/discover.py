"""Work out which hiring platform a company uses, starting from its website."""
import html
import re
from html.parser import HTMLParser
from typing import List, NamedTuple, Optional, Tuple
from urllib.parse import unquote, urljoin, urlparse

from .net import FetchError, fetch
from .sources import list_jobs

_BOARD = r"([A-Za-z0-9][\w.%-]*)"
_PATTERNS: Tuple[Tuple[str, str], ...] = (
    ("greenhouse", r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/embed/job_(?:board|app)(?:/js)?\?(?:[^\"'\s]*&)?for=" + _BOARD),
    ("greenhouse", r"boards-api\.greenhouse\.io/v1/boards/" + _BOARD),
    ("greenhouse", r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?!embed\b)" + _BOARD),
    ("lever", r"api\.lever\.co/v0/postings/" + _BOARD),
    ("lever", r"jobs\.lever\.co/" + _BOARD),
    ("ashby", r"api\.ashbyhq\.com/posting-api/job-board/" + _BOARD),
    ("ashby", r"jobs\.ashbyhq\.com/(?!api\b|_next\b)" + _BOARD),
    ("smartrecruiters", r"api\.smartrecruiters\.com/v1/companies/" + _BOARD),
    ("smartrecruiters", r"(?:careers|jobs)\.smartrecruiters\.com/(?!oneclick-ui\b|sr-jobs\b)" + _BOARD),
)
_WORKDAY = re.compile(r"([\w-]+\.wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?(?!wday\b)([\w-]+)")
_CAREER_WORDS = re.compile(r"career|job|join[-_ ]?us|work[-_ ]?with[-_ ]?us|hiring|opening|vacanc", re.IGNORECASE)
_MAX_PAGES = 8


class Board(NamedTuple):
    platform: str
    id: str
    found_on: str
    open_jobs: int


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: List[Tuple[str, str]] = []
        self._href: Optional[str] = None
        self._text = ""

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href, self._text = dict(attrs).get("href"), ""

    def handle_data(self, data):
        self._text += data

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            self.links.append((self._href, self._text.strip()))
            self._href = None


def boards_in(page: str) -> List[Tuple[str, str]]:
    page = html.unescape(page).replace("\\/", "/")
    found: List[Tuple[str, str]] = []
    for platform, pattern in _PATTERNS:
        for match in re.finditer(pattern, page):
            pair = (platform, unquote(match.group(1)).rstrip("."))
            if pair not in found:
                found.append(pair)
    for match in _WORKDAY.finditer(page):
        pair = ("workday", f"{match.group(1)}/{match.group(2)}")
        if pair not in found:
            found.append(pair)
    return found


def career_links(page: str, base: str) -> List[str]:
    parser = _Links()
    parser.feed(page)
    urls: List[str] = []
    for href, text in parser.links:
        url = urljoin(base, href).split("#")[0]
        # Ignore the query string: tracking tags such as utm_content=careers are not careers pages.
        if _CAREER_WORDS.search(url.split("?")[0]) or (len(text) < 40 and _CAREER_WORDS.search(text)):
            if urlparse(url).scheme in ("http", "https") and url not in urls:
                urls.append(url)
    return urls


def discover(website: str) -> Tuple[Optional[Board], List[str]]:
    """Follow careers links from `website`. Returns (board or None, pages that were read)."""
    if "://" not in website:
        website = f"https://{website}"
    root = "{0.scheme}://{0.netloc}".format(urlparse(website))
    queue = [website, f"{root}/careers", f"{root}/jobs"]
    seen, read = set(), []
    while queue and len(seen) < _MAX_PAGES:
        url = queue.pop(0)
        if url.rstrip("/") in seen:
            continue
        seen.add(url.rstrip("/"))
        # The link itself may already be a job board.
        candidates = [(pair, url) for pair in boards_in(url)]
        try:
            page, final_url = fetch(url, timeout=15, retries=0)
        except FetchError:
            page, final_url = "", url
        else:
            read.append(final_url)
        candidates += [(pair, final_url) for pair in boards_in(f"{final_url}\n{page}")]
        for (platform, board), source in candidates:
            try:
                jobs = list_jobs(board, platform, board)
            except FetchError:
                continue
            if jobs:
                return Board(platform, board, source, len(jobs)), read
        links = [link for link in career_links(page, final_url) if link.rstrip("/") not in seen]
        queue = links[:4] + queue
    return None, read
