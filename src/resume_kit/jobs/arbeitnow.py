"""Arbeitnow: job board API (mostly Europe/Germany, many remote jobs).

API: GET https://www.arbeitnow.com/api/job-board-api?page=N  (no key, 300 jobs a page,
`links.next` is null on the last page). No search parameter: the query, location and remote
filters run here on the returned jobs.
Docs: https://www.arbeitnow.com/blog/job-board-api
Terms (checked 2026-12): free, no stated rate limit or attribution rule; commercial use of the API
needs an agreement with Arbeitnow (personal job search is fine). Requests are spaced 1 s apart.
"""

from __future__ import annotations

from resume_kit.jobs.base import JobSource, apply_filters, iso_date
from resume_kit.jobs.http import html_to_text
from resume_kit.jobs.models import Job

URL = "https://www.arbeitnow.com/api/job-board-api"


class ArbeitnowSource(JobSource):
    name = "arbeitnow"
    max_pages = 3  # 900 jobs at most per search: be polite

    def search(self, query="", location="", remote=None, limit=50) -> list[Job]:
        found: list[Job] = []
        for page in range(1, self.max_pages + 1):
            data = self.get(URL, {"page": page})
            found += apply_filters([self._job(j) for j in data.get("data", [])],
                                   query, location, remote, limit)
            if len(found) >= limit or not (data.get("links") or {}).get("next"):
                break
        return found[:limit]

    @staticmethod
    def _job(j: dict) -> Job:
        return Job(
            id=f"arbeitnow:{j.get('slug', '')}",
            title=j.get("title", ""),
            company=j.get("company_name", ""),
            location=j.get("location", ""),
            remote=bool(j.get("remote")),
            url=j.get("url", ""),
            description=html_to_text(j.get("description", "")),
            posted=iso_date(j.get("created_at")),
            source="arbeitnow",
            tags=[*(j.get("tags") or []), *(j.get("job_types") or [])],
        )
