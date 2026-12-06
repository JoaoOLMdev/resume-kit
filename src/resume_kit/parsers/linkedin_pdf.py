"""Parser for LinkedIn's "Save to PDF" profile export.

How users get it: open your profile -> More -> Save to PDF.

LinkedIn renders every element with a distinct font size, so lines are classified by size
(relative to the body text, so small layout changes don't break it):
    main column : name (largest) > section heading > company / school > job title > body text
    sidebar     : section heading > item text
Grey text is metadata (location). The agent should still check the result against raw_text.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from resume_kit.parsers.base import ParseResult
from resume_kit.parsers.linkedin_zip import to_iso_date
from resume_kit.schema import (
    Basics,
    Certificate,
    Education,
    Language,
    Location,
    Profile,
    Resume,
    Skill,
    Work,
)

_HEADINGS = {
    "contact": "contact", "contato": "contact", "contacto": "contact", "coordonnées": "contact",
    "top skills": "skills", "principais competências": "skills", "aptitudes principales": "skills",
    "languages": "languages", "idiomas": "languages", "langues": "languages",
    "certifications": "certifications", "certificações": "certifications", "certificaciones": "certifications",
    "honors-awards": "honors", "honors & awards": "honors", "prêmios": "honors",
    "publications": "publications", "publicações": "publications", "publicaciones": "publications",
    "summary": "summary", "resumo": "summary", "extracto": "summary", "résumé": "summary",
    "experience": "experience", "experiência": "experience", "experiencia": "experience", "expérience": "experience",
    "education": "education", "formação acadêmica": "education", "educación": "education", "formation": "education",
}

_MONTH = r"(?:[^\W\d_]+\.?(?: de)?)"
_DATE_RANGE = re.compile(
    rf"^(?P<start>{_MONTH} \d{{4}}|\d{{4}})\s*[-–]\s*"
    rf"(?P<end>{_MONTH} \d{{4}}|\d{{4}}|Present|Presente|o momento|actualidad|aujourd'hui)"
    rf"(?:\s*\((?P<duration>[^)]*)\))?$",
    re.IGNORECASE,
)
_DURATION = re.compile(r"^\d+\s+(years?|yrs?|months?|mos?|anos?|meses?|mês|años?|ans?|mois)\b", re.IGNORECASE)
_PAGE = re.compile(r"^(Page|Página)\s+\d+\s+(of|de)\s+\d+$", re.IGNORECASE)
_PRESENT = {"present", "presente", "o momento", "actualidad", "aujourd'hui"}
_BULLET = ("-", "•", "*", "–", "▪", "·")
_SIDEBAR_MAX_X = 150  # sidebar text starts at x≈22, main column at x≈224


@dataclass
class _Line:
    text: str
    size: float
    grey: bool
    x: float


def is_linkedin_pdf(text: str) -> bool:
    return "linkedin.com/in/" in text and bool(re.search(r"(Page|Página) 1 (of|de) \d+", text))


def _read_lines(path: str | Path) -> list[_Line]:
    lines: list[_Line] = []
    with pymupdf.open(path) as doc:
        for page in doc:
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    spans = [s for s in line["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    text = " ".join(s["text"].strip() for s in spans)
                    if _PAGE.match(text):
                        continue
                    first = spans[0]
                    r, g, b = (first["color"] >> 16) & 255, (first["color"] >> 8) & 255, first["color"] & 255
                    grey = min(r, g, b) > 120 and max(r, g, b) < 200
                    lines.append(_Line(text, round(first["size"], 1), grey, first["bbox"][0]))
    return lines


def _join_wrapped(texts: list[str]) -> list[str]:
    """Join visual line wraps: a line ending in '-' or followed by a lowercase start continues."""
    out: list[str] = []
    for t in texts:
        if out and ((out[-1].endswith("-") and not out[-1].endswith(" -")) or t[:1].islower()):
            out[-1] = out[-1] + t if out[-1].endswith("-") else f"{out[-1]} {t}"
        else:
            out.append(t)
    return out


def _description(texts: list[str]) -> tuple[str, list[str]]:
    """Split body lines into (summary text, bullets), joining wrapped lines."""
    summary: list[str] = []
    bullets: list[str] = []
    for t in texts:
        if t.startswith(_BULLET):
            bullets.append(t.lstrip("".join(_BULLET)).strip())
        elif bullets:
            bullets[-1] += " " + t
        else:
            summary.append(t)
    return " ".join(summary), bullets


def _parse_experience(lines: list[_Line], body: float) -> list[Work]:
    jobs: list[Work] = []
    company = ""
    pending_title: str | None = None
    current: dict | None = None

    def flush() -> None:
        if current:
            summary, bullets = _description(current["body"])
            jobs.append(Work(name=current["company"], position=current["title"], location=current["location"],
                             startDate=current["start"], endDate=current["end"], summary=summary, highlights=bullets))

    for ln in lines:
        if ln.size >= body + 1.3:  # company
            flush()
            current, company, pending_title = None, ln.text, None
        elif ln.size >= body + 0.5:  # job title (may wrap over 2 lines)
            if pending_title is not None and current is None:
                pending_title += " " + ln.text
            else:
                flush()
                current, pending_title = None, ln.text
        elif (m := _DATE_RANGE.match(ln.text)) and pending_title is not None:
            end = m["end"]
            current = {"company": company, "title": pending_title, "location": "", "body": [],
                       "start": to_iso_date(m["start"]),
                       "end": "" if end.lower() in _PRESENT else to_iso_date(end)}
            pending_title = None
        elif current is not None:
            if ln.grey and not current["location"] and not current["body"]:
                current["location"] = ln.text
            else:
                current["body"].append(ln.text)
        # else: total-duration line under a multi-role company header -> skip
    flush()
    return jobs


def _parse_education(lines: list[_Line], body: float) -> list[Education]:
    out: list[Education] = []
    for ln in lines:
        if ln.size >= body + 1.3:
            out.append(Education(institution=ln.text))
        elif out:
            out[-1].area = f"{out[-1].area} {ln.text}".strip()  # temporarily hold the detail text
    for e in out:
        degree, _, dates = e.area.partition("·")
        years = re.findall(r"\d{4}", dates)
        study, _, area = degree.partition(",")
        e.studyType, e.area = study.strip(), area.strip()
        e.startDate = years[0] if years else ""
        e.endDate = years[1] if len(years) > 1 else ""
    return out


def parse_linkedin_pdf(path: str | Path) -> ParseResult:
    lines = _read_lines(path)
    raw_text = "\n".join(ln.text for ln in lines)
    sidebar = [ln for ln in lines if ln.x < _SIDEBAR_MAX_X]
    main = [ln for ln in lines if ln.x >= _SIDEBAR_MAX_X]
    if not main:
        return ParseResult(source="linkedin_pdf", raw_text=raw_text,
                           warnings=["Unrecognised LinkedIn PDF layout: structure raw_text manually."])

    # --- sidebar: heading -> items
    side_body = Counter(ln.size for ln in sidebar).most_common(1)[0][0] if sidebar else 0
    side: dict[str, list[str]] = {}
    key = None
    for ln in sidebar:
        if ln.size > side_body + 1 and ln.text.lower() in _HEADINGS:
            key = _HEADINGS[ln.text.lower()]
            side.setdefault(key, [])
        elif key:
            side[key].append(ln.text)

    # --- main column: name, headline, location, then sections
    body = Counter(ln.size for ln in main).most_common(1)[0][0]
    name_size = max(ln.size for ln in main)
    name_idx = next(i for i, ln in enumerate(main) if ln.size == name_size)
    name = main[name_idx].text
    headline_parts, location, i = [], "", name_idx + 1
    while i < len(main) and main[i].text.lower() not in _HEADINGS:
        if main[i].grey:
            location = main[i].text
        else:
            headline_parts.append(main[i].text)
        i += 1
    sections: dict[str, list[_Line]] = {}
    key = None
    for ln in main[i:]:
        if ln.size > body + 2 and ln.text.lower() in _HEADINGS:
            key = _HEADINGS[ln.text.lower()]
            sections.setdefault(key, [])
        elif key:
            sections[key].append(ln)

    contact = side.get("contact", [])
    email = next((c for c in contact if re.fullmatch(r"[^@\s]+@[^@\s]+\.\w+", c)), "")
    phone = next((re.sub(r"\s*\(.*\)$", "", c) for c in contact if re.match(r"^\+?[\d\s().-]{8,}", c)), "")
    url = ""
    for n, c in enumerate(contact):
        if "linkedin.com/in/" in c:
            url = c
            for nxt in contact[n + 1:]:
                if nxt.startswith("("):
                    break
                url += nxt
    languages = []
    for item in side.get("languages", []):
        lang, _, fluency = item.partition("(")
        languages.append(Language(language=lang.strip(), fluency=fluency.rstrip(")").strip()))

    summary_lines = [ln.text for ln in sections.get("summary", [])]
    resume = Resume(
        basics=Basics(
            name=name, label=" ".join(headline_parts), email=email, phone=phone,
            summary=" ".join(summary_lines), location=Location(city=location),
            profiles=[Profile(network="LinkedIn", url=url)] if url else [],
        ),
        work=_parse_experience(sections.get("experience", []), body),
        education=_parse_education(sections.get("education", []), body),
        skills=[Skill(name=s) for s in side.get("skills", [])],
        languages=languages,
        certificates=[Certificate(name=c) for c in _join_wrapped(side.get("certifications", []))],
    )
    return ParseResult(
        source="linkedin_pdf",
        raw_text=raw_text,
        sections={k: "\n".join(ln.text for ln in v) for k, v in sections.items()} | {k: "\n".join(v) for k, v in side.items()},
        resume=resume,
        warnings=[
            "LinkedIn PDF parsing is layout-based: verify names, dates and companies against raw_text.",
            "The PDF export only includes your 'Top skills' (3). The full skills list is in the data export ZIP.",
        ],
    )
