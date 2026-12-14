"""Read and write the vault folder: Markdown files with YAML frontmatter, one per entry.

Layout:
    profile.md  skills.md  experience/  projects/  education/  certifications/  achievements/  qa/
Files whose name starts with "_" (the templates) are ignored.

Where the vault lives (first match): --vault, $RESUME_KIT_HOME/career, `career/` at the root of a
resume-kit checkout (git-ignored there; it is its own private repo, see sync.py), ~/.resume-kit/career.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

import yaml

from resume_kit.career.models import (
    ENTRY_TYPES,
    FOLDERS,
    Entry,
    Experience,
    Profile,
    Skills,
)

_FRONT = re.compile(r"\A---[ \t]*\r?\n(.*?)(?:\r?\n)?---[ \t]*(?:\r?\n|\Z)", re.DOTALL)

STORY_TEMPLATE = "\n## Problem\n\n## Approach\n\n## Decisions\n\n## Outcome\n"
_TEMPLATE_HEADINGS = {"problem", "approach", "decisions", "outcome", "situation", "task", "action", "result"}


def find_checkout(start: Path | None = None) -> Path | None:
    """The root of the resume-kit checkout containing `start` (default: the current folder)."""
    start = (start or Path.cwd()).resolve()
    for parent in [start, *start.parents]:
        pyproject = parent / "pyproject.toml"
        if pyproject.is_file() and 'name = "resume-kit"' in pyproject.read_text(encoding="utf-8", errors="ignore"):
            return parent
    return None


def default_vault_path() -> Path:
    home = os.environ.get("RESUME_KIT_HOME")
    if home:
        return Path(home).expanduser() / "career"
    checkout = find_checkout()
    return checkout / "career" if checkout else Path.home() / ".resume-kit" / "career"


def resolve_vault_path(path: str | Path | None = None) -> Path:
    p = Path(path).expanduser() if path else default_vault_path()
    _refuse_inside_repo(p.resolve())
    return p


def _refuse_inside_repo(path: Path) -> None:
    """The resume-kit repository is public. Inside a checkout only `career/` (git-ignored) may hold a
    vault; anywhere else in it the vault could be committed by accident."""
    checkout = find_checkout(path)
    if checkout and path != checkout / "career":
        raise ValueError(f"Refusing to use {path} as a career vault: inside the resume-kit repository only "
                         f"{checkout / 'career'} is allowed (it is git-ignored).")


def slugify(text: str, max_len: int = 40) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:max_len].rstrip("-") or "untitled"


def split_frontmatter(text: str) -> tuple[dict, str]:
    m = _FRONT.match(text)
    if not m:
        return {}, text
    data = yaml.safe_load(m.group(1)) or {}
    if not isinstance(data, dict):
        raise ValueError("Frontmatter must be a YAML mapping")
    return data, text[m.end():]


def dump_entry(entry: Entry) -> str:
    """File text for an entry. An entry that wasn't changed since loading keeps its exact text."""
    front = entry.frontmatter()
    if entry._raw is not None and front == entry._loaded_front and entry.body == entry._loaded_body:
        return entry._raw
    nl = "\r\n" if entry._raw and "\r\n" in entry._raw else "\n"
    yml = yaml.safe_dump(front, sort_keys=False, allow_unicode=True, default_flow_style=False, width=1000)
    if nl != "\n":
        yml = yml.replace("\n", nl)
    return f"---{nl}{yml}---{nl}{entry.body}"


def load_entry(cls: type[Entry], path: Path, entry_id: str) -> Entry:
    raw = path.read_bytes().decode("utf-8")
    data, body = split_frontmatter(raw)
    entry = cls.model_validate(data)
    entry.id, entry.body = entry_id, body
    entry._raw, entry._loaded_front, entry._loaded_body = raw, entry.frontmatter(), body
    return entry


def has_story(entry: Entry) -> bool:
    """True when the body has real text, not just the empty Problem/Approach/... headings."""
    for line in entry.body.splitlines():
        s = line.strip()
        if not s or s.startswith("<!--"):
            continue
        if s.startswith("#") and s.lstrip("#").strip().lower() in _TEMPLATE_HEADINGS:
            continue
        return True
    return False


class Vault:
    """The career vault in memory. `load()` reads the folder, `save()` writes back changed files only."""

    def __init__(self, root: str | Path | None = None):
        self.root = resolve_vault_path(root)
        self.profile = Profile(id="profile")
        self.skills = Skills(id="skills")
        self.entries: dict[str, Entry] = {}

    # ---- loading / saving -------------------------------------------------
    @classmethod
    def load(cls, root: str | Path | None = None) -> Vault:
        v = cls(root)
        if not v.root.exists():
            raise FileNotFoundError(f"No career vault at {v.root}. Run `resume-kit career init` first.")
        if (v.root / "profile.md").exists():
            v.profile = load_entry(Profile, v.root / "profile.md", "profile")  # type: ignore[assignment]
        if (v.root / "skills.md").exists():
            v.skills = load_entry(Skills, v.root / "skills.md", "skills")  # type: ignore[assignment]
        for folder, etype in FOLDERS.items():
            d = v.root / folder
            if not d.is_dir():
                continue
            for f in sorted(d.glob("*.md")):
                if f.name.startswith("_"):
                    continue
                eid = f"{folder}/{f.stem}"
                v.entries[eid] = load_entry(etype, f, eid)
        return v

    def save(self) -> list[Path]:
        """Write every entry whose text changed. Returns the files written."""
        written = []
        for entry in [self.profile, self.skills, *self.entries.values()]:
            path = self.root / f"{entry.id}.md"
            text = dump_entry(entry)
            if entry._raw == text and path.exists():
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
            entry._raw, entry._loaded_front, entry._loaded_body = text, entry.frontmatter(), entry.body
            written.append(path)
        return written

    # ---- access -------------------------------------------------------------
    def get(self, entry_id: str) -> Entry:
        entry_id = entry_id.removesuffix(".md")
        if entry_id == "profile":
            return self.profile
        if entry_id == "skills":
            return self.skills
        if entry_id not in self.entries:
            raise KeyError(f"No vault entry '{entry_id}'")
        return self.entries[entry_id]

    def of_type(self, etype: type[Entry]) -> list[Entry]:
        return [e for e in self.entries.values() if type(e) is etype]

    def add(self, entry: Entry, name_hint: str) -> Entry:
        """Add a new entry, giving it a unique id `<folder>/<slug>`."""
        base = f"{entry.folder}/{name_hint}"
        eid, n = base, 2
        while eid in self.entries or (self.root / f"{eid}.md").exists():
            eid, n = f"{base}-{n}", n + 1
        entry.id = eid
        self.entries[eid] = entry
        return entry

    def summary(self) -> dict:
        counts: dict[str, int] = {}
        for e in self.entries.values():
            counts[e.folder] = counts.get(e.folder, 0) + 1
        return {"root": str(self.root), "name": self.profile.name, "headline": self.profile.headline,
                "skills": len(self.skills.skills), **counts}

    def to_dict(self) -> dict:
        """Everything in the vault as plain data (for agents)."""
        def one(e: Entry) -> dict:
            return {"id": e.id, **e.frontmatter(), "body": e.body}
        return {"root": str(self.root), "profile": one(self.profile), "skills": one(self.skills)["skills"],
                "entries": [one(e) for e in self.entries.values()]}


def experience_slug(e: Experience) -> str:
    when = e.start[:7] if e.start else "undated"
    return f"{when}-{slugify(e.company, 30)}-{slugify(e.title, 30)}"


_README = """# Career vault

Every fact about your career, in one place. Resumes and LinkedIn sections are generated from here
(`resume-kit career export`), and new facts from parsing or interviews are saved back here.

- `profile.md`: name, contacts, links, languages, target roles, summary, and `variants`: per-tag
  headline, summary and skill section for tailored resumes (`career export --tags <tag>`).
- `skills.md`: skill -> level, years, evidence (ids of entries that prove it).
- `experience/`, `projects/`, `education/`, `certifications/`, `achievements/`: one file per entry.
- `qa/`: questions you already answered, so no agent asks them twice.

Frontmatter (between the `---` lines) holds the structured facts. The body below it is the story:
problem, approach, decisions, outcome. Agents mine it for bullets, so write freely.
`visibility`: resume, linkedin, both or private. `sources` and `updated` say where a fact came from.
Files starting with `_` are templates and are ignored.

This folder is personal data: never commit it to a public repository. It can be its own private git
repo: `resume-kit career init --git --remote <private-url>`, then `resume-kit career sync`.
"""

_TEMPLATES = {
    "experience": "---\ncompany: \ntitle: \nemployment_type: full-time\nlocation: \nstart: YYYY-MM\nend: \n"
                  "current: false\ntech: []\nmetrics:\n  - value: 0\n    unit: '%'\n    context: what it measures\n"
                  "    verified: false\nhighlights: []\ntags: []\nvisibility: both\n---\n" + STORY_TEMPLATE,
    "projects": "---\nname: \nurl: \nstart: \nend: \ndescription: \ntech: []\nhighlights: []\ntags: []\n"
                "visibility: both\n---\n" + STORY_TEMPLATE,
    "education": "---\ninstitution: \ndegree: \narea: \nstart: \nend: \nvisibility: both\n---\n",
    "certifications": "---\nname: \nissuer: \ndate: \nurl: \nvisibility: both\n---\n",
    "achievements": "---\ntitle: \nrelated: []\nmetrics: []\ntags: []\nvisibility: both\n---\n" + STORY_TEMPLATE,
    "qa": "---\nquestion: \ndate: \nrelated: []\n---\nThe answer goes here.\n",
}


def init_vault(root: str | Path | None = None) -> Path:
    """Create the vault layout with empty templates. Existing files are never touched."""
    root = resolve_vault_path(root)
    root.mkdir(parents=True, exist_ok=True)
    for etype in ENTRY_TYPES:
        (root / etype.folder).mkdir(exist_ok=True)
        tpl = root / etype.folder / "_template.md"
        if not tpl.exists():
            tpl.write_bytes(_TEMPLATES[etype.folder].encode("utf-8"))
    files = {
        "README.md": _README,
        "profile.md": dump_entry(Profile(id="profile", body="\nLonger notes about your career goals.\n")),
        "skills.md": dump_entry(Skills(id="skills", body="\nSkills list: one item per skill in the frontmatter.\n")),
    }
    for name, text in files.items():
        if not (root / name).exists():
            (root / name).write_bytes(text.encode("utf-8"))
    return root
