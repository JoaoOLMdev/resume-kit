"""Job search over free public job APIs that need no key (Remotive, Arbeitnow, and public
Greenhouse/Lever company boards), then ranking against a resume with matching.match_job.

This subpackage is the only part of resume-kit that makes network requests, and only to those
APIs (see each source's docstring for its terms). Still no LLM calls.
"""

from resume_kit.jobs.base import JobSource
from resume_kit.jobs.http import JobSourceError, html_to_text
from resume_kit.jobs.models import Job, RankedJob, SearchResult
from resume_kit.jobs.search import (
    SOURCES,
    dedupe,
    job_to_text,
    load_jobs,
    rank_jobs,
    save_job_description,
    search_jobs,
)

__all__ = [
    "SOURCES", "Job", "JobSource", "JobSourceError", "RankedJob", "SearchResult", "dedupe",
    "html_to_text", "job_to_text", "load_jobs", "rank_jobs", "save_job_description", "search_jobs",
]
