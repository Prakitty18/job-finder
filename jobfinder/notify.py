"""Send new jobs to your Telegram chat."""
import html
import os
from typing import Any, Dict, List, Optional

from .net import FetchError, fetch_json

MAX_LENGTH = 4000  # Telegram refuses messages over 4096 characters
MAX_JOBS = 15  # the rest are in the sheet


class NotifyError(Exception):
    pass


def _entry(row: Dict[str, Any]) -> str:
    esc = lambda value: html.escape(str(value or ""))
    return (
        f"<b>{esc(row['score'])}</b> · <a href=\"{html.escape(str(row['link']), quote=True)}\">{esc(str(row['title'])[:150])}</a>\n"
        f"{esc(row['company'])} · {esc(str(row['location'])[:150])} · <i>{esc(row['fits'])}</i>"
    )


def build_messages(rows: List[Dict[str, Any]], sheet_link: Optional[str]) -> List[str]:
    """Best jobs first, split into as many messages as Telegram's size limit needs."""
    rows = sorted(rows, key=lambda row: -float(row["score"]))
    parts = [f"🎯 <b>{len(rows)} new job{'' if len(rows) == 1 else 's'}</b>"]
    parts += [_entry(row) for row in rows[:MAX_JOBS]]
    if len(rows) > MAX_JOBS:
        parts.append(f"…and {len(rows) - MAX_JOBS} more in the sheet.")
    if sheet_link:
        parts.append(f"<a href=\"{html.escape(sheet_link, quote=True)}\">Open the sheet</a>")
    messages = [parts[0]]
    for part in parts[1:]:
        if len(messages[-1]) + len(part) + 2 > MAX_LENGTH:
            messages.append(part)
        else:
            messages[-1] += f"\n\n{part}"
    return messages


class Telegram:
    def __init__(self, token: str, chat_id: str) -> None:
        self._url, self._chat_id = f"https://api.telegram.org/bot{token}/sendMessage", chat_id

    def send(self, message: str) -> None:
        payload = {"chat_id": self._chat_id, "text": message, "parse_mode": "HTML", "disable_web_page_preview": True}
        try:
            fetch_json(self._url, payload=payload)
        except FetchError as error:
            raise NotifyError(f"Telegram did not accept the message ({error}); it will be tried again next run") from error


def open_telegram() -> Optional[Telegram]:
    token, chat_id = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    return Telegram(token, chat_id) if token and chat_id else None
