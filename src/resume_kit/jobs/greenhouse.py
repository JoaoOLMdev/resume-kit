"""Greenhouse: a company's public job board.

API: GET https://boards-api.greenhouse.io/v1/boards/<board_token>/jobs?content=true  (no key)
The board token is the slug in the company's careers URL (boards.greenhouse.io/<token>).
`content` is entity-escaped HTML ('&lt;p&gt;'); html_to_text unescapes it.
Docs: https://developers.greenhouse.io/job-board.html (now docs.greenhouse.io/job-board.html)
Terms (checked 2026-12): the Job Board API is public and meant for displaying a company's jobs;
"Requests may be rate limited", no numbers given. One request per company, spaced 1 s apart.
"""

from __future__ import annotations

from resume_kit.jobs.base import JobSource, apply_filters, is_remote_text, iso_date
from resume_kit.jobs.http import JobSourceError, html_to_text
from resume_kit.jobs.models import Job

URL = "https://boards-api.greenhouse.io/v1/boards/{company}/jobs"


class GreenhouseSource(JobSource):
    name = "greenhouse"
    needs_company = True

    def search(self, query="", location="", remote=None, limit=50) -> list[Job]:
        try:
            data = self.get(URL.format(company=self.company), {"content": "true"})
        except JobSourceError as e:
            if "HTTP 404" in str(e):
                raise JobSourceError(f"no Greenhouse board named '{self.company}'") from e
            raise
        raw = data.get("jobs", [])
        # Not every job carries company_name: reuse the board's, else title-case the slug.
        company = next((j["company_name"] for j in raw if j.get("company_name")),
                       self.company.replace("-", " ").title())
        jobs = [self._job(j, company) for j in raw]
        return apply_filters(jobs, query, location, remote, limit)

    def _job(self, j: dict, company: str) -> Job:
        location = (j.get("location") or {}).get("name", "")
        offices = [o.get("name", "") for o in j.get("offices") or []]
        return Job(
            id=f"greenhouse:{self.company}:{j.get('id', '')}",
            title=j.get("title", ""),
            company=j.get("company_name") or company,
            location=location,
            remote=is_remote_text(location, *offices),
            url=j.get("absolute_url", ""),
            description=html_to_text(j.get("content", "")),
            posted=iso_date(j.get("updated_at")),
            source="greenhouse",
            tags=[d.get("name", "") for d in j.get("departments") or [] if d.get("name")],
        )
