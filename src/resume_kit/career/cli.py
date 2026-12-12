"""`resume-kit career ...`: the career vault from the command line."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from resume_kit.career import (
    Vault,
    add_fact,
    find_gaps,
    import_file,
    init_vault,
    to_linkedin_sections,
    to_resume,
)
from resume_kit.career.sync import GitError, init_git
from resume_kit.career.sync import sync as _sync

app = typer.Typer(help="Career vault: every career fact in one place (Markdown files outside the repo).",
                  no_args_is_help=True)

VaultOpt = typer.Option(None, "--vault", help="Vault folder (default: $RESUME_KIT_HOME/career or ~/.resume-kit/career)")


def _echo_json(data) -> None:
    typer.echo(json.dumps(data, indent=2, ensure_ascii=False))


def _split(value: str | None) -> list[str] | None:
    return [t.strip() for t in value.split(",") if t.strip()] if value else None


@app.command()
def init(vault: Path = VaultOpt,
         git: bool = typer.Option(False, "--git", help="Make the vault its own (private) git repo"),
         remote: str = typer.Option(None, help="Private remote URL for `career sync` (implies --git)")):
    """Create the vault folder with empty templates (existing files are kept)."""
    root = init_vault(vault)
    typer.echo(f"Career vault ready at {root}")
    if git or remote:
        info = init_git(root, remote)
        typer.echo(("Initialised" if info["created"] else "Already a") + " git repo"
                   + (f", remote {info['remote']}" if info["remote"] else " (no remote yet)"))


@app.command()
def sync(vault: Path = VaultOpt, message: str = typer.Option(None, "--message", "-m", help="Commit message")):
    """Commit vault changes, then pull --rebase and push to its private remote (never force-pushes)."""
    try:
        r = _sync(vault, message)
    except GitError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(("Committed" if r["committed"] else "Nothing to commit")
               + (f"; pushed to {r['remote']}" if r["pushed"] else "; no remote" if not r["remote"] else ""))


@app.command("import")
def import_cmd(path: Path, vault: Path = VaultOpt, as_json: bool = typer.Option(False, "--json")):
    """Merge a resume JSON or a LinkedIn export (PDF/zip) into the vault. Conflicts are reported, never overwritten."""
    v = Vault.load(vault)
    report = import_file(v, path)
    v.save()
    if as_json:
        _echo_json(report.model_dump())
        return
    typer.echo(report.summary())
    for eid in report.added:
        typer.echo(f"  + {eid}")
    for eid, fields in report.updated.items():
        typer.echo(f"  ~ {eid}: {', '.join(fields)}")
    for c in report.conflicts:
        typer.echo(f"  ! {c.entry}.{c.field}: vault={c.vault_value!r} incoming={c.incoming_value!r}")
    if report.conflicts:
        typer.echo("Conflicts were not applied: edit the vault files to choose.")


@app.command()
def show(vault: Path = VaultOpt, entry: str = typer.Option(None, help="One entry id, e.g. experience/2021-03-acme-dev"),
         as_json: bool = typer.Option(False, "--json")):
    """Show the vault (or one entry)."""
    v = Vault.load(vault)
    if entry:
        e = v.get(entry)
        _echo_json({"id": e.id, **e.frontmatter(), "body": e.body})
        return
    if as_json:
        _echo_json(v.to_dict())
        return
    for k, val in v.summary().items():
        typer.echo(f"{k}: {val}")
    for eid in v.entries:
        typer.echo(f"  {eid}")


@app.command()
def gaps(vault: Path = VaultOpt, as_json: bool = typer.Option(False, "--json")):
    """List what the vault lacks: dates, metrics, stories, skill evidence, facts on only one of resume/LinkedIn."""
    found = find_gaps(Vault.load(vault))
    if as_json:
        _echo_json([g.model_dump() for g in found])
        return
    for g in found:
        typer.echo(f"[{g.kind}] {g.message}" + (f"\n    ? {g.question}" if g.question else ""))
    typer.echo(f"{len(found)} gaps")


@app.command()
def export(vault: Path = VaultOpt, role: str = typer.Option(None, help="Target role, used as the headline"),
           tags: str = typer.Option(None, help="Comma-separated tags to select entries and bullets"),
           lang: str = typer.Option(None, help="Keep bullets in this language (or untagged ones)"),
           out: Path = typer.Option(None, "--out", help="Write the resume JSON here (default: print)"),
           linkedin: bool = typer.Option(False, "--linkedin", help="Export LinkedIn sections instead")):
    """Build a resume JSON (render it with `resume-kit render`) or LinkedIn sections from the vault."""
    v = Vault.load(vault)
    data = to_linkedin_sections(v) if linkedin else to_resume(v, role, _split(tags), lang).model_dump()
    if out:
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        typer.echo(f"Saved {out}")
    else:
        _echo_json(data)


@app.command("add-answer")
def add_answer(question: str = typer.Option(..., "--question", "-q"), answer: str = typer.Option(..., "--answer", "-a"),
               entry: str = typer.Option(None, help="Entry id the answer belongs to"),
               field: str = typer.Option(None, help="Field to set on that entry (metrics, story, title, ...)"),
               value: str = typer.Option(None, help="Value for the field (JSON for metrics), default: the answer"),
               tags: str = typer.Option(None), vault: Path = VaultOpt):
    """Save an interview answer to qa/ and optionally apply it to an entry field."""
    v = Vault.load(vault)
    result = add_fact(v, question, answer, entry, field, value, _split(tags))
    v.save()
    _echo_json(result)
