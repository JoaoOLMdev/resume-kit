"""MCP server: exposes resume-kit to any MCP-capable agent (Claude Code, Claude Desktop, Cursor, ...).

Run:  resume-kit-mcp            (stdio transport)
The agent does the reasoning and writing; these tools do parsing, validation, scoring and rendering.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from resume_kit import career, render
from resume_kit.matching import match_job as _match_job
from resume_kit.parsers import parse_file
from resume_kit.prompts import load_prompt
from resume_kit.schema import Resume, json_schema
from resume_kit.scoring import score_resume as _score_resume
from resume_kit.scoring import score_text
from resume_kit.scoring.rules import check_bullet

try:
    from mcp.server.mcpserver import MCPServer
except ImportError as exc:  # pragma: no cover
    raise SystemExit("The MCP server needs the 'mcp' extra: pip install 'resume-kit[mcp]'") from exc

mcp = MCPServer(
    "resume-kit",
    instructions=(
        "Tools to parse, score, tailor and render resumes and LinkedIn profiles. Typical flow: "
        "parse_resume -> (if no structured resume returned) fill get_resume_schema from raw_text -> "
        "validate_resume -> score_resume -> rewrite weak parts with the user -> check_bullets on your "
        "rewrites -> match_job if there is a job description -> save_resume / render_resume. "
        "Never invent achievements, numbers, employers or skills: ask the user."
    ),
)


def _load(resume: dict[str, Any] | str) -> Resume:
    """Accept a resume object, a JSON string, or a path to a .json file."""
    if isinstance(resume, str):
        p = Path(resume)
        resume = json.loads(p.read_text(encoding="utf-8")) if p.suffix == ".json" and p.exists() else json.loads(resume)
    return Resume.model_validate(resume)


@mcp.tool()
def parse_resume(path: str) -> dict:
    """Read a resume or LinkedIn export (.pdf, .docx, .txt, .md, or LinkedIn data .zip).

    Returns raw_text, detected sections, warnings, and - for LinkedIn exports - an already
    structured `resume`. For other files `resume` is null: structure raw_text yourself using
    get_resume_schema, then call validate_resume.
    """
    return parse_file(path).model_dump()


@mcp.tool()
def get_resume_schema() -> dict:
    """JSON Schema (JSON Resume based) to fill when structuring a resume."""
    return json_schema()


@mcp.tool()
def validate_resume(resume: dict[str, Any]) -> dict:
    """Check a resume object against the schema. Returns {valid, errors, resume (normalised)}."""
    try:
        return {"valid": True, "errors": [], "resume": Resume.model_validate(resume).model_dump()}
    except ValidationError as e:
        return {"valid": False, "errors": [f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors()]}


@mcp.tool()
def score_resume(resume: dict[str, Any] | str) -> dict:
    """Score a structured resume (object, JSON string or .json path): 0-100 score, per-category
    scores, stats, and a prioritised list of issues with their location and fix hints."""
    report = _score_resume(_load(resume))
    return {"summary": report.summary(), **report.model_dump()}


@mcp.tool()
def score_raw_text(text: str) -> dict:
    """Quick ATS/readability checks on raw resume text, before it is structured."""
    report = score_text(text)
    return {"summary": report.summary(), **report.model_dump()}


@mcp.tool()
def check_bullets(bullets: list[str]) -> list[dict]:
    """Check achievement bullets (e.g. your proposed rewrites) for weak openers, missing metrics,
    first person, length and buzzwords. An empty `issues` list means the bullet passes."""
    return [{"bullet": b, "issues": [i.model_dump() for i in check_bullet(f"bullet[{n}]", b)]}
            for n, b in enumerate(bullets)]


@mcp.tool()
def match_job(resume: dict[str, Any] | str, job_description: str, extra_terms: list[str] | None = None,
              company: str = "") -> dict:
    """Compare a resume with a job description: weighted match %, matched and missing keywords,
    and the ad's required / nice-to-have keywords (missing_required first to discuss). Pass the
    hiring `company` so its name isn't reported as missing.
    Only add missing keywords the candidate really has: confirm with the user."""
    return _match_job(_load(resume), job_description, extra_terms, company=company).model_dump()


@mcp.tool()
def save_resume(resume: dict[str, Any], path: str) -> str:
    """Validate and save a resume as JSON (keep it as the source of truth between sessions)."""
    r = Resume.model_validate(resume)
    Path(path).write_text(r.model_dump_json(indent=2), encoding="utf-8")
    return str(Path(path).resolve())


@mcp.tool()
def render_resume(resume: dict[str, Any] | str, output_path: str | None = None,
                  fmt: Literal["html", "md", "pdf"] = "pdf", template: str = "classic",
                  lang: Literal["auto", "en", "pt", "es"] = "auto", variant: str = "") -> str:
    """Render a resume to an ATS-safe PDF, HTML or Markdown file. Headings and dates follow `lang`
    ('auto' detects the resume's language). PDF uses Playwright or an installed Chrome/Edge.
    Omit output_path for the final version: it goes to output/<name>/ with the resume JSON beside it.
    Pass `variant` for a tailored version, named after the target technology (e.g. 'laravel', 'react'),
    not the company: one variant serves every job for that stack. The general version is kept."""
    r = _load(resume)
    if output_path is None:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", render.PageFitWarning)
            saved = str(render.publish(r, fmt, lang, template, variant=variant))
        return "\n".join([saved, *(f"Warning: {w.message}" for w in caught)])
    out = Path(output_path)
    if fmt == "pdf":
        return str(render.to_pdf(r, out, template, lang).resolve())
    out.write_text(render.to_markdown(r, lang) if fmt == "md" else render.to_html(r, template, lang), encoding="utf-8")
    return str(out.resolve())


@mcp.tool()
def compare_resumes(before: dict[str, Any] | str, after: dict[str, Any] | str) -> dict:
    """Compare two versions of a resume (objects, JSON strings or .json paths), e.g. before and
    after a rewrite: score and per-category deltas, numbers that disappeared (with where they were),
    numbers added, issues fixed and new ones. Put back every real number listed in lost_numbers."""
    from resume_kit.scoring import compare_resumes as _compare

    report = _compare(_load(before), _load(after))
    return {"summary": report.summary(), **report.model_dump()}


@mcp.tool()
def check_page_fit(resume: dict[str, Any] | str, pdf_path: str, max_pages: int | None = None) -> dict:
    """Count the pages of a rendered resume PDF against the limit: 1 page under 10 years of
    experience, 2 from there on (or `max_pages`). Returns {pages, max_pages, fits, message}."""
    return render.page_fit(_load(resume), pdf_path, max_pages)


@mcp.tool()
def score_linkedin(profile: dict[str, Any] | str | None = None, target_role: str | None = None,
                   job_texts: list[str] | None = None, vault: str | bool | None = None,
                   import_to_vault: bool = False) -> dict:
    """Score a LinkedIn profile section by section against LinkedIn's limits and practices.
    `profile`: a LinkedIn Profile.pdf / data-export .zip path, a profile or resume .json path, or the
    object itself; omit it to score the profile built from the career vault. Returns per-section
    scores, issues with hints, and `question`s to ask the user (never fill those gaps with guesses).
    Pass target_role and/or job_texts for keyword coverage. `vault` (a folder, or true for the
    default vault) adds 'consistency' issues: facts on the resume but missing on LinkedIn and the
    reverse. `import_to_vault` merges a LinkedIn PDF/zip into the vault and returns its conflicts."""
    from resume_kit.linkedin import coerce_profile, load_profile, profile_from_vault
    from resume_kit.linkedin import score_linkedin as _score_li

    is_file = isinstance(profile, str) and Path(profile).suffix.lower() in {".pdf", ".zip", ".json"} and Path(profile).exists()
    v = None
    if vault not in (None, False) or profile is None or import_to_vault:
        v = career.Vault.load(None if vault is True or vault is None else vault)
    if profile is None:
        p = profile_from_vault(v)
    else:
        p = load_profile(profile) if is_file else coerce_profile(profile)
    report = _score_li(p, target_role, job_texts, vault=v)
    out = {"summary": report.summary(), "profile": p.model_dump(), **report.model_dump()}
    if import_to_vault:
        if not is_file or Path(profile).suffix.lower() not in {".pdf", ".zip"}:
            raise ValueError("import_to_vault needs a LinkedIn Profile.pdf or data-export .zip path")
        imported = career.import_linkedin(v, parse_file(profile), ref=Path(profile).name)
        v.save()
        out["import"] = {"summary": imported.summary(), **imported.model_dump()}
    return out


@mcp.tool()
def draft_linkedin_sections(resume: dict[str, Any] | str | None = None, target_role: str | None = None,
                            lang: Literal["auto", "en", "pt", "es"] = "auto",
                            vault: str | bool | None = None) -> dict:
    """Draft LinkedIn sections, deterministically: headline candidates, an About skeleton with
    bracketed slots, hook candidates, skills and top skills, role descriptions, and the questions it
    couldn't answer. From a `resume`, or from the career vault (omit resume, or pass `vault`: a folder
    or true): then it also returns each entry's story and the metrics, split into verified and
    unverified (ask before using unverified ones). Rewrite it with the user, then score_linkedin."""
    from resume_kit.linkedin import draft_from_vault, linkedin_from_resume

    if resume is None or vault:
        return draft_from_vault(career.Vault.load(None if vault in (None, True) else vault), target_role, lang).model_dump()
    return linkedin_from_resume(_load(resume), target_role, lang).model_dump()


@mcp.prompt()
def guidelines() -> str:
    """Resume-writing rules shared by all workflows."""
    return load_prompt("guidelines")


@mcp.prompt()
def improve_resume(path: str) -> str:
    """Step-by-step workflow to review and improve a resume."""
    return load_prompt("improve_resume").replace("{{path}}", path)


@mcp.prompt()
def tailor_to_job(resume_path: str, job_description: str) -> str:
    """Tailor a resume to a specific job description."""
    return (load_prompt("tailor_to_job").replace("{{resume_path}}", resume_path)
            .replace("{{job_description}}", job_description))


@mcp.prompt()
def optimize_linkedin(path: str) -> str:
    """Improve a LinkedIn profile section by section (score -> questions -> rewrite -> re-score)."""
    return load_prompt("optimize_linkedin").replace("{{path}}", path)


# --- jobs: search free public job APIs and rank them against a resume -------------------------

def _jobs_arg(jobs: list[dict[str, Any]] | dict[str, Any] | str):
    from resume_kit.jobs import load_jobs

    if isinstance(jobs, str):
        jobs = json.loads(Path(jobs).read_text(encoding="utf-8") if Path(jobs).exists() else jobs)
    return load_jobs(jobs)


@mcp.tool()
def search_jobs(query: str = "", location: str = "", remote: bool | None = None,
                sources: list[str] | None = None, companies: list[str] | None = None,
                limit: int = 30) -> dict:
    """Search free public job APIs (no key): remotive, arbeitnow, and public company boards on
    greenhouse / lever (pass `companies` board slugs, e.g. ["acmewidgets", "lever:bluefinch"]).
    Default sources: remotive + arbeitnow. Returns {jobs, warnings}; a failing source only adds a
    warning. Credit the source and keep each job's url when showing results (Remotive's terms)."""
    from resume_kit.jobs import search_jobs as _search

    return _search(query, location, remote, sources, companies, limit).model_dump()


@mcp.tool()
def rank_jobs(resume: dict[str, Any] | str, jobs: list[dict[str, Any]] | dict[str, Any] | str,
              title: str = "", location: str = "", remote: bool | None = None, top: int = 10) -> list[dict]:
    """Rank jobs (search_jobs output, a list of jobs, or a path to a saved jobs JSON) against a
    resume. Score = weighted % of the job's keywords the resume covers (match_job: requirements
    count 3x, nice-to-have 1x) + a bonus when the job title shares a word with `title` (default:
    the resume headline). Each result has matched, missing, missing_required and plain-language
    reasons."""
    from resume_kit.jobs import rank_jobs as _rank

    return [r.model_dump() for r in _rank(_load(resume), _jobs_arg(jobs), title, location, remote, top)]


@mcp.tool()
def save_job_description(job: dict[str, Any], path: str) -> str:
    """Save one job (from search_jobs/rank_jobs) as a text file, to tailor a resume to it
    (tailor_to_job prompt, match_job, render_resume with a `variant`)."""
    from resume_kit.jobs import load_jobs
    from resume_kit.jobs import save_job_description as _save

    return str(_save(load_jobs([job])[0], path))


@mcp.prompt()
def find_jobs(resume_path: str, query: str = "", location: str = "") -> str:
    """Find and rank jobs that fit a resume, then pick one to tailor the resume to."""
    return (load_prompt("find_jobs").replace("{{resume_path}}", resume_path)
            .replace("{{query}}", query).replace("{{location}}", location))


# ---- career vault ------------------------------------------------------------------
# The vault (default ~/.resume-kit/career) stores every career fact; resumes are exported from it.


@mcp.tool()
def career_get(entry: str | None = None, vault: str | None = None) -> dict:
    """Read the career vault: profile, skills and every entry (frontmatter facts + story body).
    Read it BEFORE asking the user anything; pass `entry` (e.g. 'experience/2021-03-acme-dev') for one."""
    v = career.Vault.load(vault)
    if entry:
        e = v.get(entry)
        return {"id": e.id, **e.frontmatter(), "body": e.body}
    return v.to_dict()


@mcp.tool()
def career_import(path: str | None = None, resume: dict[str, Any] | None = None, vault: str | None = None) -> dict:
    """Merge a resume (JSON path, a LinkedIn PDF/zip, or a structured `resume` object) into the vault.
    Empty fields are filled and bullets added; differing values are returned as `conflicts` and NOT
    applied: show them to the user and let them choose (then career_add_fact with their choice)."""
    v = career.Vault.load(vault)
    if resume is not None:
        report = career.import_resume(v, Resume.model_validate(resume), ref=path or "agent")
    elif path:
        report = career.import_file(v, path)
    else:
        raise ValueError("Pass a path or a resume object")
    v.save()
    return {"summary": report.summary(), **report.model_dump()}


@mcp.tool()
def career_add_fact(question: str, answer: str, entry: str | None = None, field: str | None = None,
                    value: Any = None, tags: list[str] | None = None, vault: str | None = None) -> dict:
    """Save a user's interview answer so it is never asked again (stored in qa/), and optionally apply
    it to an entry: field 'metrics' (value {value, unit, context, verified}), 'highlights' (a bullet),
    'story' (appended to the body), 'tech'/'tags' (appended), any other field (set). Entry 'skills'
    with value {name, level, years, evidence: [entry ids]} adds or updates a skill."""
    v = career.Vault.load(vault)
    result = career.add_fact(v, question, answer, entry, field, value, tags)
    v.save()
    return result


@mcp.tool()
def career_gaps(vault: str | None = None) -> list[dict]:
    """What the vault lacks (dates, metrics, stories, employment type, skill evidence, facts only on the
    resume or only on LinkedIn), each with a suggested question. Already-answered questions are skipped."""
    return [g.model_dump() for g in career.find_gaps(career.Vault.load(vault))]


@mcp.tool()
def career_export_resume(target_role: str | None = None, tags: list[str] | None = None, lang: str | None = None,
                         linkedin: bool = False, vault: str | None = None) -> dict:
    """Build a resume (JSON Resume schema) from the vault, selecting entries/bullets by `tags`; pass it
    to score_resume / render_resume. With linkedin=True, returns LinkedIn sections instead."""
    v = career.Vault.load(vault)
    return career.to_linkedin_sections(v) if linkedin else career.to_resume(v, target_role, tags, lang).model_dump()


@mcp.tool()
def career_sync(message: str | None = None, vault: str | None = None) -> dict:
    """Commit the vault's changes to its own private git repo, then pull --rebase and push when it has a
    remote. Never force-pushes; on a conflict it stops and says what the user must run. Set it up once
    with `resume-kit career init --git --remote <private url>`."""
    from resume_kit.career.sync import sync

    return sync(vault, message)


@mcp.prompt()
def career_vault() -> str:
    """Workflow: keep every career fact in the vault, ask only about gaps, export resumes from it."""
    return load_prompt("career_vault")


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
