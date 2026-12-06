"""Best-effort parser for LinkedIn's "Save to PDF" profile export.

How users get it: open your profile -> More -> Save to PDF.
The layout is predictable (sidebar with Contact / Top Skills / Languages, main column with
name, headline, Summary, Experience, Education), so rules get most of it right. The agent
should still check the result against `raw_text`.
"""

from __future__ import annotations

import re

from resume_kit.parsers.base import ParseResult
from resume_kit.parsers.linkedin_zip import to_iso_date
from resume_kit.schema import Basics, Certificate, Education, Language, Profile, Resume, Skill, Work

_HEADINGS = {
    "contact": "contact", "contato": "contact", "contacto": "contact",
    "top skills": "skills", "principais competências": "skills", "aptitudes principales": "skills",
    "languages": "languages", "idiomas": "languages",
    "certifications": "certifications", "certificações": "certifications",
    "honors-awards": "honors", "publications": "publications",
    "summary": "summary", "resumo": "summary", "extracto": "summary",
    "experience": "experience", "experiência": "experience", "experiencia": "experience",
    "education": "education", "formação acadêmica": "education", "educación": "education",
}

_MONTH = r"(?:[A-Za-zçé]+\.?(?: de)?)"
_DATE_RANGE = re.compile(
    rf"^(?P<start>{_MONTH} \d{{4}}|\d{{4}})\s*[-–]\s*"
    rf"(?P<end>{_MONTH} \d{{4}}|\d{{4}}|Present|o momento|actualidad|Presente)"
    rf"(?:\s*\((?P<duration>[^)]*)\))?$",
    re.IGNORECASE,
)
_DURATION = re.compile(r"^\d+\s+(years?|yrs?|months?|mos?|anos?|meses?|mês|año?s?)\b", re.IGNORECASE)
_PAGE = re.compile(r"^(Page|Página)\s+\d+\s+(of|de)\s+\d+$", re.IGNORECASE)
_PRESENT = {"present", "o momento", "actualidad", "presente"}


def is_linkedin_pdf(text: str) -> bool:
    return "linkedin.com/in/" in text and bool(re.search(r"^(Page|Página) 1 (of|de) \d+$", text, re.M))


def _split(lines: list[str]) -> tuple[list[str], dict[str, list[str]]]:
    preamble: list[str] = []
    sections: dict[str, list[str]] = {}
    current: list[str] = preamble
    for line in lines:
        key = _HEADINGS.get(line.lower())
        if key:
            current = sections.setdefault(key, [])
        else:
            current.append(line)
    return preamble, sections


def _parse_experience(lines: list[str]) -> list[Work]:
    anchors = [i for i, ln in enumerate(lines) if _DATE_RANGE.match(ln)]
    jobs: list[Work] = []
    for n, i in enumerate(anchors):
        m = _DATE_RANGE.match(lines[i])
        title = lines[i - 1] if i >= 1 else ""
        company_idx = i - 2
        if company_idx >= 0 and _DURATION.match(lines[company_idx]):  # multi-role company header
            company_idx -= 1
        company = lines[company_idx] if company_idx >= 0 else ""
        if company_idx < 0 or (jobs and company_idx <= anchors[n - 1]):
            company = jobs[-1].name if jobs else ""  # another role at the same company

        body_end = anchors[n + 1] - 2 if n + 1 < len(anchors) else len(lines)
        if n + 1 < len(anchors) and _DURATION.match(lines[anchors[n + 1] - 2]):
            body_end -= 2
        body = lines[i + 1 : max(i + 1, body_end)]
        location = ""
        if body and len(body[0]) < 60 and not body[0].endswith("."):
            location, body = body[0], body[1:]

        bullets = [b.lstrip("-•*–▪· ").strip() for b in body if b[:1] in "-•*–▪·"]
        summary = " ".join(b for b in body if b[:1] not in "-•*–▪·")
        end = m["end"]
        jobs.append(Work(
            name=company, position=title, location=location,
            startDate=to_iso_date(m["start"]),
            endDate="" if end.lower() in _PRESENT else to_iso_date(end),
            summary=summary, highlights=bullets,
        ))
    return jobs


def _parse_education(lines: list[str]) -> list[Education]:
    out: list[Education] = []
    i = 0
    while i < len(lines):
        institution = lines[i]
        detail = lines[i + 1] if i + 1 < len(lines) else ""
        degree, _, dates = detail.partition("·")
        years = re.findall(r"\d{4}", dates)
        area = ""
        if "," in degree:
            degree, area = (s.strip() for s in degree.split(",", 1))
        out.append(Education(
            institution=institution, studyType=degree.strip(), area=area,
            startDate=years[0] if years else "", endDate=years[1] if len(years) > 1 else "",
        ))
        i += 2
    return out


def parse_linkedin_pdf(text: str) -> ParseResult:
    lines = [ln.strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln and not _PAGE.match(ln)]
    preamble, sec = _split(lines)

    contact = sec.get("contact", [])
    email = next((c for c in contact if re.match(r"[^@\s]+@[^@\s]+\.\w+$", c)), "")
    url_line = next((c for c in contact if "linkedin.com/in/" in c), "")

    # The name/headline/location block sits right before Summary/Experience in the main column.
    # With LinkedIn's layout it ends up at the end of the last sidebar section.
    sidebar_keys = [k for k in ("contact", "skills", "languages", "certifications", "honors", "publications") if k in sec]
    head = sec[sidebar_keys[-1]] if sidebar_keys else preamble
    name, headline, location = "", "", ""
    if len(head) >= 3:
        name, headline, location = head[-3], head[-2], head[-1]
        sec[sidebar_keys[-1]] = head[:-3] if sidebar_keys else head

    resume = Resume(
        basics=Basics(
            name=name, label=headline, email=email,
            summary=" ".join(sec.get("summary", [])),
            profiles=[Profile(network="LinkedIn", url=url_line)] if url_line else [],
        ),
        work=_parse_experience(sec.get("experience", [])),
        education=_parse_education(sec.get("education", [])),
        skills=[Skill(name=s) for s in sec.get("skills", [])],
        languages=[Language(language=l.split("(")[0].strip(),
                            fluency=l.split("(")[1].rstrip(")") if "(" in l else "")
                   for l in sec.get("languages", [])],
        certificates=[Certificate(name=c) for c in sec.get("certifications", [])],
    )
    resume.basics.location.city = location

    return ParseResult(
        source="linkedin_pdf",
        raw_text=text,
        sections={k: "\n".join(v) for k, v in sec.items()},
        resume=resume,
        warnings=["LinkedIn PDF parsing is rule-based: verify names, dates and companies against raw_text."],
    )
