"""Command-line interface. Works without any AI: parse, score, match and render."""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import typer

from resume_kit import render
from resume_kit.matching import match_job
from resume_kit.parsers import parse_file
from resume_kit.prompts import list_prompts, load_prompt
from resume_kit.schema import Resume, json_schema
from resume_kit.scoring import score_resume, score_text

app = typer.Typer(help="Parse, score and improve resumes and LinkedIn profiles.", no_args_is_help=True)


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
    variant: str = typer.Option("", help="Name of a tailored version (e.g. the company), kept beside the general one"),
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


@linkedin_app.command("score")
def linkedin_score(
    path: Path = typer.Argument(..., help="LinkedIn Profile.pdf, data-export .zip, profile JSON or resume JSON"),
    role: str = typer.Option(None, "--role", help="Target role, e.g. 'Data Engineer'"),
    job: list[Path] = typer.Option(None, "--job", help="Job description text file (repeatable)"),
    as_json: bool = typer.Option(False, "--json"),
):
    """Score a LinkedIn profile section by section (headline, About, experience, skills...)."""
    from resume_kit.linkedin import load_profile, score_linkedin

    jobs = [j.read_text(encoding="utf-8") for j in job or []]
    report = score_linkedin(load_profile(path), role, jobs or None)
    if as_json:
        _echo_json(report.model_dump())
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


@linkedin_app.command("draft")
def linkedin_draft(
    path: Path = typer.Argument(..., help="Resume JSON"),
    role: str = typer.Option(None, "--role", help="Target role for the headline"),
    lang: str = typer.Option("auto", help="Language of the About skeleton: auto, en, pt, es"),
):
    """Draft LinkedIn sections (headline candidates, About skeleton, skills) from a resume JSON."""
    from resume_kit.linkedin import linkedin_from_resume

    resume = Resume.model_validate_json(path.read_text(encoding="utf-8"))
    _echo_json(linkedin_from_resume(resume, role, lang).model_dump())


if __name__ == "__main__":
    app()
