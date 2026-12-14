"""Data models for the career vault: one Markdown file per entry, YAML frontmatter + free-form body."""

from __future__ import annotations

import datetime as _dt
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

Visibility = Literal["resume", "linkedin", "both", "private"]
SourceKind = Literal["resume", "linkedin", "interview", "user"]

# Fields that hold ISO dates; YAML may hand them over as ints (2021) or date objects.
_DATE_FIELDS = {"start", "end", "date", "updated"}


def today() -> str:
    return _dt.date.today().isoformat()


def _stringify_dates(value: Any) -> Any:
    """YAML turns 2021-03-01 into a date object; keep every date as an ISO string."""
    if isinstance(value, (_dt.date, _dt.datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _stringify_dates(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_stringify_dates(v) for v in value]
    return value


class _Base(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    @model_validator(mode="before")
    @classmethod
    def _clean(cls, data: Any) -> Any:
        data = _stringify_dates(data)
        if isinstance(data, dict):
            data = {k: (str(v) if k in _DATE_FIELDS and isinstance(v, int) else v) for k, v in data.items()}
            data = {k: v for k, v in data.items() if v is not None}
        return data


class Source(_Base):
    """Where a fact came from: a resume file, a LinkedIn export, an interview answer or a user edit."""

    kind: SourceKind
    ref: str = Field("", description="File name, question id, etc.")
    date: str = Field(default_factory=today)


class Metric(_Base):
    value: float | int | str
    unit: str = ""
    context: str = Field("", description="What the number measures, e.g. 'p95 latency reduction'")
    verified: bool = Field(False, description="True once the user confirmed the number")


class Highlight(_Base):
    """A ready-to-use resume bullet. Written as a plain string in YAML unless it has tags/visibility/lang."""

    text: str
    tags: list[str] = Field(default_factory=list)
    visibility: Visibility = "both"
    lang: str = ""

    @model_validator(mode="before")
    @classmethod
    def _from_str(cls, data: Any) -> Any:
        return {"text": data} if isinstance(data, str) else data


class Language(_Base):
    language: str = ""
    fluency: str = ""


class Link(_Base):
    network: str = ""
    url: str = ""


class SkillItem(_Base):
    name: str
    level: str = ""
    years: float | int | None = None
    category: str = ""
    evidence: list[str] = Field(default_factory=list, description="Entry ids that prove the skill")
    sources: list[Source] = Field(default_factory=list)
    visibility: Visibility = "both"


class Entry(_Base):
    """Common fields of every vault file. `id` is the path inside the vault without '.md'."""

    folder: ClassVar[str] = ""
    kind: ClassVar[str] = ""

    id: str = Field("", exclude=True)
    body: str = Field("", exclude=True, description="Free-form Markdown: problem, approach, decisions, outcome")
    tags: list[str] = Field(default_factory=list)
    visibility: Visibility = "both"
    sources: list[Source] = Field(default_factory=list)
    updated: str = Field(default_factory=today)

    # Exact file text and frontmatter as loaded, so an unchanged entry is written back byte for byte.
    _raw: str | None = PrivateAttr(default=None)
    _loaded_front: dict | None = PrivateAttr(default=None)
    _loaded_body: str | None = PrivateAttr(default=None)

    def frontmatter(self) -> dict:
        data = self.model_dump(mode="json", exclude={"id", "body"}, exclude_none=True)
        if "highlights" in data:
            data["highlights"] = [_compact_highlight(h) for h in data["highlights"]]
        # facts first, bookkeeping (tags, visibility, sources, updated) last
        meta = [k for k in ("tags", "visibility", "sources", "updated") if k in data]
        return {**{k: v for k, v in data.items() if k not in meta}, **{k: data[k] for k in meta}}

    def add_source(self, source: Source) -> bool:
        """Record a source once per (kind, ref). Returns True when it was new."""
        if any(s.kind == source.kind and s.ref == source.ref for s in self.sources):
            return False
        self.sources.append(source)
        return True

    def source_kinds(self) -> set[str]:
        return {s.kind for s in self.sources}

    def touch(self) -> None:
        self.updated = today()


def _compact_highlight(h: dict) -> Any:
    default = {"tags": [], "visibility": "both", "lang": ""}
    rest = {k: v for k, v in h.items() if k != "text"}
    return h["text"] if all(default.get(k) == v for k, v in rest.items()) else h


class ProfileVariant(_Base):
    """Headline, summary and skill section of one tailored resume, selected by its tag on export.
    Empty fields fall back to the profile and skills.md."""

    headline: str = ""
    summary: str = ""
    skills: dict[str, list[str]] = Field(default_factory=dict, description="Category -> skill names, in order")


class Profile(Entry):
    folder: ClassVar[str] = ""
    kind: ClassVar[str] = "profile"

    name: str = ""
    headline: str = ""
    email: str = ""
    phone: str = ""
    url: str = ""
    location: str = ""
    links: list[Link] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
    target_roles: list[str] = Field(default_factory=list)
    summary: str = Field("", description="Resume/LinkedIn summary; the body holds longer notes")
    variants: dict[str, ProfileVariant] = Field(default_factory=dict,
                                                description="Tag -> tailored headline/summary/skills")

    def frontmatter(self) -> dict:
        data = super().frontmatter()
        if not data.get("variants"):  # keep profiles without variants free of an empty key
            data.pop("variants", None)
        return data

    def variant(self, tags: list[str]) -> ProfileVariant | None:
        """The variant of the first tag that has one."""
        by_tag = {k.lower(): v for k, v in self.variants.items()}
        return next((by_tag[t.lower()] for t in tags if t.lower() in by_tag), None)


class Experience(Entry):
    folder: ClassVar[str] = "experience"
    kind: ClassVar[str] = "experience"

    company: str = ""
    title: str = ""
    employment_type: str = Field("", description="full-time, part-time, contract, freelance, internship...")
    location: str = ""
    start: str = Field("", description="ISO date: YYYY, YYYY-MM or YYYY-MM-DD")
    end: str = Field("", description="ISO date; empty with current: true for the current job")
    current: bool = False
    summary: str = ""
    tech: list[str] = Field(default_factory=list)
    metrics: list[Metric] = Field(default_factory=list)
    highlights: list[Highlight] = Field(default_factory=list)


class Project(Entry):
    folder: ClassVar[str] = "projects"
    kind: ClassVar[str] = "project"

    name: str = ""
    url: str = ""
    start: str = ""
    end: str = ""
    description: str = ""
    tech: list[str] = Field(default_factory=list)
    metrics: list[Metric] = Field(default_factory=list)
    highlights: list[Highlight] = Field(default_factory=list)


class Education(Entry):
    folder: ClassVar[str] = "education"
    kind: ClassVar[str] = "education"

    institution: str = ""
    degree: str = ""
    area: str = ""
    start: str = ""
    end: str = ""


class Certification(Entry):
    folder: ClassVar[str] = "certifications"
    kind: ClassVar[str] = "certification"

    name: str = ""
    issuer: str = ""
    date: str = ""
    url: str = ""


class Achievement(Entry):
    """A standalone story (STAR) that may back bullets in several roles."""

    folder: ClassVar[str] = "achievements"
    kind: ClassVar[str] = "achievement"

    title: str = ""
    related: list[str] = Field(default_factory=list, description="Entry ids this story belongs to")
    metrics: list[Metric] = Field(default_factory=list)


class Answer(Entry):
    """A question asked in an interview and the user's answer (the body), so it is never asked twice."""

    folder: ClassVar[str] = "qa"
    kind: ClassVar[str] = "answer"

    question: str = ""
    field: str = Field("", description="Entry field the answer filled (metrics, story, skills.<name>...)")
    date: str = Field(default_factory=today)
    related: list[str] = Field(default_factory=list)


class Skills(Entry):
    """skills.md: every skill with level, years and links to the entries that prove it."""

    folder: ClassVar[str] = ""
    kind: ClassVar[str] = "skills"

    skills: list[SkillItem] = Field(default_factory=list)

    @field_validator("skills", mode="before")
    @classmethod
    def _names(cls, v: Any) -> Any:
        return [{"name": s} if isinstance(s, str) else s for s in (v or [])]

    def find(self, name: str) -> SkillItem | None:
        key = name.strip().lower()
        return next((s for s in self.skills if s.name.strip().lower() == key), None)


ENTRY_TYPES: list[type[Entry]] = [Experience, Project, Education, Certification, Achievement, Answer]
FOLDERS: dict[str, type[Entry]] = {t.folder: t for t in ENTRY_TYPES}
