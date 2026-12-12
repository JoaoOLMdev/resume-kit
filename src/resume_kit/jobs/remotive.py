"""Remotive: remote jobs.

API: GET https://remotive.com/api/remote-jobs?search=&category=&company_name=&limit=  (no key)
Docs: https://remotive.com/remote-jobs/api and https://github.com/remotive-com/remote-jobs-api
Terms (checked 2026-12): link back to the job's Remotive URL and mention Remotive as the source;
jobs are delayed by 24 hours; "we advise max. 4 times a day" and more than 2 requests a minute
are blocked (http.HOST_INTERVALS spaces requests 30 s apart); don't resubmit the jobs to
third-party job sites. Every Job keeps the Remotive `url` and `source="remotive"`.
"""

from __future__ import annotations

from resume_kit.jobs.base import JobSource, apply_filters, iso_date
from resume_kit.jobs.http import html_to_text
from resume_kit.jobs.models import Job

URL = "https://remotive.com/api/remote-jobs"


class RemotiveSource(JobSource):
    name = "remotive"

    def search(self, query="", location="", remote=None, limit=50) -> list[Job]:
        if remote is False:
            return []  # every Remotive job is remote
        data = self.get(URL, {"search": query, "limit": max(limit * 3, 50)})
        jobs = [self._job(j) for j in data.get("jobs", [])]
        # The API already searched title+description; re-check so results are consistent.
        return apply_filters(jobs, query, location, None, limit)

    @staticmethod
    def _job(j: dict) -> Job:
        return Job(
            id=f"remotive:{j.get('id', '')}",
            title=j.get("title", ""),
            company=j.get("company_name", ""),
            location=j.get("candidate_required_location", "") or "Worldwide",
            remote=True,
            url=j.get("url", ""),
            description=html_to_text(j.get("description", "")),
            posted=iso_date(j.get("publication_date")),
            source="remotive",
            salary=j.get("salary", "") or "",
            tags=[t for t in [*(j.get("tags") or []), j.get("category", ""), j.get("job_type", "")] if t],
        )
