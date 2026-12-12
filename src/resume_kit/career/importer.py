"""Merge parsed resumes and LinkedIn exports into the vault.

Rules: a matching entry gets its empty fields filled and list fields extended (bullets, tech);
a field that already has a different value is NEVER overwritten: it goes to the conflicts report
so the user decides. Every touched entry records the source.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from resume_kit.career.models import (
    Certification,
    Education,
    Entry,
    Experience,
    Highlight,
    Language,
    Link,
    Project,
    SkillItem,
    Source,
)
from resume_kit.career.store import STORY_TEMPLATE, Vault, experience_slug, slugify
from resume_kit.parsers.base import ParseResult
from resume_kit.schema import Resume


class Conflict(BaseModel):
    entry: str
    field: str
    vault_value: Any
    incoming_value: Any
    source: str


class ImportReport(BaseModel):
    source: str
    added: list[str] = Field(default_factory=list)
    updated: dict[str, list[str]] = Field(default_factory=dict, description="entry id -> fields filled")
    conflicts: list[Conflict] = Field(default_factory=list)

    def summary(self) -> str:
        return (f"{self.source}: {len(self.added)} added, {len(self.updated)} updated, "
                f"{len(self.conflicts)} conflicts")


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value)).strip().lower()


def _same_date(a: str, b: str) -> bool:
    """'2021-03' and '2021-03-01' are the same fact at different precision."""
    return a.startswith(b) or b.startswith(a)


def _same_text(a: str, b: str, threshold: int = 90) -> bool:
    return fuzz.token_set_ratio(_norm(a), _norm(b)) >= threshold


def _company_key(name: str) -> str:
    name = _norm(name)
    return re.sub(r"\b(inc|ltd|llc|ltda|s\.?a|corp|gmbh|me|eireli)\b\.?", "", name).strip(" ,.-")


def _overlap(a_start: str, a_end: str, b_start: str, b_end: str) -> bool | None:
    """Do two date ranges overlap? None when there aren't enough dates to tell."""
    if not a_start or not b_start:
        return None
    hi = "9999"
    return a_start[:7] <= (b_end or hi)[:7] and b_start[:7] <= (a_end or hi)[:7]


class _Merger:
    def __init__(self, vault: Vault, source: Source):
        self.vault, self.source = vault, source
        self.report = ImportReport(source=f"{source.kind}:{source.ref}" if source.ref else source.kind)

    def _label(self) -> str:
        return self.report.source

    def field(self, entry: Entry, name: str, incoming: Any, *, date: bool = False, key=_norm) -> None:
        if incoming in ("", None, [], False):
            return
        current = getattr(entry, name)
        if current in ("", None, [], False):
            setattr(entry, name, incoming)
            self._filled(entry, name)
            return
        same = _same_date(str(current), str(incoming)) if date else key(current) == key(incoming)
        if not same:
            self.report.conflicts.append(Conflict(entry=entry.id, field=name, vault_value=current,
                                                  incoming_value=incoming, source=self._label()))

    def extend(self, entry: Entry, name: str, items: list[str]) -> None:
        current: list = getattr(entry, name)
        for item in items:
            texts = [c.text if isinstance(c, Highlight) else c for c in current]
            if not item or any(_same_text(t, item) for t in texts):
                continue
            current.append(Highlight(text=item) if name == "highlights" else item)
            self._filled(entry, name)

    def _filled(self, entry: Entry, name: str) -> None:
        fields = self.report.updated.setdefault(entry.id, [])
        if name not in fields:
            fields.append(name)

    def finish(self, entry: Entry, is_new: bool) -> None:
        added_source = entry.add_source(self.source)
        if is_new:
            self.report.added.append(entry.id)
            self.report.updated.pop(entry.id, None)
        if is_new or added_source or entry.id in self.report.updated:
            entry.touch()

    def find(self, candidates: list[Entry], score) -> Entry | None:
        best = max(candidates, key=score, default=None)
        return best if best is not None and score(best) > 0 else None


def _merge_resume(vault: Vault, resume: Resume, source: Source) -> ImportReport:
    m = _Merger(vault, source)
    b = resume.basics

    # profile
    p = vault.profile
    loc = ", ".join(x for x in (b.location.city, b.location.region, b.location.countryCode) if x)
    for name, val in (("name", b.name), ("headline", b.label), ("email", b.email), ("phone", b.phone),
                      ("url", b.url), ("location", loc), ("summary", b.summary)):
        m.field(p, name, val)
    for prof in b.profiles:
        if prof.url and not any(_norm(link.url) == _norm(prof.url) for link in p.links):
            p.links.append(Link(network=prof.network, url=prof.url))
            m._filled(p, "links")
    for lang in resume.languages:
        if lang.language and not any(_norm(x.language) == _norm(lang.language) for x in p.languages):
            p.languages.append(Language(language=lang.language, fluency=lang.fluency))
            m._filled(p, "languages")
    m.finish(p, False)

    # experience: same company and overlapping dates, or same company and a similar title
    for w in resume.work:
        def score(e: Entry, w=w) -> int:
            assert isinstance(e, Experience)
            if fuzz.ratio(_company_key(e.company), _company_key(w.name)) < 90:
                return 0
            ov = _overlap(e.start, e.end, w.startDate, w.endDate)
            title = fuzz.token_set_ratio(_norm(e.title), _norm(w.position))
            if ov is False:
                return 0
            if ov is None:
                return title if title >= 80 else 0
            return 100 + title
        entry = m.find(vault.of_type(Experience), score)
        is_new = entry is None
        if entry is None:
            entry = Experience(company=w.name, title=w.position, body=STORY_TEMPLATE)
            vault.add(entry, experience_slug(Experience(company=w.name, title=w.position, start=w.startDate)))
        assert isinstance(entry, Experience)
        m.field(entry, "company", w.name, key=_company_key)  # "Acme Ltd" and "Acme" are one company
        for name, val in (("title", w.position), ("location", w.location), ("summary", w.summary)):
            m.field(entry, name, val)
        m.field(entry, "start", w.startDate, date=True)
        if w.endDate:
            m.field(entry, "end", w.endDate, date=True)
        elif w.startDate and not entry.end and not entry.current:
            entry.current = True
            m._filled(entry, "current")
        m.extend(entry, "highlights", w.highlights)
        m.finish(entry, is_new)

    def simple(etype: type[Entry], key: str, incoming_key: str, make, fields: dict) -> None:
        entry = m.find(vault.of_type(etype), lambda e: int(_same_text(getattr(e, key), incoming_key, 88)))
        is_new = entry is None
        if entry is None:
            entry = vault.add(make(), slugify(incoming_key))
        for name, val in fields.items():
            m.field(entry, name, val, date=name in {"start", "end", "date"})
        m.finish(entry, is_new)

    for ed in resume.education:
        if ed.institution:
            simple(Education, "institution", ed.institution, lambda ed=ed: Education(institution=ed.institution),
                   {"degree": ed.studyType, "area": ed.area, "start": ed.startDate, "end": ed.endDate})
    for c in resume.certificates:
        if c.name:
            simple(Certification, "name", c.name, lambda c=c: Certification(name=c.name),
                   {"issuer": c.issuer, "date": c.date})
    for pr in resume.projects:
        if not pr.name:
            continue
        entry = m.find(vault.of_type(Project), lambda e, pr=pr: int(_same_text(e.name, pr.name, 88)))
        is_new = entry is None
        if entry is None:
            entry = vault.add(Project(name=pr.name, body=STORY_TEMPLATE), slugify(pr.name))
        assert isinstance(entry, Project)
        m.field(entry, "description", pr.description)
        m.field(entry, "url", pr.url)
        m.extend(entry, "highlights", pr.highlights)
        m.finish(entry, is_new)

    # skills: union by name; a category name from the resume becomes the item's category
    sk = vault.skills
    touched = False
    for group in resume.skills:
        names = group.keywords or [group.name]
        category = group.name if group.keywords else ""
        for name in filter(None, names):
            item = sk.find(name)
            if item is None:
                item = SkillItem(name=name, level=group.level if not group.keywords else "", category=category)
                sk.skills.append(item)
                m._filled(sk, "skills")
                touched = True
            if not any(s.kind == source.kind and s.ref == source.ref for s in item.sources):
                item.sources.append(source)
                touched = True
    if touched:
        sk.touch()
    return m.report


def import_resume(vault: Vault, resume: Resume, ref: str = "", kind: str = "resume") -> ImportReport:
    """Merge a structured resume (JSON Resume schema) into the vault. Call `vault.save()` to persist."""
    return _merge_resume(vault, resume, Source(kind=kind, ref=ref))  # type: ignore[arg-type]


def import_linkedin(vault: Vault, parsed: ParseResult, ref: str = "") -> ImportReport:
    """Merge a parsed LinkedIn export (PDF or data .zip) into the vault."""
    if parsed.resume is None:
        raise ValueError("This parse result has no structured resume; only LinkedIn exports have one.")
    return _merge_resume(vault, parsed.resume, Source(kind="linkedin", ref=ref))


def import_file(vault: Vault, path: str | Path) -> ImportReport:
    """Import a resume JSON or a LinkedIn export (PDF/zip). Other files have no automatic structure:
    the agent structures them into the Resume schema first, saves the JSON, and imports that."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        return import_resume(vault, Resume.model_validate_json(path.read_text(encoding="utf-8")), ref=path.name)
    from resume_kit.parsers import parse_file

    parsed = parse_file(path)
    if parsed.source in ("linkedin_pdf", "linkedin_zip") and parsed.resume is not None:
        return import_linkedin(vault, parsed, ref=path.name)
    raise ValueError(f"{path.name} has no automatic structure. Structure it into the resume schema, save it as "
                     "JSON, then import the JSON.")
