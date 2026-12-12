"""Keep the vault in its own private git repository (it must never go into the public resume-kit repo).

`init_git` turns the vault folder into a repo and optionally adds a remote; `sync` commits every change,
then pulls with rebase and pushes when there is a remote. It never force-pushes and never resolves a
conflict itself: on a conflict the rebase is aborted and the user is told what to run.
"""

from __future__ import annotations

import datetime as _dt
import shutil
import subprocess
from pathlib import Path

from resume_kit.career.store import resolve_vault_path


class GitError(RuntimeError):
    pass


_GITATTRIBUTES = "* text=auto eol=lf\n"
_GITIGNORE = ".DS_Store\nThumbs.db\n*.tmp\n"


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    if shutil.which("git") is None:
        raise GitError("git is not installed or not on PATH: install git to sync the vault.")
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {(proc.stderr or proc.stdout).strip()}")
    return proc


def _is_repo(root: Path) -> bool:
    return (root / ".git").exists()


def init_git(root: str | Path | None = None, remote: str | None = None) -> dict:
    """Make the vault a git repo (idempotent) and set `origin` when `remote` is given."""
    root = resolve_vault_path(root)
    if not root.exists():
        raise FileNotFoundError(f"No career vault at {root}. Run `resume-kit career init` first.")
    created = not _is_repo(root)
    if created:
        _git(root, "init")
        _git(root, "symbolic-ref", "HEAD", "refs/heads/main")
    for name, text in ((".gitattributes", _GITATTRIBUTES), (".gitignore", _GITIGNORE)):
        if not (root / name).exists():
            (root / name).write_bytes(text.encode("utf-8"))
    if remote:
        has_origin = "origin" in _git(root, "remote").stdout.split()
        _git(root, "remote", "set-url" if has_origin else "add", "origin", remote)
    return {"root": str(root), "created": created, "remote": remote or _remote_url(root)}


def _remote_url(root: Path) -> str:
    proc = _git(root, "remote", "get-url", "origin", check=False)
    return proc.stdout.strip() if proc.returncode == 0 else ""


def sync(root: str | Path | None = None, message: str | None = None) -> dict:
    """Commit all vault changes, then `pull --rebase` and `push` when `origin` exists."""
    root = resolve_vault_path(root)
    if not _is_repo(root):
        raise GitError(f"{root} is not a git repo yet: run `resume-kit career init --git [--remote URL]`.")
    _git(root, "add", "-A")
    committed = _git(root, "diff", "--cached", "--quiet", check=False).returncode == 1
    if committed:
        msg = message or f"Update career vault {_dt.date.today().isoformat()}"
        proc = _git(root, "commit", "-m", msg, check=False)
        if proc.returncode != 0:
            raise GitError("git commit failed (is user.name/user.email set? "
                           f"`git config --global user.email ...`): {(proc.stderr or proc.stdout).strip()}")
    result = {"root": str(root), "committed": committed, "pulled": False, "pushed": False, "remote": ""}
    remote = _remote_url(root)
    if not remote:
        return result
    result["remote"] = remote
    if _git(root, "rev-parse", "--verify", "HEAD", check=False).returncode != 0:
        return result  # nothing committed yet: nothing to push
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if _git(root, "ls-remote", "--heads", "origin", branch).stdout.strip():
        pull = _git(root, "pull", "--rebase", "origin", branch, check=False)
        if pull.returncode != 0:
            _git(root, "rebase", "--abort", check=False)
            raise GitError(f"Pulling from {remote} hit a conflict, so nothing was pushed and your commit is "
                           f"kept as it was. Resolve it yourself: `git -C {root} pull --rebase origin {branch}`, "
                           "fix the files, `git rebase --continue`, then sync again.\n"
                           f"{(pull.stderr or pull.stdout).strip()}")
        result["pulled"] = True
    _git(root, "push", "-u", "origin", branch)
    result["pushed"] = True
    return result
