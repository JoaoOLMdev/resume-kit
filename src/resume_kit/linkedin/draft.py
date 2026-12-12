"""Deterministic first drafts of LinkedIn sections from a Resume. No LLM.

The output is raw material for the agent: headline candidates built from real resume fields, an
About skeleton with the resume's own facts and bracketed slots for what only the user knows, and a
skill list. The agent rewrites it with the user. Nothing here invents a fact.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from resume_kit.linkedin.model import Experience, profile_from_resume, work_description
from resume_kit.linkedin.scoring import LIMITS
from resume_kit.matching import KNOWN_TERMS
from resume_kit.render import detect_language
from resume_kit.schema import Resume
from resume_kit.scoring.rules import _METRIC, specificity

_ABOUT = {
    "en": {
        "hook": "[Hook, 1-2 lines: the problem you solve or your strongest result. Candidates below.]",
        "intro": "I'm a {role}{where}.",
        "results": "Some results:",
        "stack": "I work with {skills}.",
        "cta": "[Call to action: what you're open to and how to reach you.]",
    },
    "pt": {
        "hook": "[Gancho, 1-2 linhas: o problema que você resolve ou seu melhor resultado. Candidatos abaixo.]",
        "intro": "Sou {role}{where}.",
        "results": "Alguns resultados:",
        "stack": "Trabalho com {skills}.",
        "cta": "[Chamada para ação: o que você busca e como falar com você.]",
    },
    "es": {
        "hook": "[Gancho, 1-2 líneas: el problema que resuelves o tu mejor resultado. Candidatos abajo.]",
        "intro": "Soy {role}{where}.",
        "results": "Algunos resultados:",
        "stack": "Trabajo con {skills}.",
        "cta": "[Llamada a la acción: qué buscas y cómo contactarte.]",
    },
}
_AT = {"en": " with experience at {companies}", "pt": ", com passagem por {companies}",
       "es": ", con experiencia en {companies}"}


class LinkedInDraft(BaseModel):
    lang: str
    headline_candidates: list[str]
    about_skeleton: str
    hook_candidates: list[str] = Field(description="Resume bullets with a number or named details, best first")
    skills: list[str] = Field(description=f"Up to {LIMITS['skills']}, most used in experience first")
    top_skills: list[str]
    experience: list[Experience]
    questions: list[str] = Field(description="Facts the draft couldn't fill: ask the user")
    notes: list[str]
    # filled only when drafting from the career vault
    stories: dict[str, str] = Field(default_factory=dict, description="Entry id -> story body (raw material)")
    verified_metrics: list[dict] = Field(default_factory=list)
    unverified_metrics: list[dict] = Field(default_factory=list, description="Confirm with the user before use")


def _skill_list(resume: Resume) -> list[str]:
    """Resume skills plus known tools mentioned in the experience, ordered by how often the
    experience mentions them (then resume order)."""
    names = profile_from_resume(resume).skills
    exp = " ".join(" ".join([w.position, w.summary, *w.highlights]) for w in resume.work).lower()
    for t in KNOWN_TERMS:
        if re.search(rf"(?<![\w]){re.escape(t)}(?![\w])", exp) and t not in {n.lower() for n in names}:
            names.append(t)

    def uses(name: str) -> int:
        return len(re.findall(rf"(?<![\w]){re.escape(name.lower())}(?![\w])", exp))

    order = {n: i for i, n in enumerate(names)}
    return sorted(names, key=lambda n: (-uses(n), order[n]))[: LIMITS["skills"]]


def _fit(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    parts = text.split(" | ")
    while len(parts) > 1 and len(" | ".join(parts)) > limit:
        parts.pop()
    return " | ".join(parts)[:limit]


def linkedin_from_resume(resume: Resume, target_role: str | None = None, lang: str = "auto") -> LinkedInDraft:
    """Draft LinkedIn section texts from a Resume, deterministically, for the agent to rewrite."""
    lang = detect_language(resume) if lang == "auto" else lang
    t = _ABOUT.get(lang, _ABOUT["en"])
    current = resume.work[0] if resume.work else None
    role = target_role or resume.basics.label or (current.position if current else "")
    skills = _skill_list(resume)
    top = skills[: LIMITS["top_skills"]]
    questions: list[str] = []

    headlines: list[str] = []
    if role:
        core = ", ".join(skills[:3])
        if core:
            headlines.append(f"{role} | {core}")
        if current and current.name:
            headlines.append(f"{role} at {current.name}" + (f" | {core}" if core else ""))
        headlines.append(f"{role} | {', '.join(skills[:4]) or '[core skills]'} | [what you deliver, for whom]")
    else:
        questions.append("Which role should the headline target?")
    if "|" in resume.basics.label:
        headlines.insert(0, resume.basics.label)
    headlines = list(dict.fromkeys(_fit(h, LIMITS["headline"]) for h in headlines))

    bullets = [h for w in resume.work for h in w.highlights]
    ranked = sorted(bullets, key=lambda b: (not _METRIC.search(b), -specificity(b)))
    hooks = [b for b in ranked if _METRIC.search(b) or specificity(b) >= 3][:5]
    if not hooks:
        questions.append("What is your strongest concrete result (a number, a product, a client type)?")

    companies = list(dict.fromkeys(w.name for w in resume.work if w.name))[:3]
    where = _AT.get(lang, _AT["en"]).format(companies=", ".join(companies)) if companies else ""
    about = [t["hook"]]
    if role:
        about.append(t["intro"].format(role=role, where=where))
    if hooks:
        about.append(t["results"] + "\n" + "\n".join(f"• {h}" for h in hooks[:3]))
    if skills:
        about.append(t["stack"].format(skills=", ".join(skills[:8])))
    about.append(t["cta"])
    about_text = "\n\n".join(about)[: LIMITS["about"]]

    experience = []
    for w in resume.work:
        desc = work_description(w.summary, w.highlights)
        if not desc:
            questions.append(f"What was your biggest deliverable as {w.position or 'your role'} at {w.name or 'this company'}?")
        experience.append(Experience(title=w.position, company=w.name, location=w.location,
                                     startDate=w.startDate, endDate=w.endDate,
                                     description=desc[: LIMITS["experience_description"]]))
    questions += [
        "Have you set a custom profile URL (linkedin.com/in/your-name)?",
        "Anything to pin in Featured (portfolio, repo, article, talk)?",
        "Are you job hunting? Open to Work visible to all, recruiters only, or off?",
    ]
    notes = [
        "Draft only: rewrite in the user's voice (first person) and confirm every fact.",
        "Bracketed slots need the user's answers; never fill them with guesses.",
        f"Limits: headline {LIMITS['headline']}, About {LIMITS['about']}, description {LIMITS['experience_description']} chars.",
    ]
    return LinkedInDraft(lang=lang, headline_candidates=headlines, about_skeleton=about_text, hook_candidates=hooks,
                         skills=skills, top_skills=top, experience=experience, questions=questions, notes=notes)
