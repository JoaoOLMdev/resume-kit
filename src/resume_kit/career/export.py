"""Build a Resume or LinkedIn sections from the vault, and record new facts (interview answers)."""

from __future__ import annotations

import json
from typing import Any

from resume_kit import schema as rs
from resume_kit.career.models import (
    Answer,
    Certification,
    Education,
    Entry,
    Experience,
    Highlight,
    Metric,
    Project,
    SkillItem,
    Source,
    today,
)
from resume_kit.career.store import Vault, slugify

_RESUME = {"resume", "both"}
_LINKEDIN = {"linkedin", "both"}


def _wanted(item_tags: list[str], tags: set[str] | None) -> bool:
    """Untagged items always go in; tagged ones only when they share a requested tag."""
    return not tags or not item_tags or bool(tags & {t.lower() for t in item_tags})


def _bullets(highlights: list[Highlight], tags: set[str] | None, lang: str | None, vis: set[str]) -> list[str]:
    keep = [h for h in highlights
            if h.visibility in vis and _wanted(h.tags, tags) and (not lang or not h.lang or h.lang == lang)]
    if tags:  # bullets tagged for the target first
        keep.sort(key=lambda h: not (tags & {t.lower() for t in h.tags}))
    return [h.text for h in keep]


def _by_start(entries: list[Entry]) -> list[Any]:
    return sorted(entries, key=lambda e: (bool(getattr(e, "current", False)), getattr(e, "start", "") or ""),
                  reverse=True)


def _visible(entries: list[Entry], vis: set[str], tags: set[str] | None) -> list[Any]:
    return [e for e in entries if e.visibility in vis and _wanted(e.tags, tags)]


def to_resume(vault: Vault, target_role: str | None = None, tags: list[str] | None = None,
              lang: str | None = None) -> rs.Resume:
    """Assemble a Resume from entries visible on resumes (visibility resume/both).

    `tags` keeps untagged entries/bullets plus those sharing a tag (matching bullets first);
    `lang` keeps bullets with that `lang` or none; `target_role` becomes the headline.
    """
    tagset = {t.lower() for t in tags} if tags else None
    p = vault.profile
    basics = rs.Basics(
        name=p.name, label=target_role or p.headline, email=p.email, phone=p.phone, url=p.url,
        summary=p.summary, location=rs.Location(city=p.location),
        profiles=[rs.Profile(network=link.network, url=link.url) for link in p.links],
    )
    work = [rs.Work(name=e.company, position=e.title, location=e.location, startDate=e.start,
                    endDate="" if e.current else e.end, summary=e.summary,
                    highlights=_bullets(e.highlights, tagset, lang, _RESUME))
            for e in _by_start(_visible(vault.of_type(Experience), _RESUME, tagset))]
    projects = [rs.Project(name=e.name, description=e.description, url=e.url,
                           highlights=_bullets(e.highlights, tagset, lang, _RESUME))
                for e in _by_start(_visible(vault.of_type(Project), _RESUME, tagset))]
    education = [rs.Education(institution=e.institution, area=e.area, studyType=e.degree,
                              startDate=e.start, endDate=e.end)
                 for e in _by_start(_visible(vault.of_type(Education), _RESUME, tagset))]
    certs = [rs.Certificate(name=e.name, issuer=e.issuer, date=e.date)
             for e in sorted(_visible(vault.of_type(Certification), _RESUME, tagset),
                             key=lambda e: e.date, reverse=True)]
    return rs.Resume(basics=basics, work=work, projects=projects, education=education, certificates=certs,
                     skills=_skills(vault.skills.skills, _RESUME),
                     languages=[rs.Language(language=x.language, fluency=x.fluency) for x in p.languages])


def _skills(items: list[SkillItem], vis: set[str]) -> list[rs.Skill]:
    groups: dict[str, list[str]] = {}
    out: list[rs.Skill] = []
    for s in items:
        if s.visibility not in vis:
            continue
        if s.category:
            groups.setdefault(s.category, []).append(s.name)
        else:
            out.append(rs.Skill(name=s.name, level=s.level))
    return [rs.Skill(name=c, keywords=names) for c, names in groups.items()] + out


def to_linkedin_sections(vault: Vault) -> dict:
    """Plain data for LinkedIn sections, from entries visible on LinkedIn (visibility linkedin/both)."""
    p = vault.profile

    def describe(summary: str, highlights: list[Highlight]) -> str:
        bullets = _bullets(highlights, None, None, _LINKEDIN)
        return "\n".join([summary, *[f"• {b}" for b in bullets]] if summary else [f"• {b}" for b in bullets])

    return {
        "headline": p.headline,
        "about": p.summary,
        "location": p.location,
        "experience": [{"id": e.id, "title": e.title, "company": e.company, "employment_type": e.employment_type,
                        "location": e.location, "start": e.start, "end": "" if e.current else e.end,
                        "current": e.current, "description": describe(e.summary, e.highlights),
                        "skills": list(e.tech)}
                       for e in _by_start(_visible(vault.of_type(Experience), _LINKEDIN, None))],
        "education": [{"id": e.id, "school": e.institution, "degree": e.degree, "field": e.area,
                       "start": e.start, "end": e.end}
                      for e in _by_start(_visible(vault.of_type(Education), _LINKEDIN, None))],
        "certifications": [{"id": e.id, "name": e.name, "issuer": e.issuer, "date": e.date, "url": e.url}
                           for e in _visible(vault.of_type(Certification), _LINKEDIN, None)],
        "projects": [{"id": e.id, "name": e.name, "url": e.url, "start": e.start, "end": e.end,
                      "description": describe(e.description, e.highlights)}
                     for e in _by_start(_visible(vault.of_type(Project), _LINKEDIN, None))],
        "skills": [s.name for s in vault.skills.skills if s.visibility in _LINKEDIN],
        "languages": [x.model_dump() for x in p.languages],
    }


# ---- writing facts back ---------------------------------------------------------

_LIST_FIELDS = {"tech", "tags", "target_roles", "related"}


def add_fact(vault: Vault, question: str, answer: str, entry: str | None = None, field: str | None = None,
             value: Any = None, tags: list[str] | None = None, source: str = "interview") -> dict:
    """Save an interview answer to `qa/`, and optionally apply it to one field of an entry.

    The answer is the user's own word, so it is applied directly; the previous value is returned.
    Special fields: `metrics` (value = {value, unit, context, verified}), `highlights` (adds a bullet),
    `story` (appends the answer to the entry body), `skills` on entry "skills" (value = {name, level, ...}),
    list fields (`tech`, `tags`, `target_roles`, `related`) append. Anything else is set.
    """
    if isinstance(value, str) and value[:1] in "[{":
        try:
            value = json.loads(value)
        except ValueError:
            pass
    target = vault.get(entry) if entry else None  # fail before writing anything on a wrong id
    src = Source(kind=source if source in {"interview", "user"} else "interview")  # type: ignore[arg-type]
    qa = Answer(question=question, body=answer.strip() + "\n", related=[entry] if entry else [],
                tags=list(tags or []), sources=[src])
    qa = vault.add(qa, f"{today()}-{slugify(question, 50)}")
    result: dict[str, Any] = {"answer_id": qa.id}
    if target is None:
        return result

    src = src.model_copy(update={"ref": qa.id})
    previous: Any = None
    if field == "story":
        target.body = target.body.rstrip("\n") + f"\n\n{answer.strip()}\n"
    elif field == "metrics":
        metric = Metric.model_validate(value if isinstance(value, dict) else {"value": value, "context": answer})
        target.metrics.append(metric)  # type: ignore[attr-defined]
    elif field == "highlights":
        target.highlights.append(Highlight.model_validate(value or answer))  # type: ignore[attr-defined]
    elif entry == "skills" and field in (None, "skills"):
        item = SkillItem.model_validate(value if isinstance(value, dict) else {"name": value or answer})
        existing = vault.skills.find(item.name)
        if existing:
            previous = existing.model_dump(exclude={"sources"})
            for k, v in item.model_dump(exclude_unset=True).items():
                setattr(existing, k, sorted({*existing.evidence, *v}) if k == "evidence" else v)
            item = existing
        else:
            vault.skills.skills.append(item)
        item.sources.append(src)
    elif field:
        if field not in type(target).model_fields or field in {"id", "body", "sources", "updated"}:
            raise ValueError(f"'{field}' is not a field of {type(target).__name__}")
        previous = getattr(target, field)
        new = answer if value is None else value
        if field in _LIST_FIELDS:
            new = [*previous, *([new] if isinstance(new, str) else new)]
        setattr(target, field, new)
        target.__class__.model_validate(target.model_dump())  # fail early on a wrong type
    target.add_source(src)
    target.touch()
    result.update(entry=target.id, field=field, previous=previous)
    return result
