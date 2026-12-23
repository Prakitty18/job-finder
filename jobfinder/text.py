import html
import re
from html.parser import HTMLParser
from typing import Iterable, Optional

_BLOCK_TAGS = {"p", "div", "li", "ul", "ol", "br", "h1", "h2", "h3", "h4", "h5", "tr", "section"}


class _Stripper(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(value: str, escaped: bool = False) -> str:
    """Plain text from HTML. Greenhouse escapes its HTML once more, hence `escaped`."""
    if not value:
        return ""
    stripper = _Stripper()
    stripper.feed(html.unescape(value) if escaped else value)
    stripper.close()
    text = "".join(stripper.parts).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def normalize(value: str) -> str:
    """Lower-case words separated by single spaces, so 'AI/ML Engineer' == 'ai ml engineer'."""
    value = re.sub(r"['’]", "", value.lower())  # "Founder's Office" == "Founders Office"
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", value).split())


def first_phrase(text: str, phrases: Iterable[str]) -> Optional[str]:
    """First phrase found in `text` as whole words (a plural 's' is allowed)."""
    haystack = normalize(text)
    for phrase in phrases:
        needle = normalize(str(phrase))
        if needle and re.search(rf"(?<!\S){re.escape(needle)}s?(?!\S)", haystack):
            return str(phrase)
    return None
