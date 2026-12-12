"""Search several sources at once, dedupe, and rank jobs against a resume."""

from __future__ import annotations

import re
import unicodedata
from itertools import zip_longest
from pathlib import Path

from resume_kit.jobs.arbeitnow import ArbeitnowSource
from resume_kit.jobs.base import Fetch, JobSource, matches_location
from resume_kit.jobs.greenhouse import GreenhouseSource
from resume_kit.jobs.http import JobSourceError
from resume_kit.jobs.lever import LeverSource
from resume_kit.jobs.models import Job, RankedJob, SearchResult
from resume_kit.jobs.remotive import RemotiveSource
from resume_kit.matching import _STOPWORDS, match_job
from resume_kit.schema import Resume

SOURCES: dict[str, type[JobSource]] = {
    s.name: s for s in (RemotiveSource, ArbeitnowSource, GreenhouseSource, LeverSource)
}
DEFAULT_SOURCES = ["remotive", "arbeitnow"]
COMPANY_SOURCES = [n for n, s in SOURCES.items() if s.needs_company]
TITLE_BONUS = 10.0


def build_sources(sources: list[str] | None = None, companies: list[str] | None = None,
                  fetch: Fetch | None = None) -> list[JobSource]:
    """Instantiate sources. A company is 'slug' (tried on every company source selected) or
    'greenhouse:slug' / 'lever:slug' / 'lever:eu:slug'. With companies but no sources, only the
    company sources are used; with neither, DEFAULT_SOURCES."""
    companies = companies or []
    if not sources:
        sources = COMPANY_SOURCES if companies else DEFAULT_SOURCES
    unknown = [s for s in sources if s not in SOURCES]
    if unknown:
        raise ValueError(f"unknown source(s) {unknown}; choose from {list(SOURCES)}")
    out: list[JobSource] = []
    for name in sources:
        cls = SOURCES[name]
        if not cls.needs_company:
            out.append(cls(fetch))
            continue
        for c in companies:
            prefix, _, rest = c.partition(":")
            if prefix in SOURCES and prefix != name:
                continue
            out.append(cls(fetch, company=rest if prefix == name else c))
    if any(SOURCES[n].needs_company for n in sources) and not companies:
        raise ValueError(f"{', '.join(COMPANY_SOURCES)} need --company <board slug>")
    return out


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"\([^)]*\)", " ", text)  # "(m/w/d)", "(Remote)"
    text = re.sub(r"\b(gmbh|inc|ltd|llc|ag|sa|ltda|co)\b", " ", text)
    return " ".join(re.findall(r"[a-z0-9+#]+", text))


def dedupe(jobs: list[Job]) -> list[Job]:
    """Drop repeats of the same posting across sources (normalised title + company); first wins."""
    seen: set[tuple[str, str]] = set()
    out = []
    for j in jobs:
        key = (_norm(j.title), _norm(j.company))
        if key not in seen:
            seen.add(key)
            out.append(j)
    return out


def search_jobs(query: str = "", location: str = "", remote: bool | None = None,
                sources: list[str] | None = None, companies: list[str] | None = None,
                limit: int = 50, fetch: Fetch | None = None) -> SearchResult:
    """Query each source, keep going when one fails (its error goes to `warnings`), interleave the
    sources' results and dedupe."""
    per_source: list[list[Job]] = []
    warnings: list[str] = []
    for src in build_sources(sources, companies, fetch):
        label = f"{src.name}:{src.company}" if src.company else src.name
        try:
            per_source.append(src.search(query, location, remote, limit))
        except (JobSourceError, ValueError, KeyError, TypeError, AttributeError) as e:
            warnings.append(f"{label}: {e}")
    # Interleave (1st of each source, then 2nd, ...) so a small limit isn't filled by one source.
    jobs = [j for group in zip_longest(*per_source) for j in group if j is not None]
    return SearchResult(jobs=dedupe(jobs)[:limit], warnings=warnings)


def _title_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9+#]+", _norm(text)) if w not in _STOPWORDS and len(w) > 1}


def rank_jobs(resume: Resume | str, jobs: list[Job], title: str = "", location: str = "",
              remote: bool | None = None, top: int | None = None) -> list[RankedJob]:
    """Rank jobs by the weighted share of each job's keywords the resume covers (matching.match_job:
    requirements count 3x, nice-to-have 1x, boilerplate and the job's company name not at all).

    Filters: `location` and `remote` drop jobs that don't fit. `title` (defaults to the resume's
    headline) adds TITLE_BONUS when a word of it appears in the job title, e.g. "Backend".
    """
    if not title and isinstance(resume, Resume):
        title = resume.basics.label
    want = _title_words(title)
    ranked = []
    for job in jobs:
        if not matches_location(job, location) or (remote is not None and job.remote != remote):
            continue
        m = match_job(resume, job.text(), company=job.company)
        common = sorted(want & _title_words(job.title))
        score = m.match_pct + (TITLE_BONUS if common else 0.0)
        reasons = [f"resume covers {m.match_pct}% of the job's weighted keywords "
                   f"({len(m.matched)} of {len(m.job_keywords)})"]
        if m.required:
            covered = len(m.required) - len(m.missing_required)
            line = f"required: {covered} of {len(m.required)} covered"
            reasons.append(line + (f"; missing {', '.join(m.missing_required[:8])}" if m.missing_required else ""))
        if common:
            reasons.append(f"title shares {', '.join(common)} with '{title}' (+{TITLE_BONUS:g})")
        elif want:
            reasons.append(f"title has no word of '{title}'")
        other_missing = [k for k in m.missing if k not in m.missing_required]
        if other_missing:
            reasons.append(f"{'also ' if m.missing_required else ''}missing: {', '.join(other_missing[:8])}")
        ranked.append(RankedJob(job=job, score=round(score, 1), match_pct=m.match_pct,
                                matched=m.matched, missing=m.missing, required_pct=m.required_pct,
                                missing_required=m.missing_required, reasons=reasons))
    # Best score first; on a tie, the newest posting first.
    ranked.sort(key=lambda r: (-r.score, -int(r.job.posted.replace("-", "") or 0)))
    return ranked[:top] if top else ranked


def job_to_text(job: Job) -> str:
    """A job as plain text, ready for `resume-kit match` or tailoring a `render --variant`."""
    head = [job.title, " - ".join(x for x in [job.company, job.location] if x)]
    if job.salary:
        head.append(f"Salary: {job.salary}")
    head.append(f"Source: {job.source} {job.url}".rstrip())
    return "\n".join(head) + "\n\n" + job.description + "\n"


def save_job_description(job: Job, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(job_to_text(job), encoding="utf-8")
    return p.resolve()


def load_jobs(data: list | dict) -> list[Job]:
    """Jobs from a list, a SearchResult dict ({"jobs": [...]}) or a ranked list ([{"job": ...}])."""
    items = data.get("jobs", []) if isinstance(data, dict) else data
    return [Job.model_validate(i.get("job", i) if isinstance(i, dict) else i) for i in items]
