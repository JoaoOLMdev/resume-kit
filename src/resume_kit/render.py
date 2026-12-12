"""Render a Resume to HTML, Markdown or PDF."""

from __future__ import annotations

import calendar
import re
import shutil
import subprocess
import tempfile
import unicodedata
import warnings
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape

from resume_kit.schema import Resume

# Section headings and month names per output language. Headings in the resume's own language
# matter: a Portuguese resume with English headings reads as sloppy and some ATS mis-detect it.
LABELS: dict[str, dict[str, str]] = {
    "en": {"summary": "Summary", "experience": "Experience", "projects": "Projects", "education": "Education",
           "skills": "Skills", "certifications": "Certifications", "languages": "Languages", "present": "Present"},
    "pt": {"summary": "Resumo Profissional", "experience": "Experiência Profissional", "projects": "Projetos",
           "education": "Formação Acadêmica", "skills": "Competências Técnicas", "certifications": "Certificações",
           "languages": "Idiomas", "present": "Atual"},
    "es": {"summary": "Resumen Profesional", "experience": "Experiencia Profesional", "projects": "Proyectos",
           "education": "Formación Académica", "skills": "Habilidades Técnicas", "certifications": "Certificaciones",
           "languages": "Idiomas", "present": "Actual"},
}
MONTHS = {
    "en": [calendar.month_abbr[i] for i in range(1, 13)],
    "pt": ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"],
    "es": ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"],
}
_LANG_HINTS = {
    "pt": {"de", "e", "em", "com", "para", "não", "uma", "dos", "das", "no", "na", "ção"},
    "es": {"de", "y", "en", "con", "para", "una", "los", "las", "el", "del", "ción"},
    "en": {"the", "and", "with", "for", "to", "of", "in", "a", "on"},
}


def detect_language(resume: Resume) -> str:
    """Guess the resume language (en/pt/es) from common words in its text."""
    words = resume.plain_text().lower().split()
    scores = {lang: sum(w in hints for w in words) for lang, hints in _LANG_HINTS.items()}
    scores["pt"] += sum(w.endswith(("ção", "ções", "ão")) for w in words)
    scores["es"] += sum(w.endswith(("ción", "ciones")) for w in words)
    return max(scores, key=scores.get) if any(scores.values()) else "en"


def _resolve_lang(resume: Resume, lang: str) -> str:
    lang = detect_language(resume) if lang == "auto" else lang
    if lang not in LABELS:
        raise ValueError(f"Unsupported language '{lang}'. Use one of: auto, {', '.join(LABELS)}")
    return lang


def fmt_date(value: str, lang: str = "en") -> str:
    """'2021-03' -> 'Mar 2021' (en) / 'mar 2021' (pt); '2021' -> '2021'."""
    if not value:
        return ""
    parts = value.split("-")
    if len(parts) >= 2 and parts[1].isdigit() and 1 <= int(parts[1]) <= 12:
        return f"{MONTHS.get(lang, MONTHS['en'])[int(parts[1]) - 1]} {parts[0]}"
    return value


_env = Environment(loader=PackageLoader("resume_kit", "templates"), autoescape=select_autoescape(["html", "j2"]))
_env.filters["fmt_date"] = fmt_date


def href(url: str) -> str:
    """'github.com/x' -> 'https://github.com/x'; 'a@b.com' -> 'mailto:a@b.com'. For clickable PDF links."""
    if "@" in url and "/" not in url:
        return f"mailto:{url}"
    return url if re.match(r"^[a-z]+://", url) else f"https://{url}"


_env.filters["href"] = href


def available_templates() -> list[str]:
    return sorted(n.removesuffix(".html.j2") for n in _env.list_templates() if n.endswith(".html.j2"))


def to_html(resume: Resume, template: str = "classic", lang: str = "auto") -> str:
    """lang: 'auto' (detect from the resume text), 'en', 'pt' or 'es'."""
    lang = _resolve_lang(resume, lang)
    if template not in available_templates():
        raise ValueError(f"Unknown template '{template}'. Use one of: {', '.join(available_templates())}")
    return _env.get_template(f"{template}.html.j2").render(r=resume, t=LABELS[lang], lang=lang)


def to_markdown(resume: Resume, lang: str = "auto") -> str:
    lang = _resolve_lang(resume, lang)
    t = LABELS[lang]
    b = resume.basics
    out = [f"# {b.name}"]
    if b.label:
        out.append(f"**{b.label}**")
    contact = [x for x in (b.email, b.phone, b.location.city, b.url, *(p.url for p in b.profiles)) if x]
    if contact:
        out.append(" | ".join(contact))
    if b.summary:
        out += ["", f"## {t['summary']}", b.summary]
    if resume.work:
        out += ["", f"## {t['experience']}"]
        for w in resume.work:
            dates = f"{fmt_date(w.startDate, lang)} - {fmt_date(w.endDate, lang) or t['present']}"
            out += ["", f"### {w.position} - {w.name}", f"*{dates}{' | ' + w.location if w.location else ''}*"]
            if w.summary:
                out.append(w.summary)
            out += [f"- {h}" for h in w.highlights]
    if resume.projects:
        out += ["", f"## {t['projects']}"]
        for p in resume.projects:
            out += ["", f"### {p.name}", *([p.description] if p.description else []), *(f"- {h}" for h in p.highlights)]
    if resume.education:
        out += ["", f"## {t['education']}"]
        for e in resume.education:
            degree = ", ".join(x for x in (e.studyType, e.area) if x)
            dates = " - ".join(x for x in (fmt_date(e.startDate, lang), fmt_date(e.endDate, lang)) if x)
            out.append(f"- **{e.institution}**{' - ' + degree if degree else ''}{' (' + dates + ')' if dates else ''}")
    if resume.skills:
        out += ["", f"## {t['skills']}"]
        out += [f"- **{s.name}:** {', '.join(s.keywords)}" if s.keywords else f"- {s.name}" for s in resume.skills]
    if resume.certificates:
        out += ["", f"## {t['certifications']}",
                *(f"- {c.name}{' - ' + c.issuer if c.issuer else ''}" for c in resume.certificates)]
    if resume.languages:
        out += ["", f"## {t['languages']}",
                ", ".join(f"{l.language} ({l.fluency})" if l.fluency else l.language for l in resume.languages)]
    return "\n".join(out) + "\n"


_BROWSERS = [
    "chrome", "google-chrome", "chromium", "chromium-browser", "msedge", "microsoft-edge",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]


def _find_browser() -> str | None:
    for b in _BROWSERS:
        found = shutil.which(b) or (b if Path(b).is_file() else None)
        if found:
            return found
    return None


def to_pdf(resume: Resume, output: str | Path, template: str = "classic", lang: str = "auto") -> Path:
    """Render to PDF with headless Chromium: Playwright if installed ('resume-kit[pdf]'),
    otherwise an installed Chrome or Edge."""
    output = Path(output).resolve()
    html = to_html(resume, template, lang)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sync_playwright = None

    if sync_playwright is None:
        browser = _find_browser()
        if not browser:
            raise RuntimeError(
                "PDF export needs Chrome/Edge installed, or Playwright: "
                "pip install 'resume-kit[pdf]' && playwright install chromium"
            ) from None
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "resume.html"
            src.write_text(html, encoding="utf-8")
            subprocess.run(
                [browser, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                 f"--print-to-pdf={output}", src.as_uri()],
                check=True, capture_output=True, timeout=120,
            )
        if not output.exists():
            raise RuntimeError(f"{browser} did not produce {output}")
        return output
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(html, wait_until="load")
        page.pdf(path=str(output), format="A4", prefer_css_page_size=True, print_background=True)
        browser.close()
    return output


DEFAULT_OUTPUT_DIR = Path("output")


class PageFitWarning(UserWarning):
    """A rendered resume has more pages than its career length warrants."""


def pdf_page_count(path: str | Path) -> int:
    import pymupdf

    with pymupdf.open(path) as doc:
        return doc.page_count


def page_fit(resume: Resume, pdf_path: str | Path, max_pages: int | None = None) -> dict:
    """Page count of a rendered PDF against the limit: 1 page under 10 years of experience, 2 from
    there on (`scoring.ats.recommended_pages`), unless `max_pages` is given.
    Returns {pages, max_pages, fits, message}."""
    from resume_kit.scoring.ats import recommended_pages, years_of_experience

    limit = max_pages or recommended_pages(resume)
    pages = pdf_page_count(pdf_path)
    fits = pages <= limit
    message = (f"{pages} page(s), within the {limit}-page limit." if fits else
               f"The PDF has {pages} pages; aim for {limit} for {years_of_experience(resume):g} years of "
               "experience. Cut older roles to 1-2 bullets, drop repeated points, or shorten the summary.")
    return {"pages": pages, "max_pages": limit, "fits": fits, "message": message}


def slugify(text: str) -> str:
    """'Zoë Núñez Gonçalves' -> 'zoe-nunez-goncalves'."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-") or "resume"


def publish(resume: Resume, fmt: str = "pdf", lang: str = "auto", template: str = "classic",
            out_dir: str | Path = DEFAULT_OUTPUT_DIR, variant: str = "") -> Path:
    """Write the final version to <out_dir>/<name>/: '<name>-cv-<lang>[-<variant>].<fmt>' plus
    'resume-<lang>[-<variant>].json' (the source of truth to edit and re-render later).
    `variant` names a tailored version after its target technology (e.g. 'laravel', 'react'), not the
    company: one variant serves every job for that stack, and it doesn't overwrite the general one.
    Re-publishing the same lang + variant overwrites it.
    A PDF longer than `page_fit` allows emits a PageFitWarning (the file is still written)."""
    lang = _resolve_lang(resume, lang)
    slug = slugify(resume.basics.name)
    suffix = f"{lang}-{slugify(variant)}" if variant else lang
    folder = Path(out_dir) / slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"resume-{suffix}.json").write_text(resume.model_dump_json(indent=2), encoding="utf-8")
    target = folder / f"{slug}-cv-{suffix}.{fmt}"
    if fmt == "pdf":
        pdf = to_pdf(resume, target, template, lang)
        fit = page_fit(resume, pdf)
        if not fit["fits"]:
            warnings.warn(fit["message"], PageFitWarning, stacklevel=2)
        return pdf
    if fmt == "md":
        target.write_text(to_markdown(resume, lang), encoding="utf-8")
    elif fmt == "html":
        target.write_text(to_html(resume, template, lang), encoding="utf-8")
    else:
        raise ValueError(f"Unsupported format '{fmt}': use pdf, html or md")
    return target.resolve()
