from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from resume_kit.schema import Resume

Source = Literal["pdf", "docx", "text", "linkedin_pdf", "linkedin_zip"]


class ParseResult(BaseModel):
    """What a parser returns.

    `resume` is filled when the input has a predictable layout (LinkedIn exports).
    For free-form resumes it stays None: the agent reads `raw_text` + `sections`,
    fills the Resume schema itself, and calls `validate_resume`.
    """

    source: Source
    raw_text: str
    sections: dict[str, str] = Field(default_factory=dict)
    resume: Resume | None = None
    warnings: list[str] = Field(default_factory=list)


# Common section headings (English + Portuguese + Spanish). Lowercase, no punctuation.
SECTION_ALIASES: dict[str, list[str]] = {
    "summary": ["summary", "profile", "about", "about me", "professional summary", "objective",
                "resumo", "resumo profissional", "sobre", "sobre mim", "perfil", "perfil profissional",
                "objetivo", "resumen", "resumen profesional", "acerca de"],
    "experience": ["experience", "work experience", "professional experience", "employment",
                   "employment history", "work history", "experiência", "experiência profissional",
                   "experiencia", "experiencia profesional"],
    "education": ["education", "academic background", "formação", "formação acadêmica",
                  "educação", "educación", "formación"],
    "skills": ["skills", "technical skills", "core competencies", "top skills", "competências",
               "competências técnicas", "habilidades", "habilidades técnicas", "conhecimentos",
               "conhecimentos técnicos", "aptitudes", "aptitudes principales"],
    "projects": ["projects", "personal projects", "projetos", "proyectos"],
    "certifications": ["certifications", "certificates", "licenses & certifications",
                       "certificações", "certificados", "certificaciones"],
    "languages": ["languages", "idiomas", "línguas"],
    "contact": ["contact", "contato", "contacto"],
}

_HEADING_TO_KEY = {alias: key for key, aliases in SECTION_ALIASES.items() for alias in aliases}


def normalize_heading(line: str) -> str | None:
    clean = re.sub(r"[^\w\s&]", "", line, flags=re.UNICODE).strip().lower()
    clean = re.sub(r"\s+", " ", clean)
    return _HEADING_TO_KEY.get(clean)


def split_sections(text: str) -> dict[str, str]:
    """Split resume text into sections by recognising common heading lines.

    Text before the first heading goes into 'header' (usually name + contact info).
    """
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for line in text.splitlines():
        stripped = line.strip()
        key = normalize_heading(stripped) if 0 < len(stripped) <= 40 else None
        if key:
            current = key
            sections.setdefault(current, [])
            continue
        sections[current].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items() if "\n".join(v).strip()}
