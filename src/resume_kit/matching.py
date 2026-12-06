"""Compare a resume with a job description: which keywords are covered and which are missing.

Deliberately simple (vocabulary + fuzzy matching). The agent decides which missing keywords
the candidate genuinely has and rewrites bullets to include them. Never add skills the
candidate doesn't have.
"""

from __future__ import annotations

import re
from collections import Counter

from pydantic import BaseModel
from rapidfuzz import fuzz

from resume_kit.schema import Resume

# A small built-in vocabulary of multi-word and special-character terms that a plain
# tokenizer would break. Extend it, or pass your own via `extra_terms`.
KNOWN_TERMS = [
    "machine learning", "deep learning", "data science", "data engineering", "computer vision",
    "natural language processing", "project management", "product management", "stakeholder management",
    "customer success", "business intelligence", "power bi", "google analytics", "a/b testing",
    "ci/cd", "c++", "c#", ".net", "node.js", "next.js", "react native", "vue.js", "spring boot",
    "rest api", "rest apis", "graphql", "microservices", "distributed systems", "system design",
    "unit testing", "test automation", "agile", "scrum", "kanban", "devops", "terraform", "kubernetes",
    "docker", "aws", "gcp", "azure", "sql", "postgresql", "mysql", "mongodb", "redis", "kafka",
    "spark", "airflow", "dbt", "snowflake", "python", "java", "javascript", "typescript", "go", "rust",
    "ruby", "php", "laravel", "eloquent", "blade", "artisan", "symfony", "wordpress", "drupal", "github", "gitlab", "json", "http", "oop", "kotlin", "swift", "react", "angular", "django", "flask", "fastapi", "pandas",
    "pytorch", "tensorflow", "llm", "llms", "rag", "figma", "excel", "salesforce", "sap", "jira",
    "seo", "sem", "crm", "erp", "saas", "b2b", "b2c", "linux", "git", "html", "css", "tableau",
]

_STOPWORDS = set("""
a an the and or of to in on for with at by from as is are be been being this that these those it its
we you our your they their will would can could should must may might have has had do does did not no
role team work working experience years year strong ability skills skill knowledge good great excellent
plus bonus required preferred requirements responsibilities about who what how why when where which
other new including include such etc using use used within across into over more than least job
company candidate looking join help build make well also all any each both very highly e.g i.e
nice senior junior mid lead staff principal intern engineer developer manager specialist analyst
remote hybrid onsite benefits salary we're you'll get post put delete patch head options
""".split())


class JobMatch(BaseModel):
    match_pct: float
    matched: list[str]
    missing: list[str]
    job_keywords: list[str]


def extract_keywords(text: str, extra_terms: list[str] | None = None, top_n: int = 40) -> list[str]:
    """Pull likely skill/keyword terms out of a job description."""
    lower = text.lower()
    terms = [*KNOWN_TERMS, *(t.lower() for t in extra_terms or [])]
    found = [t for t in terms if re.search(rf"(?<![\w]){re.escape(t)}(?![\w])", lower)]

    # Capitalised words / acronyms mid-sentence are often tools and technologies.
    # Words at the start of a line or sentence are just capitalised grammar: skip those.
    parts_of_found = {p for t in found for p in re.split(r"[\s/]", t)}
    def starts_sentence(pos: int) -> bool:
        before = text[:pos].rsplit("\n", 1)[-1].strip()
        return before in {"", "-", "*", "•"} or before[-1] in ".:;!?"

    def is_list_item(end: int) -> bool:
        # "Laravel;" / "Laravel," / "Laravel (rotas...)" is an item in a list, not a sentence-opening verb
        after = text[end:end + 2].lstrip(" ")
        return not after or after[0] in ";,()\n—-"

    candidates = [
        m.group(1) for m in re.finditer(r"\b([A-Z][a-zA-Z0-9+#.]{1,20})\b", text)
        if m.group(1).isupper() or not starts_sentence(m.start()) or is_list_item(m.end())
    ]
    counts = Counter(c.lower().rstrip(".") for c in candidates)
    for word, _ in counts.most_common():
        if word not in _STOPWORDS and len(word) > 1 and word not in found and word not in parts_of_found:
            found.append(word)
    return found[:top_n]


def _same_skill(kw: str, tok: str, threshold: int) -> bool:
    """'css' ~ 'css3' (version suffix), 'sql' ~ 'mysql'/'postgresql' (SQL dialects),
    'postgres' ~ 'postgresql' (fuzzy)."""
    if tok.startswith(kw) and tok[len(kw):].replace(".", "").isdigit():
        return True
    if kw == "sql" and tok.endswith("sql"):
        return True
    return abs(len(tok) - len(kw)) <= 3 and fuzz.ratio(kw, tok) >= threshold


def match_job(resume: Resume | str, job_description: str, extra_terms: list[str] | None = None,
              threshold: int = 88) -> JobMatch:
    resume_text = (resume.plain_text() if isinstance(resume, Resume) else resume).lower()
    resume_tokens = set(re.findall(r"[\w+#./-]+", resume_text))
    keywords = extract_keywords(job_description, extra_terms)

    matched, missing = [], []
    for kw in keywords:
        if (" " in kw and kw in resume_text) or kw in resume_tokens:
            matched.append(kw)
        elif any(_same_skill(kw, tok, threshold) for tok in resume_tokens):
            matched.append(kw)
        else:
            missing.append(kw)
    pct = round(100 * len(matched) / len(keywords), 1) if keywords else 0.0
    return JobMatch(match_pct=pct, matched=matched, missing=missing, job_keywords=keywords)
