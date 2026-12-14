"""Build a Resume or LinkedIn sections from the vault, and record new facts (interview answers)."""

from __future__ import annotations

import json
import re
import unicodedata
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
from resume_kit.matching import _STOPWORDS, KNOWN_TERMS

_RESUME = {"resume", "both"}
_LINKEDIN = {"linkedin", "both"}


# Role words -> related tags/terms. Keys are accent-free, lowercase role words (en/pt/es).
ROLE_SYNONYMS: dict[str, list[str]] = {
    "backend": ["backend", "api", "apis", "server", "database", "sql", "microservices", "python", "java", "go"],
    "back-end": ["backend"], "frontend": ["frontend", "ui", "react", "javascript", "typescript", "css", "html"],
    "front-end": ["frontend"], "fullstack": ["fullstack", "backend", "frontend"], "full-stack": ["fullstack"],
    "full": ["fullstack"], "web": ["web", "frontend", "javascript", "html", "css"],
    "mobile": ["mobile", "ios", "android", "kotlin", "swift", "react native"],
    "data": ["data", "sql", "python", "etl", "analytics", "spark", "airflow", "pandas"],
    "dados": ["data"], "datos": ["data"], "analytics": ["analytics", "data", "sql"],
    "ml": ["ml", "machine learning", "python", "pytorch", "tensorflow"], "ai": ["ai", "ml", "llm", "llms"],
    "ia": ["ai"], "devops": ["devops", "infra", "ci/cd", "docker", "kubernetes", "terraform", "aws"],
    "sre": ["sre", "infra", "reliability", "devops"], "platform": ["platform", "infra", "devops"],
    "infrastructure": ["infra", "devops"], "cloud": ["cloud", "aws", "gcp", "azure", "infra"],
    "security": ["security"], "seguranca": ["security"], "qa": ["qa", "testing", "test automation"],
    "test": ["testing"], "lead": ["leadership", "mentoring"], "leader": ["leadership"],
    "lider": ["leadership"], "tech lead": ["leadership"], "manager": ["leadership", "management"],
    "gerente": ["leadership", "management"], "head": ["leadership", "management"],
    "staff": ["leadership", "architecture"], "principal": ["leadership", "architecture"],
    "architect": ["architecture", "system design"], "arquiteto": ["architecture"],
    "product": ["product", "product management"], "produto": ["product"], "php": ["php", "laravel"],
}


_ROLE_STOPWORDS = _STOPWORDS | set("""
de da do das dos e y en el la tech sr jr pleno engenheiro engenheira desenvolvedor desenvolvedora
analista ingeniero ingeniera desarrollador desarrolladora programador programadora
""".split())


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def role_terms(role: str) -> set[str]:
    """Tags/keywords a target role implies: its own words, known terms and synonyms."""
    low = _plain(role)
    words = re.findall(r"[a-z0-9+#./-]+", low)
    terms = {w for w in words if w not in _ROLE_STOPWORDS and len(w) > 1}
    terms |= {t for t in KNOWN_TERMS if re.search(rf"(?<![\w]){re.escape(t)}(?![\w])", low)}
    for key, syns in ROLE_SYNONYMS.items():
        if key in words or (" " in key and key in low):
            terms |= set(syns)
    for t in list(terms):  # one level of synonym chaining ("full-stack" -> fullstack -> backend...)
        terms |= set(ROLE_SYNONYMS.get(t, []))
    return terms


def _hits(terms: set[str], tags: list[str], *texts: str) -> int:
    """Relevance: a shared tag counts 2, a term found in the text counts 1."""
    score = 2 * len(terms & {t.lower() for t in tags})
    text = _plain(" ".join(texts))
    words = set(re.findall(r"[a-z0-9+#./-]+", text))
    return score + sum(1 for t in terms if (t in text if " " in t else t in words))


def _wanted(item_tags: list[str], tags: set[str] | None) -> bool:
    """Untagged items always go in; tagged ones only when they share a requested tag."""
    return not tags or not item_tags or bool(tags & {t.lower() for t in item_tags})


def _bullets(highlights: list[Highlight], tags: set[str] | None, lang: str | None, vis: set[str],
             rank: set[str] | None = None) -> list[str]:
    keep = [h for h in highlights
            if h.visibility in vis and _wanted(h.tags, tags) and (not lang or not h.lang or h.lang == lang)]
    if rank:  # bullets that match the target first (stable, so the user's order breaks ties)
        keep.sort(key=lambda h: -_hits(rank, h.tags, h.text))
    return [h.text for h in keep]


def _by_start(entries: list[Entry]) -> list[Any]:
    return sorted(entries, key=lambda e: (bool(getattr(e, "current", False)), getattr(e, "start", "") or ""),
                  reverse=True)


def _visible(entries: list[Entry], vis: set[str], tags: set[str] | None) -> list[Any]:
    return [e for e in entries if e.visibility in vis and _wanted(e.tags, tags)]


def _vault_tags(vault: Vault) -> set[str]:
    tags = {t.lower() for e in vault.entries.values() for t in e.tags}
    tags |= {t.lower() for t in vault.profile.variants}
    for e in vault.entries.values():
        for h in getattr(e, "highlights", []):
            tags |= {t.lower() for t in h.tags}
    return tags


def to_resume(vault: Vault, target_role: str | None = None, tags: list[str] | None = None,
              lang: str | None = None) -> rs.Resume:
    """Assemble a Resume from entries visible on resumes (visibility resume/both).

    Selection: untagged entries and bullets are always kept; tagged ones only when they share a tag
    with the filter. The filter is `tags` when given, otherwise the tags implied by `target_role`
    (`role_terms`) that the vault actually uses. Bullets, projects and skills are then ordered by
    relevance to both (shared tags, tech and words). `lang` keeps bullets with that `lang` or none.
    A profile variant (`variants.<tag>` in profile.md) whose tag is in the filter replaces the
    headline, summary and skill section; the first explicit tag with a variant wins.
    `target_role` becomes the headline unless that variant has one.
    """
    explicit = {t.lower() for t in tags} if tags else set()
    implied = role_terms(target_role) if target_role else set()
    tagset = explicit or (implied & _vault_tags(vault)) or None
    rank = explicit | implied
    p = vault.profile
    variant = p.variant(list(tags) if tags else sorted(tagset or ()))
    basics = rs.Basics(
        name=p.name, label=(variant and variant.headline) or target_role or p.headline,
        email=p.email, phone=p.phone, url=p.url,
        summary=(variant and variant.summary) or p.summary, location=rs.Location(city=p.location),
        profiles=[rs.Profile(network=link.network, url=link.url) for link in p.links],
    )
    work = [rs.Work(name=e.company, position=e.title, location=e.location, startDate=e.start,
                    endDate="" if e.current else e.end, summary=e.summary,
                    highlights=_bullets(e.highlights, tagset, lang, _RESUME, rank))
            for e in _by_start(_visible(vault.of_type(Experience), _RESUME, tagset))]
    projects = _by_start(_visible(vault.of_type(Project), _RESUME, tagset))
    if rank:  # most relevant projects first
        projects.sort(key=lambda e: -_hits(rank, [*e.tags, *e.tech], e.name, e.description))
    projects = [rs.Project(name=e.name, description=e.description, url=e.url,
                           highlights=_bullets(e.highlights, tagset, lang, _RESUME, rank)) for e in projects]
    education = [rs.Education(institution=e.institution, area=e.area, studyType=e.degree,
                              startDate=e.start, endDate=e.end)
                 for e in _by_start(_visible(vault.of_type(Education), _RESUME, tagset))]
    certs = [rs.Certificate(name=e.name, issuer=e.issuer, date=e.date)
             for e in sorted(_visible(vault.of_type(Certification), _RESUME, tagset),
                             key=lambda e: e.date, reverse=True)]
    if variant and variant.skills:  # the variant's own section, in the user's order
        skills = [rs.Skill(name=c, keywords=list(names)) for c, names in variant.skills.items()]
    else:
        skills = _skills(vault.skills.skills, _RESUME)
        if rank:
            skills.sort(key=lambda s: -_hits(rank, [s.name, *s.keywords]))
    return rs.Resume(basics=basics, work=work, projects=projects, education=education, certificates=certs,
                     skills=skills,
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
    `story` (appends the answer to the entry body), `dates` (value = {start, end, current}),
    `skills` or `skills.<name>` on entry "skills" (value = {name, level, years, evidence} or entry ids),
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
                field=field or "", tags=list(tags or []), sources=[src])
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
    elif field == "dates":
        dates = value if isinstance(value, dict) else {}
        unknown = set(dates) - {"start", "end", "current"}
        if not dates or unknown:
            raise ValueError("field 'dates' needs value {start, end, current}")
        previous = {k: getattr(target, k) for k in dates}
        for k, v in dates.items():
            setattr(target, k, v)
    elif entry == "skills" and (field is None or field == "skills" or field.startswith("skills.")):
        name = field.split(".", 1)[1] if field and "." in field else None
        if isinstance(value, dict):
            data = {"name": name, **value} if name else value
        else:  # a plain answer to "where did you use X?" is evidence when it names an entry id
            data = {"name": name or value or answer}
            if name and value:
                data["evidence"] = [value] if isinstance(value, str) else list(value)
        item = SkillItem.model_validate(data)
        existing = vault.skills.find(item.name)
        if existing:
            previous = existing.model_dump(exclude={"sources"})
            for k, v in item.model_dump(exclude_unset=True).items():
                setattr(existing, k, sorted({*existing.evidence, *v}) if k == "evidence" else v)
            item = existing
        else:
            vault.skills.skills.append(item)
        item.sources.append(src)
        qa.field = f"skills.{item.name}"  # so the skill's evidence gap counts as answered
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
