"""Render a Resume to HTML, Markdown or PDF."""

from __future__ import annotations

import calendar
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape

from resume_kit.schema import Resume


def fmt_date(value: str) -> str:
    """'2021-03' -> 'Mar 2021', '2021' -> '2021'."""
    if not value:
        return ""
    parts = value.split("-")
    if len(parts) >= 2 and parts[1].isdigit() and 1 <= int(parts[1]) <= 12:
        return f"{calendar.month_abbr[int(parts[1])]} {parts[0]}"
    return value


_env = Environment(loader=PackageLoader("resume_kit", "templates"), autoescape=select_autoescape(["html", "j2"]))
_env.filters["fmt_date"] = fmt_date


def available_templates() -> list[str]:
    return sorted(n.removesuffix(".html.j2") for n in _env.list_templates() if n.endswith(".html.j2"))


def to_html(resume: Resume, template: str = "classic") -> str:
    return _env.get_template(f"{template}.html.j2").render(r=resume)


def to_markdown(resume: Resume) -> str:
    b = resume.basics
    out = [f"# {b.name}"]
    if b.label:
        out.append(f"**{b.label}**")
    contact = [x for x in (b.email, b.phone, b.location.city, b.url, *(p.url for p in b.profiles)) if x]
    if contact:
        out.append(" | ".join(contact))
    if b.summary:
        out += ["", "## Summary", b.summary]
    if resume.work:
        out += ["", "## Experience"]
        for w in resume.work:
            dates = f"{fmt_date(w.startDate)} - {fmt_date(w.endDate) or 'Present'}"
            out += ["", f"### {w.position} - {w.name}", f"*{dates}{' | ' + w.location if w.location else ''}*"]
            if w.summary:
                out.append(w.summary)
            out += [f"- {h}" for h in w.highlights]
    if resume.projects:
        out += ["", "## Projects"]
        for p in resume.projects:
            out += ["", f"### {p.name}", *([p.description] if p.description else []), *(f"- {h}" for h in p.highlights)]
    if resume.education:
        out += ["", "## Education"]
        for e in resume.education:
            degree = ", ".join(x for x in (e.studyType, e.area) if x)
            dates = " - ".join(x for x in (fmt_date(e.startDate), fmt_date(e.endDate)) if x)
            out.append(f"- **{e.institution}**{' - ' + degree if degree else ''}{' (' + dates + ')' if dates else ''}")
    if resume.skills:
        out += ["", "## Skills", ", ".join(s.name for s in resume.skills)]
    if resume.certificates:
        out += ["", "## Certifications", *(f"- {c.name}{' - ' + c.issuer if c.issuer else ''}" for c in resume.certificates)]
    if resume.languages:
        out += ["", "## Languages", ", ".join(f"{l.language} ({l.fluency})" if l.fluency else l.language for l in resume.languages)]
    return "\n".join(out) + "\n"


def to_pdf(resume: Resume, output: str | Path, template: str = "classic") -> Path:
    """Render to PDF with headless Chromium. Needs: pip install 'resume-kit[pdf]' && playwright install chromium"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "PDF export needs Playwright: pip install 'resume-kit[pdf]' && playwright install chromium"
        ) from exc
    output = Path(output)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(to_html(resume, template), wait_until="load")
        page.pdf(path=str(output), format="A4", prefer_css_page_size=True, print_background=True)
        browser.close()
    return output
