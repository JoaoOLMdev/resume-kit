"""The JobSource interface and the filters every source shares."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from resume_kit.jobs import http
from resume_kit.jobs.models import Job

Fetch = Callable[..., Any]  # (url, params) -> parsed JSON

# Locations that mean "anyone can apply from anywhere": they pass any location filter.
_ANYWHERE = {"", "anywhere", "worldwide", "global", "remote", "remote worldwide"}


class JobSource(ABC):
    """A public job API. Subclasses set `name` and implement `search`.

    `fetch` defaults to `http.get_json`; tests pass a fake so nothing hits the network.
    """

    name: str = ""
    needs_company = False  # True for per-company ATS boards (Greenhouse, Lever)

    def __init__(self, fetch: Fetch | None = None, company: str = "") -> None:
        self._fetch = fetch
        self.company = company
        if self.needs_company and not company:
            raise ValueError(f"the {self.name} source needs a company board slug (--company)")

    def get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        return (self._fetch or http.get_json)(url, params)

    @abstractmethod
    def search(self, query: str = "", location: str = "", remote: bool | None = None,
               limit: int = 50) -> list[Job]:
        """Return up to `limit` jobs matching the query and filters."""


def matches_query(job: Job, query: str) -> bool:
    """Every word of the query appears in the title, tags or description (case-insensitive)."""
    words = re.findall(r"[\w+#.]+", query.lower())
    hay = job.text().lower()
    return all(w in hay for w in words)


def matches_location(job: Job, location: str) -> bool:
    if not location:
        return True
    loc = job.location.lower().strip()
    return location.lower() in loc or (job.remote and loc in _ANYWHERE)


def apply_filters(jobs: list[Job], query: str, location: str, remote: bool | None,
                  limit: int) -> list[Job]:
    out = [j for j in jobs if matches_query(j, query) and matches_location(j, location)
           and (remote is None or j.remote == remote)]
    return out[:limit]


def is_remote_text(*texts: str) -> bool:
    return any("remote" in (t or "").lower() for t in texts)


def iso_date(value: Any) -> str:
    """Unix seconds, Unix milliseconds or an ISO timestamp -> 'YYYY-MM-DD' ('' if unknown)."""
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)):
        secs = value / 1000 if value > 1e11 else value
        return datetime.fromtimestamp(secs, tz=timezone.utc).date().isoformat()
    m = re.match(r"\d{4}-\d{2}-\d{2}", str(value))
    return m.group(0) if m else ""
