"""The only place in resume-kit that makes network requests.

Plain urllib (no extra dependency), a generic User-Agent with no personal data, a timeout on every
request and a per-host minimum interval between requests (polite rate limiting, in-process).
"""

from __future__ import annotations

import json
import re
import time
from html import unescape
from html.parser import HTMLParser
from typing import Any, ClassVar
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from resume_kit import __version__

USER_AGENT = f"resume-kit/{__version__} (open-source job search tool)"
TIMEOUT = 20.0
DEFAULT_INTERVAL = 1.0
# Seconds between two requests to the same host. Remotive blocks more than 2 requests a minute.
HOST_INTERVALS = {"remotive.com": 30.0}

_last_request: dict[str, float] = {}


class JobSourceError(RuntimeError):
    """A source could not be reached or answered with an error."""


def _wait_for_host(host: str, clock=time.monotonic, sleep=time.sleep) -> None:
    interval = HOST_INTERVALS.get(host.removeprefix("www."), DEFAULT_INTERVAL)
    last = _last_request.get(host)
    if last is not None:
        wait = interval - (clock() - last)
        if wait > 0:
            sleep(wait)
    _last_request[host] = clock()


def get_json(url: str, params: dict[str, Any] | None = None, timeout: float = TIMEOUT) -> Any:
    """GET a JSON document. Raises JobSourceError with a readable message on any failure."""
    clean = {k: v for k, v in (params or {}).items() if v not in (None, "")}
    full = f"{url}?{urlencode(clean)}" if clean else url
    _wait_for_host(urlsplit(full).hostname or "")
    req = Request(full, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as e:
        raise JobSourceError(f"HTTP {e.code} from {url}") from e
    except (URLError, TimeoutError, OSError) as e:
        raise JobSourceError(f"could not reach {url}: {getattr(e, 'reason', e)}") from e
    except json.JSONDecodeError as e:
        raise JobSourceError(f"{url} did not return JSON") from e


_TAG = re.compile(r"</?[a-zA-Z][^<>]*>")
_ESCAPED_TAG = re.compile(r"&lt;/?[a-zA-Z]")


class _TextExtractor(HTMLParser):
    _BLOCK: ClassVar[set[str]] = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self._BLOCK:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")

    def handle_endtag(self, tag):
        if tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(html: str) -> str:
    """Strip HTML to plain text, keeping paragraphs and list items on their own lines.
    Handles entity-escaped HTML too (Greenhouse sends '&lt;p&gt;...')."""
    if not html:
        return ""
    text = html
    # Escaped HTML can be mixed with real tags (Arbeitnow appends a real "<p>" footer to an
    # escaped body), so strip again while the text still holds tags.
    for _ in range(4):
        if not _TAG.search(text):
            if not _ESCAPED_TAG.search(text):
                break
            text = unescape(text)
            continue
        p = _TextExtractor()
        p.feed(text)
        p.close()
        text = "".join(p.parts)
    text = text.replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
