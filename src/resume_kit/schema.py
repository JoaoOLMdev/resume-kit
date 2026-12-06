"""Resume data model, based on the JSON Resume standard (https://jsonresume.org/schema)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)


class Profile(_Model):
    network: str = ""
    username: str = ""
    url: str = ""


class Location(_Model):
    city: str = ""
    region: str = ""
    countryCode: str = ""


class Basics(_Model):
    name: str = ""
    label: str = Field("", description="Headline, e.g. 'Senior Backend Engineer'")
    email: str = ""
    phone: str = ""
    url: str = ""
    summary: str = ""
    location: Location = Field(default_factory=Location)
    profiles: list[Profile] = Field(default_factory=list)


class Work(_Model):
    name: str = Field("", description="Company name")
    position: str = ""
    location: str = ""
    startDate: str = Field("", description="ISO date: YYYY, YYYY-MM or YYYY-MM-DD")
    endDate: str = Field("", description="ISO date, or empty if current")
    summary: str = ""
    highlights: list[str] = Field(default_factory=list, description="Achievement bullets")


class Education(_Model):
    institution: str = ""
    area: str = ""
    studyType: str = ""
    startDate: str = ""
    endDate: str = ""


class Skill(_Model):
    name: str = ""
    level: str = ""
    keywords: list[str] = Field(default_factory=list)


class Project(_Model):
    name: str = ""
    description: str = ""
    url: str = ""
    highlights: list[str] = Field(default_factory=list)


class Certificate(_Model):
    name: str = ""
    issuer: str = ""
    date: str = ""


class Language(_Model):
    language: str = ""
    fluency: str = ""


class Resume(_Model):
    basics: Basics = Field(default_factory=Basics)
    work: list[Work] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    certificates: list[Certificate] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)

    def all_bullets(self) -> list[tuple[str, str]]:
        """Return (location, text) for every achievement bullet, e.g. ('work[0].highlights[2]', ...)."""
        out: list[tuple[str, str]] = []
        for i, w in enumerate(self.work):
            out += [(f"work[{i}].highlights[{j}]", h) for j, h in enumerate(w.highlights)]
        for i, p in enumerate(self.projects):
            out += [(f"projects[{i}].highlights[{j}]", h) for j, h in enumerate(p.highlights)]
        return out

    def plain_text(self) -> str:
        """Flatten the resume to text (used for keyword matching)."""
        b = self.basics
        parts = [b.name, b.label, b.summary]
        for w in self.work:
            parts += [w.position, w.name, w.summary, *w.highlights]
        for e in self.education:
            parts += [e.studyType, e.area, e.institution]
        for s in self.skills:
            parts += [s.name, *s.keywords]
        for p in self.projects:
            parts += [p.name, p.description, *p.highlights]
        parts += [c.name for c in self.certificates]
        return "\n".join(x for x in parts if x)


def json_schema() -> dict:
    """JSON Schema an agent should follow when converting raw text into a Resume."""
    return Resume.model_json_schema()
