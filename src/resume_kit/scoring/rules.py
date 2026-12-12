"""Deterministic resume checks. No LLM needed: fast, free and consistent.

The agent uses the issues as a to-do list, then does the judgment work (rewrites) itself.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from resume_kit.parsers.base import split_sections
from resume_kit.schema import Resume
from resume_kit.scoring.wordlists import (
    BUZZWORDS,
    FIRST_PERSON,
    GENERIC_PHRASES,
    NOUN_OPENERS,
    SKILL_LIST_LABELS,
    STRONG_VERBS,
    WEAK_OPENERS,
)

Severity = Literal["high", "medium", "low"]
Category = Literal["contact", "summary", "experience", "bullets", "style", "skills", "length", "ats"]

_PENALTY = {"high": 10, "medium": 4, "low": 1}
# A number counts as a metric only when it isn't glued to a word ("Windows11", "HTML5", "EC2" are
# names) and isn't a year ("2024" is a date, not an impact).
_METRIC = re.compile(
    r"(?<![^\W_])(?!(?:19|20)\d{2}\b)\d|%|\$|€|£|R\$|\b(one|two|three|four|five|ten|dozen|hundred|thousand|million"
    r"|dois|duas|três|quatro|cinco|dez|cem|mil|milhões)\b",
    re.IGNORECASE,
)
# "Sustentação Enterprise: Manutenção de ..." -> label + body. Labels are short and have no verb.
_LABEL = re.compile(r"^([^:.]{2,45}):\s+(.+)$", re.DOTALL)
_DATE_RANGE_IN_TEXT = re.compile(r"\b(19|20)\d{2}\b.{0,25}[-–].{0,25}(\b(19|20)\d{2}\b|present|presente|atual)", re.I)
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.\w+")
_PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")


class Issue(BaseModel):
    severity: Severity
    category: Category
    location: str = Field(description="Where in the resume, e.g. 'work[0].highlights[2]' or 'basics.email'")
    message: str
    text: str = Field("", description="The offending text, if any")
    hint: str = Field("", description="How to fix it")


class ScoreReport(BaseModel):
    score: int = Field(description="0-100")
    category_scores: dict[str, int]
    issues: list[Issue]
    stats: dict[str, int | float]

    def summary(self) -> str:
        counts = {s: sum(i.severity == s for i in self.issues) for s in ("high", "medium", "low")}
        return f"Score {self.score}/100 - {counts['high']} high, {counts['medium']} medium, {counts['low']} low issues"


def specificity(text: str) -> int:
    """Count concrete, named details: proper nouns and tool names mid-sentence (Drupal, Stripe),
    technical tokens (Gutenberg/ACF, Node.js, C#) and acronyms (AEM, SEO). The first word is skipped."""
    tokens = re.findall(r"[\wÀ-ÿ][\wÀ-ÿ+#./-]*", text)[1:]
    named = {t.lower() for t in tokens if t[0].isupper() or re.search(r"[A-Z]{2,}|[/#+]|\w\.\w", t)}
    return len(named)


def check_bullet(location: str, text: str) -> list[Issue]:
    issues: list[Issue] = []
    label, body = "", text.strip()
    if m := _LABEL.match(body):
        label, body = m.group(1).strip(), m.group(2).strip()
    lower = body.lower()
    words = re.findall(r"[\wÀ-ÿ'-]+", lower)

    if label.lower() in SKILL_LIST_LABELS:
        return [Issue(severity="medium", category="bullets", location=location, text=text,
                      message=f"'{label}:' is a list of technologies, not an achievement.",
                      hint="Move these to the Skills section, or weave the key tools into achievement bullets.")]
    if _DATE_RANGE_IN_TEXT.search(text):
        issues.append(Issue(severity="medium", category="experience", location=location, text=text,
                            message="Contains a date range: looks like a separate role hidden inside a bullet.",
                            hint="List it as its own work entry (title, dates) so ATS systems count the experience."))

    opener = next((w for w in WEAK_OPENERS if lower.startswith(w)), None)
    if opener:
        issues.append(Issue(severity="medium", category="bullets", location=location, text=text,
                            message=f"Starts with a weak phrase ('{opener}'): describes a duty, not an achievement.",
                            hint=f"Start with a strong verb such as {', '.join(STRONG_VERBS[:6])}."))
    elif words and words[0] in NOUN_OPENERS:
        issues.append(Issue(severity="medium", category="bullets", location=location, text=text,
                            message=f"Starts with a noun ('{words[0]}'): reads as a job duty, not something you did.",
                            hint="Start with a past-tense verb: 'Desenvolvi', 'Implementei', 'Reduzi', 'Migrei', 'Liderei'."))
    if not _METRIC.search(text):
        if specificity(body) >= 3:
            # Concrete, named details carry depth on their own: a forced number would only pad it.
            issues.append(Issue(severity="low", category="bullets", location=location, text=text,
                                message="No number, but concrete details: fine if no real metric exists.",
                                hint="Add a number only if there is a real one (scale, time, users). Don't pad."))
        else:
            issues.append(Issue(severity="medium", category="bullets", location=location, text=text,
                                message="No measurable result and few concrete details (numbers, names, tools).",
                                hint="Add the impact ('by 30%', 'for 2M users') or name exactly what was built and with what. Never invent: ask the user."))
    if words and words[0] in FIRST_PERSON:
        issues.append(Issue(severity="low", category="bullets", location=location, text=text,
                            message="Uses first person.", hint="Drop 'I'/'my' and start with the verb."))
    if len(text) > 220:
        issues.append(Issue(severity="low", category="bullets", location=location, text=text,
                            message=f"Bullet is long ({len(text)} chars).", hint="Keep bullets to 1-2 lines (~200 chars)."))
    elif len(words) < 4:
        issues.append(Issue(severity="low", category="bullets", location=location, text=text,
                            message="Bullet is very short.", hint="Say what you did, how, and the result."))
    found = [b for b in BUZZWORDS if b in lower]
    if found:
        issues.append(Issue(severity="low", category="bullets", location=location, text=text,
                            message=f"Buzzwords: {', '.join(found)}.", hint="Replace with evidence."))
    return issues


def _opener(text: str) -> str:
    m = _LABEL.match(text.strip())
    body = m.group(2) if m else text
    words = re.findall(r"[\wÀ-ÿ]+", body.lower())
    # compare stems so "Desenvolvi" / "Desenvolvo" / "Desenvolvendo" count as the same opener
    return words[0][:6] if words else ""


def check_style(resume: Resume) -> list[Issue]:
    """Writing-quality checks: generic filler and monotonous structure, the marks of AI-written resumes.
    These don't prove a bullet is bad; they point to where a concrete detail should replace a phrase."""
    issues: list[Issue] = []
    texts = [("basics.summary", resume.basics.summary), *resume.all_bullets()]
    for loc, text in texts:
        found = [p for p in GENERIC_PHRASES if p in text.lower()]
        if found:
            issues.append(Issue(severity="medium" if len(found) > 1 else "low", category="style", location=loc,
                                text=text, message=f"Generic filler: {', '.join(repr(f) for f in found)}.",
                                hint="Replace with the concrete fact behind it: what exactly, how, for whom, what changed."))

    # Same opening verb again and again reads as template/AI writing
    for i, w in enumerate(resume.work):
        openers = [_opener(h) for h in w.highlights]
        for verb in {o for o in openers if o}:
            if openers.count(verb) >= 3:
                issues.append(Issue(severity="medium", category="style", location=f"work[{i}].highlights",
                                    message=f"{openers.count(verb)} bullets start with '{verb}...'.",
                                    hint="Vary the verbs and the sentence shapes; lead some bullets with the problem or the result."))
    all_openers = [_opener(t) for _, t in resume.all_bullets()]
    if len(all_openers) >= 6:
        top, count = max(((v, all_openers.count(v)) for v in set(all_openers)), key=lambda x: x[1])
        if count / len(all_openers) > 0.4:
            issues.append(Issue(severity="low", category="style", location="work",
                                message=f"'{top}...' opens {count} of {len(all_openers)} bullets.",
                                hint="Monotone openings make the resume read as generated."))
    return issues


def score_resume(resume: Resume) -> ScoreReport:
    """Score a structured resume (after parsing + agent structuring)."""
    issues: list[Issue] = []
    b = resume.basics

    # contact
    if not b.name:
        issues.append(Issue(severity="high", category="contact", location="basics.name", message="Missing name."))
    if not b.email:
        issues.append(Issue(severity="high", category="contact", location="basics.email", message="Missing email."))
    if not b.phone:
        issues.append(Issue(severity="low", category="contact", location="basics.phone", message="Missing phone number."))
    if not any("linkedin" in (p.network + p.url).lower() for p in b.profiles) and "linkedin" not in b.url.lower():
        issues.append(Issue(severity="low", category="contact", location="basics.profiles",
                            message="No LinkedIn profile link."))

    # headline + summary
    if not b.label:
        issues.append(Issue(severity="medium", category="summary", location="basics.label",
                            message="Missing headline/title.", hint="E.g. 'Backend Engineer - Python, AWS, Payments'."))
    summary_words = len(b.summary.split())
    if not b.summary:
        issues.append(Issue(severity="medium", category="summary", location="basics.summary",
                            message="Missing summary.", hint="2-4 lines: who you are, your strengths, what you're looking for."))
    elif summary_words > 120:
        issues.append(Issue(severity="low", category="summary", location="basics.summary",
                            message=f"Summary is long ({summary_words} words).", hint="Aim for 40-80 words."))
    found = [w for w in BUZZWORDS if w in b.summary.lower()]
    if found:
        issues.append(Issue(severity="low", category="summary", location="basics.summary", text=b.summary,
                            message=f"Summary uses buzzwords: {', '.join(found)}.", hint="Replace with concrete facts."))

    # experience
    if not resume.work:
        issues.append(Issue(severity="high", category="experience", location="work", message="No work experience."))
    for i, w in enumerate(resume.work):
        where = f"work[{i}]"
        if not w.startDate:
            issues.append(Issue(severity="medium", category="experience", location=f"{where}.startDate",
                                message=f"Missing start date for '{w.position or w.name}'."))
        if not w.highlights:
            issues.append(Issue(severity="medium" if i < 3 else "low", category="experience",
                                location=f"{where}.highlights",
                                message=f"No achievement bullets for '{w.position or w.name}'.",
                                hint="Add 3-5 bullets for recent roles, 1-2 for older ones."))
        elif i < 2 and len(w.highlights) > 7:
            issues.append(Issue(severity="low", category="experience", location=f"{where}.highlights",
                                message=f"{len(w.highlights)} bullets: too many.", hint="Keep the 4-6 strongest."))

    # bullets
    bullets = resume.all_bullets()
    for loc, text in bullets:
        issues.extend(check_bullet(loc, text))
    issues.extend(check_style(resume))
    if len(bullets) >= 3:
        pct = 100 * sum(bool(_METRIC.search(t)) for _, t in bullets) / len(bullets)
        if pct < 40:
            issues.append(Issue(severity="high" if pct < 15 else "medium", category="bullets", location="work",
                                message=f"Only {pct:.0f}% of bullets show a measurable result.",
                                hint="Aim for at least half: users, traffic, %, time saved, pages, releases, incidents, team size."))

    # skills
    skill_count = sum(1 + len(s.keywords) for s in resume.skills)
    if skill_count == 0:
        issues.append(Issue(severity="medium", category="skills", location="skills", message="No skills listed."))
    elif skill_count > 40:
        issues.append(Issue(severity="low", category="skills", location="skills",
                            message=f"{skill_count} skills listed: looks like keyword stuffing.",
                            hint="Keep the ones relevant to the target role."))

    # length
    word_count = len(resume.plain_text().split())
    if word_count > 1000:
        issues.append(Issue(severity="medium", category="length", location="resume",
                            message=f"Resume is long ({word_count} words, likely 3+ pages).", hint="Aim for 1-2 pages."))
    elif word_count < 150:
        issues.append(Issue(severity="medium", category="length", location="resume",
                            message=f"Resume is very short ({word_count} words)."))

    # ATS-alignment checks (scoring/ats.py): standard experience form, skills evidence, length
    from resume_kit.scoring.ats import check_ats

    ats_issues, ats_stats = check_ats(resume, _METRIC)
    issues.extend(ats_issues)

    with_metric = sum(bool(_METRIC.search(t)) for _, t in bullets)
    stats = {
        "word_count": word_count,
        "bullet_count": len(bullets),
        "bullets_with_metrics_pct": round(100 * with_metric / len(bullets), 1) if bullets else 0.0,
        "skill_count": skill_count,
        "roles": len(resume.work),
        **ats_stats,
    }
    return _report(issues, stats)


def score_text(text: str) -> ScoreReport:
    """Quick checks on raw text, before the resume is structured (ATS readability, basics)."""
    issues: list[Issue] = []
    sections = split_sections(text)
    if not _EMAIL.search(text):
        issues.append(Issue(severity="high", category="contact", location="text", message="No email found."))
    if not _PHONE.search(text):
        issues.append(Issue(severity="low", category="contact", location="text", message="No phone number found."))
    for key, label in (("experience", "Experience"), ("education", "Education"), ("skills", "Skills")):
        if key not in sections:
            issues.append(Issue(severity="medium", category="ats", location="text",
                                message=f"No standard '{label}' heading found.",
                                hint="ATS systems look for standard headings; avoid creative names."))
    words = len(text.split())
    if words < 150:
        issues.append(Issue(severity="high", category="ats", location="text",
                            message=f"Only {words} words of text extracted: may be image-based and unreadable by ATS."))
    elif words > 1000:
        issues.append(Issue(severity="medium", category="length", location="text",
                            message=f"Long resume ({words} words).", hint="Aim for 1-2 pages."))
    return _report(issues, {"word_count": words, "sections_found": len(sections)})


def _report(issues: list[Issue], stats: dict) -> ScoreReport:
    categories = ["contact", "summary", "experience", "bullets", "style", "skills", "length", "ats"]
    cat_scores = {}
    for cat in categories:
        cat_issues = [i for i in issues if i.category == cat]
        if cat == "bullets" and stats.get("bullet_count"):
            # normalise per bullet so long resumes aren't punished for having more bullets
            penalty = sum(_PENALTY[i.severity] for i in cat_issues) * 3 / stats["bullet_count"]
        else:
            penalty = sum(_PENALTY[i.severity] for i in cat_issues)
        cat_scores[cat] = max(0, round(100 - penalty * 2.5))
    weights = {"contact": 1, "summary": 1, "experience": 2, "bullets": 3, "style": 2, "skills": 1, "length": 1, "ats": 1}
    total = round(sum(cat_scores[c] * w for c, w in weights.items()) / sum(weights.values()))
    order = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda i: order[i.severity])
    return ScoreReport(score=total, category_scores=cat_scores, issues=issues, stats=stats)
