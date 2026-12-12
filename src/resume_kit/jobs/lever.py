"""Lever: a company's public postings.

API: GET https://api.lever.co/v0/postings/<company>?mode=json  (no key)
The company slug is the one in jobs.lever.co/<company>. For an EU-hosted board (api.eu.lever.co)
pass "eu:<company>" as the company.
Docs: https://github.com/lever/postings-api
Terms (checked 2026-12): published postings are public ("These jobs may be scraped by third
parties"); the only stated rate limit is for application POSTs, which resume-kit never sends.
One request per company, spaced 1 s apart.
"""

from __future__ import annotations

from resume_kit.jobs.base import JobSource, apply_filters, is_remote_text, iso_date
from resume_kit.jobs.http import JobSourceError, html_to_text
from resume_kit.jobs.models import Job

BASES = {"": "https://api.lever.co/v0/postings/", "eu": "https://api.eu.lever.co/v0/postings/"}


class LeverSource(JobSource):
    name = "lever"
    needs_company = True

    def search(self, query="", location="", remote=None, limit=50) -> list[Job]:
        region, _, slug = self.company.rpartition(":")
        try:
            data = self.get(BASES.get(region, BASES[""]) + slug, {"mode": "json"})
        except JobSourceError as e:
            if "HTTP 404" in str(e):
                raise JobSourceError(f"no Lever board named '{slug}'") from e
            raise
        if isinstance(data, dict):  # {"ok": false, "error": "Document not found"}
            raise JobSourceError(f"no Lever board named '{slug}': {data.get('error', data)}")
        jobs = [self._job(j, slug) for j in data]
        return apply_filters(jobs, query, location, remote, limit)

    @staticmethod
    def _job(j: dict, slug: str) -> Job:
        cat = j.get("categories") or {}
        location = cat.get("location", "") or ", ".join(cat.get("allLocations") or [])
        parts = [j.get("descriptionPlain") or html_to_text(j.get("description", ""))]
        for lst in j.get("lists") or []:
            parts += [lst.get("text", ""), html_to_text(lst.get("content", ""))]
        parts.append(j.get("additionalPlain") or html_to_text(j.get("additional", "")))
        return Job(
            id=f"lever:{slug}:{j.get('id', '')}",
            title=j.get("text", ""),
            company=slug.replace("-", " ").title(),
            location=location,
            remote=j.get("workplaceType") == "remote" or is_remote_text(location),
            url=j.get("hostedUrl", ""),
            description="\n\n".join(p.strip() for p in parts if p and p.strip()),
            posted=iso_date(j.get("createdAt")),
            source="lever",
            salary=_salary(j),
            tags=[t for t in [cat.get("team"), cat.get("department"), cat.get("commitment")] if t],
        )


def _salary(j: dict) -> str:
    if j.get("salaryDescriptionPlain"):
        return j["salaryDescriptionPlain"].strip()
    r = j.get("salaryRange") or {}
    if not r.get("min") and not r.get("max"):
        return ""
    span = "-".join(f"{v:,}" for v in (r.get("min"), r.get("max")) if v)
    interval = (r.get("interval") or "").replace("-", " ")
    return " ".join(x for x in [r.get("currency", ""), span, interval] if x)
