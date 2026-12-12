"""LinkedIn profile model, and the mapping from the Resume schema and from LinkedIn exports.

`None` means "unknown" (the export doesn't include it, so ask the user); an empty value means
"known to be empty". The scorer turns unknowns into questions instead of penalties.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from resume_kit.schema import Resume


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class Experience(_Model):
    title: str = ""
    company: str = ""
    location: str = ""
    startDate: str = ""
    endDate: str = ""
    description: str = Field("", description="The free-text box under the role (max 2,000 chars)")


class EducationEntry(_Model):
    school: str = ""
    degree: str = ""
    field: str = ""
    startDate: str = ""
    endDate: str = ""


class Certification(_Model):
    name: str = ""
    issuer: str = ""
    date: str = ""


class LanguageEntry(_Model):
    name: str = ""
    proficiency: str = ""


class FeaturedItem(_Model):
    title: str = ""
    url: str = ""
    kind: str = Field("", description="post, article, link, media, project...")


class LinkedInProfile(_Model):
    name: str = ""
    headline: str = ""
    about: str = ""
    location: str = ""
    custom_url: str | None = Field(None, description="Public profile URL; None = unknown")
    open_to_work: bool | None = Field(None, description="None = unknown (not in the exports)")
    experience: list[Experience] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    top_skills: list[str] = Field(default_factory=list, description="Skills pinned as 'Top skills' (up to 5)")
    skills_complete: bool = Field(True, description="False when only the top skills are known (PDF export)")
    featured: list[FeaturedItem] | None = Field(None, description="None = unknown (not in the exports)")
    certifications: list[Certification] = Field(default_factory=list)
    languages: list[LanguageEntry] = Field(default_factory=list)
    source: str = ""

    def plain_text(self) -> str:
        parts = [self.headline, self.about]
        for e in self.experience:
            parts += [e.title, e.company, e.description]
        parts += self.skills + self.top_skills + [c.name for c in self.certifications]
        parts += [f"{e.degree} {e.field}" for e in self.education]
        return "\n".join(p for p in parts if p)


def work_description(summary: str, highlights: list[str]) -> str:
    """Resume role (summary + bullets) -> one LinkedIn description box."""
    lines = [summary.strip()] if summary.strip() else []
    lines += [f"• {h.strip()}" for h in highlights if h.strip()]
    return "\n".join(lines)


def profile_from_resume(resume: Resume, source: str = "") -> LinkedInProfile:
    """Map a Resume to the LinkedIn sections. Fields a resume can't tell (featured, open to work)
    stay None (unknown). For a LinkedIn PDF only the 3 'Top skills' are exported."""
    b = resume.basics
    urls = [p.url for p in b.profiles] + [b.url]
    custom_url = next((u for u in urls if "linkedin.com/in/" in u.lower()), None)
    skills: list[str] = []
    for s in resume.skills:
        # a grouped resume skill ("Backend": [Python, Go]) is a category label, not a LinkedIn skill
        for name in s.keywords or [s.name]:
            if name and name.lower() not in {x.lower() for x in skills}:
                skills.append(name)
    from_pdf = source == "linkedin_pdf"
    return LinkedInProfile(
        name=b.name,
        headline=b.label,
        about=b.summary,
        location=", ".join(x for x in (b.location.city, b.location.region) if x),
        custom_url=custom_url,
        experience=[Experience(title=w.position, company=w.name, location=w.location, startDate=w.startDate,
                               endDate=w.endDate, description=work_description(w.summary, w.highlights))
                    for w in resume.work],
        education=[EducationEntry(school=e.institution, degree=e.studyType, field=e.area,
                                  startDate=e.startDate, endDate=e.endDate) for e in resume.education],
        skills=skills,
        top_skills=skills[:3] if from_pdf else [],
        skills_complete=not from_pdf,
        certifications=[Certification(name=c.name, issuer=c.issuer, date=c.date) for c in resume.certificates],
        languages=[LanguageEntry(name=lang.language, proficiency=lang.fluency) for lang in resume.languages],
        source=source or "resume",
    )


def load_profile(path: str | Path) -> LinkedInProfile:
    """Load a profile from a LinkedIn PDF/ZIP export, a profile JSON, or a resume JSON."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        return coerce_profile(data)
    from resume_kit.parsers import parse_file

    result = parse_file(path)
    if result.resume is None:
        raise ValueError(f"{path.name} isn't a LinkedIn export: structure it to a resume JSON first.")
    return profile_from_resume(result.resume, result.source)


def coerce_profile(data: dict | str | LinkedInProfile | Resume) -> LinkedInProfile:
    """Accept a LinkedInProfile, a Resume, or their dict/JSON forms (resume = has 'basics')."""
    if isinstance(data, LinkedInProfile):
        return data
    if isinstance(data, Resume):
        return profile_from_resume(data)
    if isinstance(data, str):
        data = json.loads(data)
    if "basics" in data:
        return profile_from_resume(Resume.model_validate(data))
    return LinkedInProfile.model_validate(data)


# LinkedIn's auto-generated URLs end in a hash: /in/jane-doe-4b2a19c7. A custom one doesn't.
_DEFAULT_URL = re.compile(r"linkedin\.com/in/[^/?#]*-[0-9a-f]{6,}/?$", re.IGNORECASE)


def is_default_url(url: str) -> bool:
    return bool(_DEFAULT_URL.search(url.strip()))
