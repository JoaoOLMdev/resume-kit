"""Career vault <-> LinkedIn optimizer, through the vault's public API only.

- `profile_from_vault`: the LinkedIn profile the vault describes (entries visible on linkedin/both).
- `draft_from_vault`: section drafts from that profile, plus the story bodies and metrics. Unverified
  metrics are listed apart, each with a question, and never go into the draft text.
- `compare_vault`: facts the vault shows on the resume but LinkedIn lacks, and the reverse.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from rapidfuzz import fuzz

from resume_kit import schema as rs
from resume_kit.linkedin.draft import LinkedInDraft, linkedin_from_resume
from resume_kit.linkedin.model import (
    Certification,
    EducationEntry,
    Experience,
    LanguageEntry,
    LinkedInProfile,
)
from resume_kit.linkedin.scoring import LinkedInIssue

if TYPE_CHECKING:
    from resume_kit.career import Vault

_MARKS = "-•*–▪·"


def _load(vault: Vault | str | None) -> Vault:
    from resume_kit.career import Vault

    return vault if isinstance(vault, Vault) else Vault.load(vault)


def profile_from_vault(vault: Vault | str | None = None) -> LinkedInProfile:
    """Map `career.to_linkedin_sections` (plain dicts) onto a LinkedInProfile.
    Featured and Open to Work aren't vault facts: they stay None (unknown -> asked)."""
    from resume_kit.career import to_linkedin_sections

    v = _load(vault)
    s = to_linkedin_sections(v)
    links = [link.url for link in v.profile.links] + [v.profile.url]
    custom_url = next((u for u in links if "linkedin.com/in/" in u.lower()), None)
    return LinkedInProfile(
        name=v.profile.name,
        headline=s.get("headline", ""),
        about=s.get("about", ""),
        location=s.get("location", ""),
        custom_url=custom_url,
        experience=[Experience(title=e.get("title", ""), company=e.get("company", ""), location=e.get("location", ""),
                               startDate=e.get("start", ""), endDate=e.get("end", ""),
                               description=e.get("description", "")) for e in s.get("experience", [])],
        education=[EducationEntry(school=e.get("school", ""), degree=e.get("degree", ""), field=e.get("field", ""),
                                  startDate=e.get("start", ""), endDate=e.get("end", ""))
                   for e in s.get("education", [])],
        skills=list(dict.fromkeys(s.get("skills", []))),
        certifications=[Certification(name=c.get("name", ""), issuer=c.get("issuer", ""), date=c.get("date", ""))
                        for c in s.get("certifications", [])],
        languages=[LanguageEntry(name=x.get("language", ""), proficiency=x.get("fluency", ""))
                   for x in s.get("languages", [])],
        source="vault",
    )


def _as_resume(p: LinkedInProfile) -> rs.Resume:
    """LinkedIn profile -> Resume, splitting each description into summary + bullets."""
    work = []
    for e in p.experience:
        lines = [ln.strip() for ln in e.description.splitlines() if ln.strip()]
        bullets = [ln.lstrip(_MARKS).strip() for ln in lines if ln.startswith(tuple(_MARKS))]
        summary = " ".join(ln for ln in lines if not ln.startswith(tuple(_MARKS)))
        work.append(rs.Work(name=e.company, position=e.title, location=e.location, startDate=e.startDate,
                            endDate=e.endDate, summary=summary, highlights=bullets))
    return rs.Resume(
        basics=rs.Basics(name=p.name, label=p.headline, summary=p.about, location=rs.Location(city=p.location)),
        work=work,
        skills=[rs.Skill(name=s) for s in p.skills],
        education=[rs.Education(institution=e.school, studyType=e.degree, area=e.field) for e in p.education],
        certificates=[rs.Certificate(name=c.name, issuer=c.issuer, date=c.date) for c in p.certifications],
    )


def _story(body: str) -> str:
    """The free text of an entry body, without empty template headings."""
    lines = [ln for ln in body.splitlines() if ln.strip() and not re.fullmatch(r"#+\s*\w*\s*", ln.strip())]
    return "\n".join(lines).strip()


def _metric_text(m) -> str:
    unit = m.unit if m.unit == "%" else (f" {m.unit}" if m.unit else "")
    return f"{m.context}: {m.value}{unit}".strip(": ") if m.context else f"{m.value}{unit}"


def draft_from_vault(vault: Vault | str | None = None, target_role: str | None = None,
                     lang: str = "auto") -> LinkedInDraft:
    """Draft LinkedIn sections from the vault. Adds each LinkedIn-visible entry's story and metrics:
    verified metrics can be used as hooks; unverified ones are flagged and become questions."""
    from resume_kit.career import to_linkedin_sections

    v = _load(vault)
    profile = profile_from_vault(v)
    role = target_role or (v.profile.target_roles[0] if v.profile.target_roles else None)
    draft = linkedin_from_resume(_as_resume(profile), role, lang)

    stories: dict[str, str] = {}
    verified: list[dict] = []
    unverified: list[dict] = []
    sections = to_linkedin_sections(v)
    for item in [*sections.get("experience", []), *sections.get("projects", [])]:
        entry = v.get(item["id"])
        label = item.get("title") or item.get("name") or entry.id
        where = f" at {item['company']}" if item.get("company") else ""
        if story := _story(entry.body):
            stories[entry.id] = story
        for m in getattr(entry, "metrics", []):
            row = {"entry": entry.id, "role": f"{label}{where}", "value": m.value, "unit": m.unit,
                   "context": m.context, "text": _metric_text(m)}
            (verified if m.verified else unverified).append(row)
    draft.stories = stories
    draft.verified_metrics = verified
    draft.unverified_metrics = unverified
    draft.hook_candidates = [*(f"{r['text']} ({r['role']})" for r in verified), *draft.hook_candidates]
    for r in unverified:
        draft.questions.insert(0, f"Is this number right for {r['role']}: {r['text']}? "
                                  f"(unverified in the vault; confirm before using it)")
    draft.notes.append("Metrics marked unverified in the vault are kept out of the draft text until the user confirms them.")
    return draft


# ---- resume vs LinkedIn ------------------------------------------------------------

_SUFFIX = re.compile(r"\b(ltd|ltda|inc|llc|gmbh|s\.?a\.?|corp|co|plc|limited|group)\b\.?", re.IGNORECASE)


def _key(text: str) -> str:
    return re.sub(r"[^\w]+", " ", _SUFFIX.sub("", text.lower())).strip()


def _same(a: str, b: str) -> bool:
    a, b = _key(a), _key(b)
    return bool(a and b) and (a == b or fuzz.ratio(a, b) >= 85 or (min(len(a), len(b)) >= 4 and (a in b or b in a)))


def _facts(p: LinkedInProfile | rs.Resume) -> dict[str, list[tuple[str, str]]]:
    """(key text, label) per section, for the comparison."""
    if isinstance(p, rs.Resume):
        return {
            "experience": [(w.name, f"{w.position} at {w.name}") for w in p.work if w.name],
            "education": [(e.institution, " ".join(x for x in (e.studyType, e.area) if x) + f" at {e.institution}")
                          for e in p.education if e.institution],
            "certifications": [(c.name, c.name) for c in p.certificates if c.name],
            "skills": [(n, n) for s in p.skills for n in (s.keywords or [s.name]) if n],
        }
    return {
        "experience": [(e.company, f"{e.title} at {e.company}") for e in p.experience if e.company],
        "education": [(e.school, f"{e.degree} {e.field}".strip() + f" at {e.school}") for e in p.education if e.school],
        "certifications": [(c.name, c.name) for c in p.certifications if c.name],
        "skills": [(s, s) for s in p.skills],
    }


_SEVERITY = {"experience": "medium", "education": "low", "certifications": "low", "skills": "low"}


def compare_vault(vault: Vault | str | None, profile: LinkedInProfile | None = None) -> list[LinkedInIssue]:
    """Diff the vault's resume-visible facts against a LinkedIn profile (default: the vault's own
    LinkedIn-visible facts). Each difference is an issue with a question: it may be deliberate."""
    from resume_kit.career import to_resume

    v = _load(vault)
    linkedin = profile or profile_from_vault(v)
    resume_facts, li_facts = _facts(to_resume(v)), _facts(linkedin)
    issues: list[LinkedInIssue] = []
    for section in ("experience", "education", "certifications", "skills"):
        res, li = resume_facts[section], li_facts[section]
        only_resume = [label for k, label in res if not any(_same(k, k2) for k2, _ in li)]
        only_li = [label for k, label in li if not any(_same(k, k2) for k2, _ in res)]
        if section == "skills":
            if only_resume:
                issues.append(LinkedInIssue(
                    severity="low", section="consistency", location="skills",
                    message=f"Skills on your resume but not on LinkedIn: {', '.join(only_resume[:12])}.",
                    hint="LinkedIn recruiter search filters on Skills: add the ones you want to be found for.",
                    question=f"Add these skills to LinkedIn: {', '.join(only_resume[:8])}?"))
            if only_li:
                issues.append(LinkedInIssue(
                    severity="info", section="consistency", location="skills",
                    message=f"Skills on LinkedIn but not on your resume: {', '.join(only_li[:12])}.",
                    question=f"Should any of these go on your resume too: {', '.join(only_li[:8])}?"))
            continue
        for label in only_resume:
            issues.append(LinkedInIssue(
                severity=_SEVERITY[section], section="consistency", location=section,
                message=f"On your resume but missing on LinkedIn: {label}.",
                hint="Recruiters compare both; a missing role or degree reads as a gap or an inconsistency.",
                question=f"Add '{label}' to LinkedIn, or keep it resume-only (vault visibility: resume)?"))
        for label in only_li:
            issues.append(LinkedInIssue(
                severity="info", section="consistency", location=section,
                message=f"On LinkedIn but not on your resume: {label}.",
                question=f"Is '{label}' LinkedIn-only on purpose, or should the resume show it too?"))
    return issues
