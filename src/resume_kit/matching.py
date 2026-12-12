"""Compare a resume with a job description: which keywords are covered and which are missing.

Deliberately simple (vocabulary + fuzzy matching). The agent decides which missing keywords
the candidate genuinely has and rewrites bullets to include them. Never add skills the
candidate doesn't have.

Long ads are mostly boilerplate (about us, benefits, equal-opportunity text), so the ad is split
into sections by its headings and each keyword is weighted by where it appears: requirements 3,
the rest of the ad 2, nice-to-have 1; boilerplate keywords are dropped. `match_pct` is weighted.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from typing import Literal

from pydantic import BaseModel, Field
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
    "github actions",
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

# Capitalised words that are never skills: ad structure, HR words, dates (en + pt, accent-free).
_GENERIC = set("""
us join team teams company people world office offices hub hubs perks mission vision values culture
employee employees employer applicant applicants candidates qualifications stack position jobs
equal opportunity accommodation diversity inclusion health insurance pension budget equity wellness
monday tuesday wednesday thursday friday saturday sunday january february march april june july
august september october november december
nossa nosso nossos nossas nos voce voces empresa time equipe vaga vagas area atuacao conhecimento
conhecimentos experiencia requisitos diferenciais beneficios pessoa pessoas desenvolvedora
desenvolvedor pleno junior estagio estagiario missao valores cultura sobre somos trabalho
here there local law city pre potential poster act english german portuguese spanish french hands
""".split())

# Places are where the job is, not what it needs.
_PLACES = set("""
europe emea latam apac americas africa asia worldwide anywhere global usa america canada mexico
brazil brasil portugal spain espana france germany deutschland ireland italy netherlands poland
uk england london dublin lisbon lisboa porto berlin munich hamburg amsterdam paris madrid barcelona
toronto vancouver york francisco austin seattle boston chicago sao paulo rio janeiro curitiba
belo horizonte recife florianopolis campinas united states kingdom san diego los angeles
""".split())

# All-caps words that are HR/legal/place shorthand, not skills.
_ACRONYM_STOP = {"eeo", "pto", "usa", "us", "uk", "eu", "emea", "latam", "apac", "nyc", "ceo", "cto",
                 "hr", "gptw", "pcd", "clt", "pj", "vr", "va", "ok", "faq", "ii", "iii", "li",
                 "aedt", "ada", "dei", "ote", "usd", "eur", "brl", "gbp"}

Kind = Literal["required", "nice", "other"]
_SECTION_WEIGHT = {"required": 3.0, "other": 2.0, "nice": 1.0}
_KIND_RANK = {"required": 3, "other": 2, "nice": 1}
KNOWN_BONUS = 1.5  # vocabulary terms are more likely real skills than a capitalised word

# Heading phrases (accent-free, lowercase) -> section kind. Longest match wins, so "about you"
# (requirements) beats "about" (company boilerplate).
_HEADINGS: dict[str, str] = {}
for _kind, _phrases in {
    "required": """requirements|required|required skills|must have|must-have|must haves|qualifications|
        minimum qualifications|basic qualifications|what you bring|what you'll bring|what you will bring|
        what we're looking for|what we are looking for|who you are|you have|you should have|about you|
        your profile|your skills|skills|tech stack|our stack|stack|requisitos|requisitos obrigatorios|
        requisitos tecnicos|requisitos e qualificacoes|qualificacoes|o que esperamos|o que buscamos|
        o que voce precisa ter|o que voce precisa|perfil|perfil desejado|competencias|conhecimentos|
        habilidades|sobre voce|requerimientos""",
    "nice": """nice to have|nice-to-have|nice to haves|bonus|bonus points|preferred|preferred qualifications|
        pluses|a plus|desirable|good to have|diferenciais|diferencial|desejavel|desejaveis|
        sera um diferencial|requisitos desejaveis|deseable""",
    "boilerplate": """benefits|perks|what we offer|we offer|about us|about|who we are|our mission|our values|
        our culture|why join us|why join|why work with us|equal opportunity|equal employment opportunity|
        eeo|diversity|diversity and inclusion|compensation|salary|how to apply|application process|
        privacy|beneficios|o que oferecemos|oferecemos|sobre nos|sobre a empresa|sobre|quem somos|
        nossa missao|nossos valores|nossa cultura|por que trabalhar conosco|diversidade|remuneracao|
        processo seletivo|etapas do processo""",
    "other": """responsibilities|key responsibilities|what you'll do|what you will do|your role|the role|
        about the role|about the job|about the position|role|tasks|day to day|your mission|
        responsabilidades|atribuicoes|atividades|o que voce vai fazer|o que voce fara|sobre a vaga|
        a vaga|descricao|descricao da vaga""",
}.items():
    for _p in _phrases.split("|"):
        _HEADINGS[" ".join(_p.split())] = _kind
_HEADING_PHRASES = sorted(_HEADINGS, key=len, reverse=True)

# A line with one of these is equal-opportunity / legal text wherever it appears.
_BOILERPLATE_CUES = ("equal opportunity", "regardless of", "gender identity", "sexual orientation",
                     "accommodation", "igualdade de oportunidades", "pessoas com deficiencia",
                     "independentemente de", "background check", "fair chance", "ordinance",
                     "pay transparency", "e-verify", "affirmative action", "veteran status",
                     "protected veteran", "know your rights", "privacy notice", "privacy policy",
                     "automated employment decision", "applicants with", "#li-", "base salary",
                     "salary range", "visa sponsorship", "find jobs in")


def _fold(text: str) -> str:
    """Lowercase, accent-free, straight apostrophes: 'Benefícios' -> 'beneficios'."""
    text = unicodedata.normalize("NFKD", text.replace("’", "'")).encode("ascii", "ignore").decode()
    return text.lower()


def _heading_kind(phrase: str) -> str | None:
    p = " ".join(re.sub(r"[^a-z0-9' -]", " ", _fold(phrase)).split())
    for h in _HEADING_PHRASES:
        if p == h or p.startswith(h + " "):
            return _HEADINGS[h]
    return None


class Keyword(BaseModel):
    term: str
    weight: float = Field(description="Section weight (required 3, other 2, nice 1) x 1.5 for known terms")
    kind: Kind = Field(description="Best section it appears in: required, nice (to have) or other")
    known: bool = Field(description="From KNOWN_TERMS / extra_terms, not just a capitalised word")


class JobMatch(BaseModel):
    match_pct: float = Field(description="Weighted % of the job's keywords the resume covers")
    matched: list[str]
    missing: list[str]
    job_keywords: list[str]
    plain_pct: float = Field(0.0, description="Unweighted %: matched / all keywords")
    required: list[str] = Field(default_factory=list, description="Keywords from requirement sections")
    nice_to_have: list[str] = Field(default_factory=list)
    missing_required: list[str] = Field(default_factory=list)
    required_pct: float | None = Field(None, description="% of required keywords covered; None if the ad marks none")
    weights: dict[str, float] = Field(default_factory=dict)


def _line_kinds(text: str) -> tuple[list[int], list[str], list[bool]]:
    """Each line's start offset, section kind ('required'/'nice'/'other'/'boilerplate') and whether
    it is a heading line. A heading sets the kind of the lines below it; 'Label: items' sets only
    its own line ('Nice to have: Kafka' inside a requirements list)."""
    starts, kinds, heads = [], [], []
    current, pos = "other", 0
    for n, line in enumerate(text.split("\n")):
        starts.append(pos)
        pos += len(line) + 1
        stripped = line.strip().strip("#*-•>_ ").strip()
        kind, head = current, False
        label, colon, rest = stripped.partition(":")
        if colon and rest.strip() and len(label.split()) <= 5:
            kind = _heading_kind(label) or current
        elif stripped and len(stripped) <= 60 and not stripped.endswith((".", ";", ",")) \
                and (colon or len(stripped.split()) <= 6):
            found = _heading_kind(stripped)
            if found and n > 0:
                current = kind = found
                head = True
        if any(c in _fold(line) for c in _BOILERPLATE_CUES):
            kind = "boilerplate"
        kinds.append(kind)
        heads.append(head)
    return starts, kinds, heads


def analyze_job(text: str, extra_terms: list[str] | None = None, top_n: int = 25,
                company: str = "") -> list[Keyword]:
    """Weighted keywords of a job ad, most important first.

    Known terms (KNOWN_TERMS + extra_terms) count anywhere except boilerplate, where they keep only a
    token weight. A capitalised word or acronym counts when it is in a requirements/nice-to-have
    section or repeats in the ad, and never when it is a heading, a place, an HR word, the company
    (`company`) or a word from the about-us/benefits text (company and product names live there).
    """
    starts, kinds, heads = _line_kinds(text)

    def where(pos: int) -> tuple[str, bool]:
        i = bisect_right(starts, pos) - 1
        return kinds[i], heads[i]

    has_sections = any(k in ("required", "nice") for k in kinds)
    lower = text.lower()
    terms = [*KNOWN_TERMS, *(t.lower() for t in extra_terms or [])]
    company_words = set(re.findall(r"[a-z0-9]+", _fold(company)))

    seen: dict[str, set[str]] = defaultdict(set)  # term -> section kinds it appears in
    counts: Counter[str] = Counter()
    first: dict[str, int] = {}
    known: set[str] = set()
    for t in terms:
        for m in re.finditer(rf"(?<![\w]){re.escape(t)}(?![\w])", lower):
            seen[t].add(where(m.start())[0])
            counts[t] += 1
            first.setdefault(t, m.start())
            known.add(t)
    # "github" only ever inside "github actions": keep the longer term only.
    for t in list(known):
        inside = sum(counts[o] for o in known
                     if t != o and re.search(rf"(?<![\w]){re.escape(t)}(?![\w])", o))
        if inside and counts[t] <= inside:
            known.discard(t)
            seen.pop(t)

    # Capitalised words / acronyms mid-sentence are often tools and technologies.
    # Words at the start of a line or sentence are just capitalised grammar: skip those.
    parts_of_found = {p for t in known for p in re.split(r"[\s/]", t)}

    def starts_sentence(pos: int) -> bool:
        before = text[:pos].rsplit("\n", 1)[-1].strip()
        return before in {"", "-", "*", "•"} or before[-1] in ".:;!?"

    def is_list_item(end: int) -> bool:
        # "Laravel;" / "Laravel," / "Laravel (rotas...)" is an item in a list, not a sentence-opening verb
        after = text[end:end + 2].lstrip(" ")
        return not after or after[0] in ";,()\n—-"

    cap_seen: dict[str, list[str]] = defaultdict(list)
    for m in re.finditer(r"\b([A-Z][a-zA-Z0-9+#.]{1,20})\b", text):
        word = m.group(1)
        kind, head = where(m.start())
        if head:
            continue
        if word.isupper() or not starts_sentence(m.start()) or is_list_item(m.end()):
            w = word.lower().rstrip(".")
            cap_seen[w].append(kind)
            first.setdefault(w, m.start())
            counts[w] += 0 if w in known else 1

    for w, ks in cap_seen.items():
        folded = _fold(w)
        if (w in known or w in parts_of_found or w in _STOPWORDS or len(w) < 2 or folded in _GENERIC
                or folded in _PLACES or folded in _ACRONYM_STOP or folded in company_words
                or "boilerplate" in ks):
            continue
        listed = any(k in ("required", "nice") for k in ks)
        if listed or len(ks) >= 2 or not has_sections:
            seen[w].update(ks)

    out = []
    for t, ks in seen.items():
        ks = ks - {"boilerplate"}
        is_known = t in known
        if not ks:
            if not is_known:
                continue
            out.append(Keyword(term=t, weight=0.5, kind="other", known=True))
            continue
        kind: Kind = max(ks, key=_KIND_RANK.__getitem__)  # type: ignore[assignment]
        weight = _SECTION_WEIGHT[kind] * (KNOWN_BONUS if is_known else 1.0)
        out.append(Keyword(term=t, weight=weight, kind=kind, known=is_known))
    out.sort(key=lambda k: (-k.weight, -counts[k.term], first.get(k.term, 0)))
    return out[:top_n]


def extract_keywords(text: str, extra_terms: list[str] | None = None, top_n: int = 25,
                     company: str = "") -> list[str]:
    """Pull likely skill/keyword terms out of a job description, most important first."""
    return [k.term for k in analyze_job(text, extra_terms, top_n, company)]


def _same_skill(kw: str, tok: str, threshold: int) -> bool:
    """'css' ~ 'css3' (version suffix), 'sql' ~ 'mysql'/'postgresql' (SQL dialects),
    'postgres' ~ 'postgresql' (fuzzy)."""
    if tok.startswith(kw) and tok[len(kw):].replace(".", "").isdigit():
        return True
    if kw == "sql" and tok.endswith("sql"):
        return True
    return abs(len(tok) - len(kw)) <= 3 and fuzz.ratio(kw, tok) >= threshold


def match_job(resume: Resume | str, job_description: str, extra_terms: list[str] | None = None,
              threshold: int = 88, company: str = "") -> JobMatch:
    resume_text = (resume.plain_text() if isinstance(resume, Resume) else resume).lower()
    resume_tokens = set(re.findall(r"[\w+#./-]+", resume_text))
    keywords = analyze_job(job_description, extra_terms, company=company)

    def covered(kw: str) -> bool:
        if (" " in kw and kw in resume_text) or kw in resume_tokens:
            return True
        return any(_same_skill(kw, tok, threshold) for tok in resume_tokens)

    hit = {k.term: covered(k.term) for k in keywords}
    matched = [k.term for k in keywords if hit[k.term]]
    missing = [k.term for k in keywords if not hit[k.term]]
    total = sum(k.weight for k in keywords)
    got = sum(k.weight for k in keywords if hit[k.term])
    required = [k.term for k in keywords if k.kind == "required"]

    def pct(part: float, whole: float) -> float:
        return round(100 * part / whole, 1) if whole else 0.0

    return JobMatch(
        match_pct=pct(got, total), matched=matched, missing=missing,
        job_keywords=[k.term for k in keywords], plain_pct=pct(len(matched), len(keywords)),
        required=required, nice_to_have=[k.term for k in keywords if k.kind == "nice"],
        missing_required=[t for t in required if not hit[t]],
        required_pct=pct(sum(hit[t] for t in required), len(required)) if required else None,
        weights={k.term: k.weight for k in keywords},
    )
