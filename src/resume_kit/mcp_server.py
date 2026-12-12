"""MCP server: exposes resume-kit to any MCP-capable agent (Claude Code, Claude Desktop, Cursor, ...).

Run:  resume-kit-mcp            (stdio transport)
The agent does the reasoning and writing; these tools do parsing, validation, scoring and rendering.
"""

from __future__ import annotations

import json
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
def match_job(resume: dict[str, Any] | str, job_description: str, extra_terms: list[str] | None = None) -> dict:
    """Compare a resume with a job description: match %, matched and missing keywords.
    Only add missing keywords the candidate really has: confirm with the user."""
    return _match_job(_load(resume), job_description, extra_terms).model_dump()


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
    Pass `variant` (e.g. the company name) for a version tailored to one job, so the general one is kept."""
    r = _load(resume)
    if output_path is None:
        return str(render.publish(r, fmt, lang, template, variant=variant))
    out = Path(output_path)
    if fmt == "pdf":
        return str(render.to_pdf(r, out, template, lang).resolve())
    out.write_text(render.to_markdown(r, lang) if fmt == "md" else render.to_html(r, template, lang), encoding="utf-8")
    return str(out.resolve())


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
    """Improve a LinkedIn profile (headline, About, experience) from its PDF or data export."""
    return load_prompt("optimize_linkedin").replace("{{path}}", path)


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


@mcp.prompt()
def career_vault() -> str:
    """Workflow: keep every career fact in the vault, ask only about gaps, export resumes from it."""
    return load_prompt("career_vault")


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
