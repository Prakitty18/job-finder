"""Small HTTP helper: gzip, timeouts and a few retries, using only the standard library."""
import gzip
import json
import time
import urllib.error
import urllib.request
from typing import Any, Optional, Tuple

USER_AGENT = "job-finder/0.1"
MAX_BYTES = 40_000_000


class FetchError(Exception):
    status: Optional[int] = None  # the HTTP code, when the site did answer


def _failure(reason: str, status: Optional[int]) -> FetchError:
    error = FetchError(reason)
    error.status = status
    return error


def _asked_to_wait(error: urllib.error.HTTPError) -> float:
    """How long a "too many requests" answer asks us to wait, within reason."""
    asked = (error.headers.get("Retry-After") or "") if error.headers else ""
    return min(int(asked), 30) if asked.isdigit() else 5


def fetch(url: str, timeout: int = 25, retries: int = 2, payload: Optional[Any] = None) -> Tuple[str, str]:
    """Return (body text, final URL). Sends `payload` as JSON if given. Raises FetchError."""
    if not url.lower().startswith(("http://", "https://")):
        raise FetchError(f"not a web address: {url}")
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, headers=headers, data=data)
    status = None
    for attempt in range(retries + 1):
        pause = 1.5 * (attempt + 1)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read(MAX_BYTES)
                if response.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return body.decode("utf-8", errors="replace"), response.geturl()
        except urllib.error.HTTPError as error:
            reason, status = f"HTTP {error.code}", error.code
            pause = _asked_to_wait(error) if error.code == 429 else pause
            if error.code != 429 and error.code < 500:
                raise _failure(reason, status) from error
        except (OSError, EOFError) as error:  # URLError, timeouts, resets, broken gzip
            reason = str(getattr(error, "reason", error)) or type(error).__name__
        if attempt < retries:
            time.sleep(pause)
    raise _failure(reason, status)


def fetch_json(url: str, payload: Optional[Any] = None, timeout: int = 25, retries: int = 2) -> Any:
    body, _ = fetch(url, timeout=timeout, retries=retries, payload=payload)
    try:
        return json.loads(body)
    except ValueError as error:
        raise FetchError("the feed did not return JSON") from error
