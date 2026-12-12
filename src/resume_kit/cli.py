"""Command-line interface. Works without any AI: parse, score, match and render."""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import typer

from resume_kit import render
from resume_kit.career.cli import app as career_app
from resume_kit.matching import match_job
from resume_kit.parsers import parse_file
from resume_kit.prompts import list_prompts, load_prompt
from resume_kit.schema import Resume, json_schema
from resume_kit.scoring import score_resume, score_text

app = typer.Typer(help="Parse, score and improve resumes and LinkedIn profiles.", no_args_is_help=True)
app.add_typer(career_app, name="career")


def _load_resume(path: Path) -> tuple[Resume | None, str]:
    """Load a structured resume from .json, or parse any other file."""
    if path.suffix.lower() == ".json":
        r = Resume.model_validate_json(path.read_text(encoding="utf-8"))
        return r, r.plain_text()
    result = parse_file(path)
    return result.resume, result.raw_text


def _echo_json(data) -> None:
    typer.echo(json.dumps(data, indent=2, ensure_ascii=False))


@app.command()
def parse(path: Path, output: Path = typer.Option(None, "-o", help="Write the structured resume JSON here")):
    """Extract text, sections and (for LinkedIn exports) a structured resume."""
    result = parse_file(path)
    if output:
        if not result.resume:
            raise typer.BadParameter("This file has no automatic structure; use an agent to structure raw_text.")
        output.write_text(result.resume.model_dump_json(indent=2), encoding="utf-8")
        typer.echo(f"Saved {output}")
    else:
        _echo_json(result.model_dump())


@app.command()
def score(path: Path, as_json: bool = typer.Option(False, "--json")):
    """Score a resume (.json, .pdf, .docx, .txt, .md or LinkedIn .zip)."""
    resume, text = _load_resume(path)
    report = score_resume(resume) if resume else score_text(text)
    if as_json:
        _echo_json(report.model_dump())
        return
    typer.echo(report.summary())
    if not resume:
        typer.echo("(raw-text checks only; structure the resume to JSON for the full analysis)")
    typer.echo("  " + "  ".join(f"{k}:{v}" for k, v in report.category_scores.items()))
    for i in report.issues:
        typer.echo(f"\n[{i.severity.upper()}] {i.category} @ {i.location}: {i.message}")
        if i.text:
            typer.echo(f"    \"{i.text[:120]}\"")
        if i.hint:
            typer.echo(f"    -> {i.hint}")


@app.command()
def match(path: Path, job: Path = typer.Argument(..., help="Text file with the job description")):
    """Compare a resume with a job description."""
    resume, text = _load_resume(path)
    result = match_job(resume or text, job.read_text(encoding="utf-8"))
    typer.echo(f"Match: {result.match_pct}%")
    typer.echo(f"Matched: {', '.join(result.matched) or '-'}")
    typer.echo(f"Missing: {', '.join(result.missing) or '-'}")


@app.command("render")
def render_cmd(
    path: Path,
    output: Path = typer.Argument(None, help="Output file (.pdf/.html/.md). Omit to publish to the output folder."),
    template: str = "classic",
    lang: str = typer.Option("auto", help="Heading/date language: auto, en, pt, es"),
    fmt: str = typer.Option("pdf", "--format", help="Format when publishing to the output folder: pdf, html, md"),
    out_dir: Path = typer.Option(render.DEFAULT_OUTPUT_DIR, help="Output folder used when OUTPUT is omitted"),
    variant: str = typer.Option("", help="Target technology of a tailored version (e.g. laravel, react), kept beside the general one"),
):
    """Render a resume JSON. With OUTPUT, writes that file; without it, publishes the final version
    to <out-dir>/<name>/ (file + the resume JSON it came from)."""
    resume = Resume.model_validate_json(path.read_text(encoding="utf-8"))
    if output is None:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", render.PageFitWarning)
            saved = render.publish(resume, fmt, lang, template, out_dir, variant)
        typer.echo(f"Saved {saved}")
        for w in caught:
            typer.echo(f"Warning: {w.message}", err=True)
        return
    ext = output.suffix.lower()
    if ext == ".pdf":
        render.to_pdf(resume, output, template, lang)
    elif ext == ".md":
        output.write_text(render.to_markdown(resume, lang), encoding="utf-8")
    else:
        output.write_text(render.to_html(resume, template, lang), encoding="utf-8")
    typer.echo(f"Saved {output}")


@app.command()
def schema():
    """Print the resume JSON Schema."""
    _echo_json(json_schema())


@app.command()
def prompt(name: str = typer.Argument(None, help="Prompt name; omit to list them")):
    """Print a prompt pack (paste it into any chat AI if you don't use MCP)."""
    if not name:
        typer.echo("\n".join(list_prompts()))
    else:
        typer.echo(load_prompt(name))


@app.command()
def compare(
    before: Path = typer.Argument(..., help="Resume JSON before the rewrite"),
    after: Path = typer.Argument(..., help="Resume JSON after the rewrite"),
    as_json: bool = typer.Option(False, "--json"),
):
    """Compare two resume JSONs: score and category deltas, and numbers that disappeared."""
    from resume_kit.scoring import compare_resumes

    load = lambda p: Resume.model_validate_json(p.read_text(encoding="utf-8"))  # noqa: E731
    report = compare_resumes(load(before), load(after))
    if as_json:
        _echo_json(report.model_dump())
        return
    typer.echo(report.summary())
    for cat, d in report.category_deltas.items():
        if d["delta"]:
            typer.echo(f"  {cat}: {d['before']} -> {d['after']} ({d['delta']:+d})")
    for n in report.lost_numbers:
        typer.echo(f"\n[LOST] {n.value} @ {n.location}: \"{n.text[:120]}\"")
    for i in report.new_issues:
        typer.echo(f"\n[NEW {i['severity'].upper()}] {i['category']} @ {i['location']}: {i['message']}")
    for w in report.warnings:
        typer.echo(f"\nWarning: {w}")


# --- LinkedIn profile optimizer ---------------------------------------------------------------
linkedin_app = typer.Typer(help="Score and draft LinkedIn profile sections.", no_args_is_help=True)
app.add_typer(linkedin_app, name="linkedin")


_LI_VAULT = typer.Option(None, "--vault", help="Career vault folder (implies --use-vault)")
_LI_USE_VAULT = typer.Option(False, "--use-vault", help="Use the career vault (default: ~/.resume-kit/career)")


def _li_vault(vault: Path | None, use_vault: bool):
    """The vault to use, or None. --vault DIR implies --use-vault."""
    if vault is None and not use_vault:
        return None
    from resume_kit.career import Vault

    return Vault.load(vault)


@linkedin_app.command("score")
def linkedin_score(
    path: Path = typer.Argument(None, help="LinkedIn Profile.pdf, data-export .zip, profile JSON or resume JSON. "
                                           "Omit to score the profile built from the career vault."),
    role: str = typer.Option(None, "--role", help="Target role, e.g. 'Data Engineer'"),
    job: list[Path] = typer.Option(None, "--job", help="Job description text file (repeatable)"),
    vault: Path = _LI_VAULT,
    use_vault: bool = _LI_USE_VAULT,
    import_to_vault: bool = typer.Option(False, "--import-to-vault",
                                         help="Merge the LinkedIn export into the vault and print the conflicts"),
    as_json: bool = typer.Option(False, "--json"),
):
    """Score a LinkedIn profile section by section (headline, About, experience, skills...).
    With a vault, also lists facts on your resume but missing on LinkedIn (and the reverse)."""
    from resume_kit.linkedin import load_profile, profile_from_vault, score_linkedin

    v = _li_vault(vault, use_vault or import_to_vault or path is None)
    jobs = [j.read_text(encoding="utf-8") for j in job or []]
    profile = load_profile(path) if path else profile_from_vault(v)
    report = score_linkedin(profile, role, jobs or None, vault=v)
    imported = None
    if import_to_vault:
        if path is None or path.suffix.lower() not in {".pdf", ".zip"}:
            raise typer.BadParameter("--import-to-vault needs a LinkedIn Profile.pdf or data-export .zip")
        from resume_kit.career import import_linkedin

        imported = import_linkedin(v, parse_file(path), ref=path.name)
        v.save()
    if as_json:
        _echo_json(report.model_dump() | ({"import": imported.model_dump()} if imported else {}))
        return
    typer.echo(report.summary())
    typer.echo("  " + "  ".join(f"{k}:{v}" for k, v in report.section_scores.items()))
    if report.keywords.get("missing"):
        typer.echo(f"  keywords {report.keywords['match_pct']}% - missing: {', '.join(report.keywords['missing'])}")
    for i in report.issues:
        typer.echo(f"\n[{i.severity.upper()}] {i.section} @ {i.location}: {i.message}")
        if i.text:
            typer.echo(f"    \"{i.text[:120]}\"")
        if i.hint:
            typer.echo(f"    -> {i.hint}")
        if i.question:
            typer.echo(f"    ? {i.question}")
    if imported:
        typer.echo(f"\nImported into the vault: {imported.summary()}")
        for eid in imported.added:
            typer.echo(f"  + {eid}")
        for eid, fields in imported.updated.items():
            typer.echo(f"  ~ {eid}: {', '.join(fields)}")
        for c in imported.conflicts:
            typer.echo(f"  ! {c.entry}.{c.field}: vault={c.vault_value!r} linkedin={c.incoming_value!r}")
        if imported.conflicts:
            typer.echo("Conflicts were not applied: choose a value with the user, then edit the vault or use career add-answer.")
    elif path and path.suffix.lower() in {".pdf", ".zip"}:
        typer.echo("\nTip: add --import-to-vault to merge this export into your career vault.")


@linkedin_app.command("draft")
def linkedin_draft(
    path: Path = typer.Argument(None, help="Resume JSON. Omit to draft from the career vault."),
    role: str = typer.Option(None, "--role", help="Target role for the headline"),
    lang: str = typer.Option("auto", help="Language of the About skeleton: auto, en, pt, es"),
    vault: Path = _LI_VAULT,
    use_vault: bool = _LI_USE_VAULT,
):
    """Draft LinkedIn sections (headline candidates, About skeleton, skills) from a resume JSON or,
    with no PATH / --vault, from the career vault (stories and verified metrics included)."""
    from resume_kit.linkedin import draft_from_vault, linkedin_from_resume

    if path is None or vault is not None or use_vault:
        if path is not None:
            raise typer.BadParameter("Pass either a resume JSON or --vault/--use-vault, not both")
        _echo_json(draft_from_vault(_li_vault(vault, True), role, lang).model_dump())
        return
    resume = Resume.model_validate_json(path.read_text(encoding="utf-8"))
    _echo_json(linkedin_from_resume(resume, role, lang).model_dump())


# --- jobs: search free public job APIs and rank them against a resume -------------------------

jobs_app = typer.Typer(help="Search public job APIs (no key) and rank jobs against a resume.",
                       no_args_is_help=True)
app.add_typer(jobs_app, name="jobs")


def _remote_flag(remote: bool, onsite: bool) -> bool | None:
    return True if remote else False if onsite else None


@jobs_app.command("search")
def jobs_search(
    query: str = typer.Argument("", help="Words that must appear in the job, e.g. 'python backend'"),
    location: str = typer.Option("", help="Keep jobs in this place (remote 'Worldwide' jobs pass)"),
    remote: bool = typer.Option(False, "--remote", help="Only remote jobs"),
    onsite: bool = typer.Option(False, "--onsite", help="Only non-remote jobs"),
    source: list[str] = typer.Option(None, "--source", help="remotive, arbeitnow, greenhouse, lever (repeatable)"),
    company: list[str] = typer.Option(None, "--company", help="Greenhouse/Lever board slug, or greenhouse:<slug> / lever:<slug> (repeatable)"),
    limit: int = typer.Option(30, help="Maximum jobs"),
    out: Path = typer.Option(None, "--json", help="Save the jobs here (input for 'jobs rank')"),
):
    """Search Remotive, Arbeitnow and public Greenhouse/Lever boards."""
    from resume_kit.jobs import search_jobs

    try:
        result = search_jobs(query, location, _remote_flag(remote, onsite), source or None,
                             company or None, limit)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    for w in result.warnings:
        typer.echo(f"warning: {w}", err=True)
    for n, j in enumerate(result.jobs):
        where = j.location + (" (remote)" if j.remote and "remote" not in j.location.lower() else "")
        typer.echo(f"[{n}] {j.title} - {j.company} - {where} [{j.source} {j.posted}]\n    {j.url}")
    if out:
        out.write_text(result.model_dump_json(indent=2), encoding="utf-8")
        typer.echo(f"Saved {len(result.jobs)} jobs to {out}")
    elif not result.jobs:
        typer.echo("No jobs found.")


@jobs_app.command("rank")
def jobs_rank(
    resume_path: Path = typer.Argument(..., help="Resume (.json, or any file 'parse' reads); with --vault, the jobs JSON"),
    jobs_path: Path = typer.Argument(None, help="Jobs JSON saved by 'jobs search --json'"),
    vault: Path = typer.Option(None, "--vault", help="Rank against a career vault instead of a resume file"),
    title: str = typer.Option("", help="Target title; defaults to the resume headline"),
    location: str = typer.Option("", help="Drop jobs outside this place"),
    remote: bool = typer.Option(False, "--remote", help="Only remote jobs"),
    onsite: bool = typer.Option(False, "--onsite", help="Only non-remote jobs"),
    top: int = typer.Option(10, help="How many to show"),
    out: Path = typer.Option(None, "--json", help="Save the ranking here"),
):
    """Rank saved jobs by how well the resume covers each job's keywords.

    `jobs rank resume.json jobs.json`, or `jobs rank jobs.json --vault <dir> --title "Backend Engineer"`
    to build the resume from a career vault (target role = --title)."""
    from resume_kit.jobs import load_jobs, rank_jobs

    if vault is not None:
        from resume_kit.career import Vault, to_resume

        if jobs_path is not None:
            raise typer.BadParameter("with --vault, pass only the jobs JSON")
        jobs_path = resume_path
        resume = to_resume(Vault.load(vault), target_role=title or None)
        text = resume.plain_text()
    else:
        if jobs_path is None:
            raise typer.BadParameter("pass RESUME and JOBS, or JOBS with --vault")
        resume, text = _load_resume(resume_path)
    jobs = load_jobs(json.loads(jobs_path.read_text(encoding="utf-8")))
    ranked = rank_jobs(resume or text, jobs, title, location, _remote_flag(remote, onsite), top)
    for n, r in enumerate(ranked):
        typer.echo(f"[{n}] {r.score:5.1f}  {r.job.title} - {r.job.company} ({r.job.source})\n    {r.job.url}")
        for reason in r.reasons:
            typer.echo(f"    - {reason}")
    if out:
        out.write_text(json.dumps([r.model_dump() for r in ranked], indent=2, ensure_ascii=False),
                       encoding="utf-8")
        typer.echo(f"Saved {out}")


@jobs_app.command("save")
def jobs_save(
    jobs_path: Path = typer.Argument(..., help="Jobs or ranking JSON"),
    which: str = typer.Argument(..., help="Index shown by search/rank, or the job id"),
    output: Path = typer.Option(None, "-o", help="Text file; default job-<company>.txt"),
):
    """Save one job's description as text, for 'resume-kit match' or a tailored 'render --variant'."""
    import re

    from resume_kit.jobs import load_jobs, save_job_description

    jobs = load_jobs(json.loads(jobs_path.read_text(encoding="utf-8")))
    found = [j for j in jobs if j.id == which]
    if not found and which.isdigit() and int(which) < len(jobs):
        found = [jobs[int(which)]]
    if not found:
        raise typer.BadParameter(f"no job '{which}' in {jobs_path}")
    job = found[0]
    slug = re.sub(r"[^a-z0-9]+", "-", job.company.lower()).strip("-") or "job"
    typer.echo(f"Saved {save_job_description(job, output or Path(f'job-{slug}.txt'))}")


if __name__ == "__main__":
    app()
