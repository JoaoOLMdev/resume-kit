"""Checks that bring the internal score closer to external ATS scanners.

External scanners (Jobscan-style) parse the experience section into title / company / dates /
location, count years of experience from the dates, look for standard sections, and reward skills
that show up inside the experience (not only in a skills list) and quantified bullets. A resume can
read better to a human and still lose points there: a real depth rewrite that turned bullets into
prose, dropped numbers and put qualifiers in titles raised our score while an external ATS fell,
mostly in "experience". These rules catch that shape. None of them asks for invented numbers.
"""

from __future__ import annotations

import re
from datetime import date

from resume_kit.schema import Resume

_ISO_DATE = re.compile(r"^(19|20)\d{2}(-(0[1-9]|1[0-2]))?(-\d{2})?$")
# "Developer (intern)", "Analyst | Data", "Engineer - Payments / Checkout": qualifiers ATS title
# matching doesn't understand. Standard forms are "Developer Intern" / "Estagiário de Desenvolvimento".
_TITLE_NOISE = re.compile(r"[()|\[\]]|\s[-–/]\s")
_WORD = re.compile(r"[\wÀ-ÿ'-]+")

# Above this many words per bullet, on average, bullets read as paragraphs.
AVG_BULLET_WORDS_MAX = 32
# Rough capacity of one A4 page in the classic template; used only to warn early, before rendering.
WORDS_PER_PAGE = 480
# Careers this long may use two pages; shorter ones should fit on one.
SENIOR_YEARS = 10


def _ym(value: str) -> tuple[int, int] | None:
    if not _ISO_DATE.match(value or ""):
        return None
    parts = value.split("-")
    return int(parts[0]), int(parts[1]) if len(parts) > 1 else 1


def years_of_experience(resume: Resume, today: date | None = None) -> float:
    """Years between the earliest start date and the latest end date (today for current roles).
    Overlaps aren't subtracted: this is the span an ATS reads, not a precise total."""
    today = today or date.today()
    starts, ends = [], []
    for w in resume.work:
        start = _ym(w.startDate)
        if not start:
            continue
        starts.append(start)
        ends.append((today.year, today.month) if not w.endDate else _ym(w.endDate) or start)
    if not starts:
        return 0.0
    first, last = min(starts), max(ends)
    return max(0.0, round((last[0] - first[0]) + (last[1] - first[1]) / 12, 1))


def recommended_pages(resume: Resume) -> int:
    """1 page under 10 years of experience, 2 from there on (the common recruiter rule of thumb)."""
    return 2 if years_of_experience(resume) >= SENIOR_YEARS else 1


def _contains_term(text: str, term: str) -> bool:
    term = term.strip().lower()
    if not term:
        return True
    # word boundaries that also work for "C#", "Node.js", "CI/CD"
    return re.search(rf"(?<![\w]){re.escape(term)}(?![\w])", text) is not None


def unevidenced_skills(resume: Resume) -> tuple[list[str], int]:
    """Skills listed in `skills` that never appear in work/project text. Returns (missing, total)."""
    terms = []
    for s in resume.skills:
        terms += s.keywords or ([s.name] if s.name else [])
    text_parts = [resume.basics.summary]
    for w in resume.work:
        text_parts += [w.position, w.summary, *w.highlights]
    for p in resume.projects:
        text_parts += [p.name, p.description, *p.highlights]
    text = "\n".join(text_parts).lower()
    missing = [t for t in dict.fromkeys(terms) if not _contains_term(text, t)]
    return missing, len(dict.fromkeys(terms))


def check_ats(resume: Resume, metric: re.Pattern) -> tuple[list, dict]:
    """Return (issues, stats). `metric` is the scorer's metric regex (passed in to avoid a cycle)."""
    from resume_kit.scoring.rules import Issue

    issues: list[Issue] = []

    # Experience entries in the standard form an ATS parses: title, company, ISO dates, location
    for i, w in enumerate(resume.work):
        where = f"work[{i}]"
        role = w.position or w.name or where
        if not w.position:
            issues.append(Issue(severity="high", category="experience", location=f"{where}.position",
                                message=f"No job title for '{w.name or where}'.",
                                hint="ATS scanners match job titles first; use the exact title you held."))
        elif len(w.position) > 60 or _TITLE_NOISE.search(w.position):
            issues.append(Issue(severity="low", category="ats", location=f"{where}.position", text=w.position,
                                message="Job title has extra qualifiers (parentheses, '|', ' - ').",
                                hint="Write the title as one standard phrase ATS can match, e.g. 'Developer Intern' "
                                     "instead of 'Developer (intern)'. Keep it truthful: don't drop 'intern'."))
        if not w.name:
            issues.append(Issue(severity="medium", category="experience", location=f"{where}.name",
                                message=f"No company name for '{role}'."))
        for field in ("startDate", "endDate"):
            value = getattr(w, field)
            if value and not _ISO_DATE.match(value):
                issues.append(Issue(severity="medium", category="experience", location=f"{where}.{field}",
                                    text=value, message=f"Non-standard date '{value}' for '{role}'.",
                                    hint="Use YYYY-MM: ATS scanners compute years of experience from these dates."))
        if re.fullmatch(r"(19|20)\d{2}", w.startDate or "") and i < 3:
            issues.append(Issue(severity="low", category="ats", location=f"{where}.startDate", text=w.startDate,
                                message=f"Year-only start date for '{role}'.",
                                hint="Add the month (YYYY-MM) if you know it: some ATS count year-only dates as fewer months."))
    current = [i for i, w in enumerate(resume.work) if w.startDate and not w.endDate]
    if len(current) > 1:
        issues.append(Issue(severity="low", category="experience", location="work",
                            message=f"{len(current)} roles have no end date (all read as current).",
                            hint="Fill the end date of past roles; leave it empty only for jobs you still hold."))
    if len(resume.work) >= 2 and not any(w.location for w in resume.work):
        issues.append(Issue(severity="low", category="ats", location="work",
                            message="No role has a location.",
                            hint="Add 'City, Country' or 'Remote' per role: many ATS parse and filter on it."))

    # Quantified results per recent role. Lower severity than the global metric check: it points
    # at where a real number may exist, it must never become a reason to invent one.
    for i, w in enumerate(resume.work[:2]):
        if len(w.highlights) >= 3 and not any(metric.search(h) for h in w.highlights):
            issues.append(Issue(severity="low", category="experience", location=f"work[{i}].highlights",
                                message=f"No bullet in '{w.position or w.name}' has a number.",
                                hint="ATS experience scores weigh quantified results. Ask the user for a real "
                                     "figure (team, users, volume, frequency); if none exists, leave it out."))

    # Standard sections
    if not resume.education:
        issues.append(Issue(severity="medium", category="ats", location="education",
                            message="No Education section.",
                            hint="ATS scanners look for it even for experienced profiles; list the highest degree or course."))

    # Skills evidenced in experience
    missing, total = unevidenced_skills(resume)
    if total >= 4 and missing:
        ratio = len(missing) / total
        if ratio > 0.25:
            issues.append(Issue(severity="medium" if ratio > 0.5 else "low", category="ats", location="skills",
                                text=", ".join(missing[:10]),
                                message=f"{len(missing)} of {total} listed skills never appear in your experience.",
                                hint="ATS scanners weigh skills used in a role above a bare list. Name the key ones "
                                     "in the bullet where you really used them; drop the ones you didn't use."))

    # Prose-like bullets
    bullets = resume.all_bullets()
    avg_words = sum(len(_WORD.findall(t)) for _, t in bullets) / len(bullets) if bullets else 0.0
    if len(bullets) >= 3 and avg_words > AVG_BULLET_WORDS_MAX:
        issues.append(Issue(severity="medium", category="style", location="work",
                            message=f"Bullets average {avg_words:.0f} words: they read as paragraphs.",
                            hint="Keep bullets to 1-2 lines (15-30 words). Depth comes from precise nouns, not longer sentences."))

    # Length against career length
    years = years_of_experience(resume)
    word_count = len(resume.plain_text().split())
    pages_ok = 2 if years >= SENIOR_YEARS else 1
    est_pages = round(word_count / WORDS_PER_PAGE, 1)
    if est_pages > pages_ok and word_count <= 1000:  # > 1000 words is already flagged by the length rule
        issues.append(Issue(severity="low" if pages_ok == 2 else "medium", category="length", location="resume",
                            message=f"About {est_pages} pages of text for {years:g} years of experience.",
                            hint=f"Aim for {pages_ok} page{'s' if pages_ok > 1 else ''}: cut older roles to 1-2 bullets "
                                 "and drop bullets that repeat a point."))

    stats = {
        "years_experience": years,
        "skills_evidenced_pct": round(100 * (total - len(missing)) / total, 1) if total else 0.0,
        "avg_bullet_words": round(avg_words, 1),
        "est_pages": est_pages,
    }
    return issues, stats
