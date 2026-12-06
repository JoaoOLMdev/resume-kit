"""Parse the LinkedIn data archive.

How users get it: LinkedIn -> Settings -> Data privacy -> Get a copy of your data.
The ZIP contains CSV files (Profile.csv, Positions.csv, Education.csv, Skills.csv, ...).
Column names below match LinkedIn's export; missing files are skipped.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import datetime
from pathlib import Path

from resume_kit.parsers.base import ParseResult
from resume_kit.schema import (
    Basics,
    Certificate,
    Education,
    Language,
    Location,
    Project,
    Resume,
    Skill,
    Work,
)


def _read_csv(zf: zipfile.ZipFile, name: str) -> list[dict[str, str]]:
    match = next((n for n in zf.namelist() if Path(n).name.lower() == name.lower()), None)
    if not match:
        return []
    text = zf.read(match).decode("utf-8-sig", errors="replace")
    return [{k.strip(): (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(io.StringIO(text))]


_MONTHS = {
    # English handled by strptime; Portuguese, Spanish and French here (full names and abbreviations)
    "janeiro": 1, "fevereiro": 2, "março": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
    "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
    "enero": 1, "febrero": 2, "marzo": 3, "mayo": 5, "junio": 6, "julio": 7,
    "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
    "janvier": 1, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "août": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12,
    "fev": 2, "mar": 3, "abr": 4, "mai.": 5, "ago": 8, "set": 9, "out": 10, "dez": 12,
}


def to_iso_date(value: str) -> str:
    """'Jan 2020' / 'julho de 2020' / 'enero de 2020' -> '2020-01'; '2020' -> '2020'."""
    value = value.strip()
    m = re.fullmatch(r"([^\W\d_]+)\.?(?:\s+de)?\s+(\d{4})", value)
    if m and m.group(1).lower() in _MONTHS:
        return f"{m.group(2)}-{_MONTHS[m.group(1).lower()]:02d}"
    for fmt, out in (("%b %Y", "%Y-%m"), ("%B %Y", "%Y-%m"), ("%d %b %Y", "%Y-%m-%d"),
                     ("%Y-%m-%d", "%Y-%m-%d"), ("%Y-%m", "%Y-%m"), ("%Y", "%Y")):
        try:
            return datetime.strptime(value, fmt).strftime(out)
        except ValueError:
            continue
    return value


def _bullets(description: str) -> tuple[str, list[str]]:
    """Split a LinkedIn description into (summary, bullet highlights)."""
    lines = [ln.strip() for ln in description.splitlines() if ln.strip()]
    bullet_marks = ("-", "•", "*", "–", "▪", "·")
    bullets = [ln.lstrip("".join(bullet_marks)).strip() for ln in lines if ln.startswith(bullet_marks)]
    summary = " ".join(ln for ln in lines if not ln.startswith(bullet_marks))
    return summary, bullets


def parse_linkedin_zip(path: str | Path) -> ParseResult:
    with zipfile.ZipFile(path) as zf:
        profile = (_read_csv(zf, "Profile.csv") or [{}])[0]
        emails = _read_csv(zf, "Email Addresses.csv")
        positions = _read_csv(zf, "Positions.csv")
        education = _read_csv(zf, "Education.csv")
        skills = _read_csv(zf, "Skills.csv")
        certs = _read_csv(zf, "Certifications.csv")
        languages = _read_csv(zf, "Languages.csv")
        projects = _read_csv(zf, "Projects.csv")

    warnings = []
    if not profile:
        warnings.append("Profile.csv not found: is this a LinkedIn data export?")

    primary_email = next((e.get("Email Address", "") for e in emails if e.get("Primary") == "Yes"), "")
    work = []
    for p in positions:
        summary, highlights = _bullets(p.get("Description", ""))
        work.append(Work(
            name=p.get("Company Name", ""), position=p.get("Title", ""), location=p.get("Location", ""),
            startDate=to_iso_date(p.get("Started On", "")), endDate=to_iso_date(p.get("Finished On", "")),
            summary=summary, highlights=highlights,
        ))

    resume = Resume(
        basics=Basics(
            name=f"{profile.get('First Name', '')} {profile.get('Last Name', '')}".strip(),
            label=profile.get("Headline", ""),
            summary=profile.get("Summary", ""),
            email=primary_email,
            location=Location(city=profile.get("Geo Location", "")),
        ),
        work=work,
        education=[Education(
            institution=e.get("School Name", ""), studyType=e.get("Degree Name", ""),
            area=e.get("Notes", ""), startDate=to_iso_date(e.get("Start Date", "")),
            endDate=to_iso_date(e.get("End Date", "")),
        ) for e in education],
        skills=[Skill(name=s.get("Name", "")) for s in skills if s.get("Name")],
        certificates=[Certificate(
            name=c.get("Name", ""), issuer=c.get("Authority", ""), date=to_iso_date(c.get("Started On", ""))
        ) for c in certs],
        languages=[Language(language=l.get("Name", ""), fluency=l.get("Proficiency", "")) for l in languages],
        projects=[Project(
            name=p.get("Title", ""), url=p.get("Url", ""), description=p.get("Description", "")
        ) for p in projects],
    )
    return ParseResult(source="linkedin_zip", raw_text=resume.plain_text(), resume=resume, warnings=warnings)
