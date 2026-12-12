"""Section-by-section LinkedIn profile scorer. Deterministic: no LLM.

Every issue carries a `hint` (a template or rule) and, where a fact is missing, a `question` for the
agent to ask the user. Nothing here writes profile text: the agent rewrites with the user's answers.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from resume_kit.linkedin.model import LinkedInProfile, coerce_profile, is_default_url
from resume_kit.matching import KNOWN_TERMS, extract_keywords, match_job
from resume_kit.scoring.rules import _METRIC, _opener, check_bullet, specificity
from resume_kit.scoring.wordlists import BUZZWORDS, FIRST_PERSON, GENERIC_PHRASES

# LinkedIn field limits. LinkedIn's Help Center doesn't publish one table; these are the limits the
# profile editor enforces as reported consistently by third-party guides (e.g. authoredup.com
# "LinkedIn character limit", unil.ink "LinkedIn Character Limits in 2026"), checked 2026-12-12.
# Re-check against the live editor's counters if LinkedIn changes them.
LIMITS = {
    "headline": 220,
    "about": 2600,
    "experience_title": 100,
    "experience_description": 2000,
    "skills": 100,          # skills per profile
    "top_skills": 5,        # skills you can pin as "Top skills" in About
    "skill_name": 80,
    "custom_url": 100,      # 3-100 letters/numbers
}
# Characters of About shown before "...see more" (about 3 lines on desktop, fewer on mobile).
ABOUT_VISIBLE = 300

Severity = Literal["high", "medium", "low", "info"]
SECTIONS = ["headline", "about", "experience", "skills", "keywords", "education", "certifications",
            "languages", "custom_url", "location", "featured", "open_to_work", "style", "consistency"]
_WEIGHTS = {"headline": 4, "about": 4, "experience": 4, "skills": 2, "keywords": 2, "style": 2,
            "education": 1, "certifications": 1, "languages": 1, "custom_url": 1, "location": 1,
            "featured": 1, "open_to_work": 1, "consistency": 2}
_PENALTY = {"high": 10, "medium": 4, "low": 1, "info": 0}

_TITLE_AT_COMPANY = re.compile(r"^[^|,·•/\-–—]+?\s(?:at|@|na|no|em|en|chez|bei)\s[^|,·•/\-–—]+$", re.IGNORECASE)
_SEPARATORS = re.compile(r"[|,·•/]|\s[-–—]\s")
_GENERIC_HOOK = re.compile(
    r"^(hi\b|hello\b|hey\b|welcome\b|olá|oi\b|hola\b|bonjour|my name is|meu nome é|me llamo|"
    r"i am a\b|i'm a\b|sou (um|uma)\b|soy (un|una)\b|as a\b|como\b)", re.IGNORECASE)
_SEEKING = re.compile(r"\b(open to work|seeking|looking for (a )?(new )?(job|opportunit)|unemployed|"
                      r"em busca de|buscando|procurando (emprego|oportunidade)|disponível)\b", re.IGNORECASE)
_CTA = re.compile(r"(@|https?://|\b(reach out|contact me|message me|get in touch|let's talk|let's connect|"
                  r"connect with me|email me|dm me|fale comigo|entre em contato|me chame|vamos conversar|"
                  r"contáctame|escríbeme|hablemos)\b)", re.IGNORECASE)
_FIRST_PERSON_EXTRA = {"i'm", "i've", "i'd", "i'll", "myself", "sou", "trabalho", "atuo", "construo", "ajudo",
                       "yo", "mi", "soy", "trabajo"}
_THIRD_PERSON = {"he", "she", "his", "her", "ele", "ela", "dele", "dela", "él"}


class LinkedInIssue(BaseModel):
    severity: Severity
    section: str
    location: str = Field(description="e.g. 'headline', 'experience[0].description'")
    message: str
    text: str = ""
    hint: str = Field("", description="Rule or template for the rewrite")
    question: str = Field("", description="What to ask the user when a fact is missing")


class LinkedInReport(BaseModel):
    score: int
    section_scores: dict[str, int]
    issues: list[LinkedInIssue]
    stats: dict[str, int | float | str]
    keywords: dict[str, list[str] | float] = Field(default_factory=dict)
    limits: dict[str, int] = Field(default_factory=lambda: dict(LIMITS))

    def summary(self) -> str:
        counts = {s: sum(i.severity == s for i in self.issues) for s in ("high", "medium", "low", "info")}
        return (f"LinkedIn score {self.score}/100 - {counts['high']} high, {counts['medium']} medium, "
                f"{counts['low']} low, {counts['info']} to check")


def _words(text: str) -> list[str]:
    return re.findall(r"[\wÀ-ÿ']+", text.lower())


def _filler(text: str) -> list[str]:
    lower = text.lower()
    return [p for p in [*GENERIC_PHRASES, *BUZZWORDS] if re.search(rf"(?<!\w){re.escape(p)}(?!\w)", lower)]


_MARKS = "-•*–▪·"


def _desc_lines(description: str) -> list[str]:
    return [ln.strip().lstrip(_MARKS).strip() for ln in description.splitlines() if ln.strip()]


def _bullet_lines(description: str) -> list[tuple[int, str]]:
    """The achievement lines of a description: the marked ones, or every line if none is marked
    (then unmarked lines are context, e.g. 'Payments team, 6 engineers.')."""
    lines = [ln.strip() for ln in description.splitlines() if ln.strip()]
    marked = [ln.startswith(tuple(_MARKS)) for ln in lines]
    return [(j, ln.lstrip(_MARKS).strip()) for j, ln in enumerate(lines) if marked[j] or not any(marked)]


def _named_details(text: str) -> int:
    """specificity() per sentence, so sentence-initial capitals ('She builds...') don't count."""
    return sum(specificity(x) for x in re.split(r"(?<=[.!?])\s+|\n", text) if x.strip())


def _role_terms(target_role: str) -> list[str]:
    return [w for w in _words(target_role) if len(w) > 2 and w not in {"and", "the", "for", "com", "para", "de"}]


def _check_headline(p: LinkedInProfile, target_role: str | None, add) -> None:
    h = p.headline.strip()
    if not h:
        add("high", "headline", "headline", "No headline.",
            hint="Role + specialty + keywords, e.g. 'Backend Engineer | Python, Go, Payments | Faster checkouts'.",
            question="Which role do you want recruiters to find you for?")
        return
    if len(h) > LIMITS["headline"]:
        add("high", "headline", "headline", f"Headline is {len(h)} chars; LinkedIn allows {LIMITS['headline']}.",
            text=h, hint="Cut to the role, 2-4 keywords and one value phrase.")
    if _TITLE_AT_COMPANY.match(h) or (not _SEPARATORS.search(h) and len(h) < 60):
        add("medium", "headline", "headline", "Headline is just a job title (or 'title at company').",
            text=h, hint="Template: '<Role> | <2-4 core skills> | <what you deliver or for whom>'.",
            question="What do you specialise in (domain, stack, type of product)?")
    elif len(h) < 40:
        add("low", "headline", "headline", f"Headline is short ({len(h)} chars): room for keywords.", text=h,
            hint=f"You can use up to {LIMITS['headline']} chars; the first ~70 show in search results.")
    if _SEEKING.search(h):
        add("low", "headline", "headline", "Headline spends space on 'looking for work'.", text=h,
            hint="Use LinkedIn's Open to Work setting (recruiters-only is possible) and keep the headline for keywords.")
    if target_role and not any(t in h.lower() for t in _role_terms(target_role)):
        add("medium", "headline", "headline", f"Headline doesn't mention the target role '{target_role}'.",
            text=h, hint="Recruiter search matches the headline heavily: put the target title first, if it's true.",
            question=f"Is '{target_role}' a title you can honestly claim today, or 'aspiring'/transitioning?")


def _check_about(p: LinkedInProfile, add) -> None:
    a = p.about.strip()
    if not a:
        add("high", "about", "about", "No About section.",
            hint="Hook (1-2 lines) -> what you do and for whom -> 3 concrete results -> stack/domains -> call to action.",
            question="What result are you proudest of in your last 2 roles?")
        return
    if len(a) > LIMITS["about"]:
        add("high", "about", "about", f"About is {len(a)} chars; LinkedIn allows {LIMITS['about']}.",
            hint="Cut repeated job details: they belong in Experience.")
    elif len(a) < 600:
        add("high" if len(a) < 300 else "medium", "about", "about", f"About is short ({len(a)} chars).",
            hint="Aim for ~1,000-2,000 chars: enough for 3 concrete results and your keywords.",
            question="Which 2-3 achievements should anyone reading your profile know about?")
    hook = a[:ABOUT_VISIBLE]
    first_line = hook.splitlines()[0] if hook.splitlines() else hook
    if _GENERIC_HOOK.match(first_line.strip()):
        add("medium", "about", "about[hook]", "About opens with a greeting or 'I am a...': the visible part is wasted.",
            text=first_line, hint=f"Only ~{ABOUT_VISIBLE} chars show before 'see more'. Open with the problem you solve or your strongest result.")
    elif not _METRIC.search(hook) and _named_details(hook) < 2:
        add("low", "about", "about[hook]", f"The first {ABOUT_VISIBLE} visible chars have no concrete detail.",
            text=hook, hint="Put a number, a named product/domain or a named tool in the first two lines.",
            question="What is one concrete result (number, product, client type) we can lead with?")
    words = set(_words(a))
    first = words & (FIRST_PERSON | _FIRST_PERSON_EXTRA)
    third = words & _THIRD_PERSON or ({p.name.split()[0].lower()} & words if p.name else set())
    if third and not first:
        add("low", "about", "about", "About is written in the third person.",
            hint="LinkedIn is personal: write in the first person ('I build...', 'Eu construo...').")
    if not _CTA.search(a):
        add("low", "about", "about", "About has no call to action.",
            hint="End with what you're open to and how to reach you (e.g. 'Message me about backend roles').",
            question="What should a reader do after reading: message you, see a project, hire you for what?")


def _check_experience(p: LinkedInProfile, add) -> int:
    """Check each role; returns the number of bullet-like lines checked."""
    if not p.experience:
        add("high", "experience", "experience", "No experience entries.",
            question="Which roles (including internships, freelance, volunteer) should be listed?")
        return 0
    bullets = 0
    for i, e in enumerate(p.experience):
        loc = f"experience[{i}]"
        who = e.title or e.company or loc
        if not e.title:
            add("medium", "experience", f"{loc}.title", "Role without a title.", question=f"What was your exact title at {e.company or 'this company'}?")
        elif len(e.title) > LIMITS["experience_title"]:
            add("medium", "experience", f"{loc}.title", f"Title is {len(e.title)} chars (max {LIMITS['experience_title']}).", text=e.title)
        d = e.description.strip()
        if not d:
            add("medium" if i < 3 else "low", "experience", f"{loc}.description", f"'{who}' has no description.",
                hint="1 line of context (team, product, scale) + 2-4 results. LinkedIn indexes this text for search.",
                question=f"What was your biggest deliverable as {who}?")
            continue
        if len(d) > LIMITS["experience_description"]:
            add("high", "experience", f"{loc}.description",
                f"Description is {len(d)} chars; LinkedIn allows {LIMITS['experience_description']}.")
        elif i < 3 and len(d) < 150:
            add("low", "experience", f"{loc}.description", f"'{who}' description is very short ({len(d)} chars).",
                text=d, question=f"What changed because of your work as {who} (users, time, revenue, quality)?")
        for j, line in _bullet_lines(d):
            bullets += 1
            for issue in check_bullet(f"{loc}.description[{j}]", line):
                if issue.message == "Uses first person.":
                    continue  # first person is normal on LinkedIn
                add(issue.severity, "experience", issue.location, issue.message, text=issue.text, hint=issue.hint,
                    bullet=True)
    return bullets


def _terms_in(text: str) -> set[str]:
    lower = text.lower()
    return {t for t in KNOWN_TERMS if re.search(rf"(?<![\w]){re.escape(t)}(?![\w])", lower)}


def _check_skills(p: LinkedInProfile, target_terms: list[str], add) -> None:
    skills_lower = {s.lower() for s in p.skills}
    if p.skills_complete:
        n = len(p.skills)
        if n == 0:
            add("high", "skills", "skills", "No skills listed.",
                hint="Add the tools and domains you use (LinkedIn allows up to 100); recruiters filter by them.")
        elif n < 5:
            add("medium", "skills", "skills", f"Only {n} skills.", hint="List at least 5-10 real skills, then the rest you can back up.")
        elif n > LIMITS["skills"]:
            add("high", "skills", "skills", f"{n} skills: LinkedIn allows {LIMITS['skills']}.")
    else:
        add("info", "skills", "skills", "The PDF export only shows your top skills: the full list wasn't checked.",
            hint="Pass the data-export ZIP for the full skills list.",
            question="Roughly how many skills are on your profile: under 5, 5-15, 16-50, 50+?")
    long = [s for s in p.skills if len(s) > LIMITS["skill_name"]]
    if long:
        add("low", "skills", "skills", f"Skill names over {LIMITS['skill_name']} chars: {', '.join(long)}.")

    exp_text = " ".join([p.about, *(e.title + " " + e.description for e in p.experience)])
    used = _terms_in(exp_text)
    missing = sorted(t for t in used if not any(t == s or t in s.split() for s in skills_lower))
    if missing and p.skills_complete:
        add("medium" if len(missing) > 2 else "low", "skills", "skills",
            f"Tools in your experience but not in Skills: {', '.join(missing[:10])}.",
            hint="Add the ones you'd want to be found for: recruiter search filters on the Skills list.")
    exp_lower = exp_text.lower()
    unbacked = [s for s in p.skills if s.lower() not in exp_lower]
    if p.skills and len(unbacked) > max(3, len(p.skills) // 2):
        add("low", "skills", "skills", f"{len(unbacked)} skills never appear in About or Experience "
            f"(e.g. {', '.join(unbacked[:5])}).",
            hint="Link skills to roles in LinkedIn's editor, and mention the main ones in a role description.")
    if not p.top_skills and p.skills:
        add("low", "skills", "top_skills", "No top skills pinned.",
            hint=f"Pin up to {LIMITS['top_skills']} skills that match the target role (they show in About and search).")
    elif target_terms and p.top_skills and not any(
            any(t in s.lower() or s.lower() in t for t in target_terms) for s in p.top_skills):
        add("medium", "skills", "top_skills", "None of your top skills match the target role's keywords.",
            text=", ".join(p.top_skills), hint="Pin the target role's core skills you really have.")


def _check_keywords(p: LinkedInProfile, target_role: str | None, job_texts: list[str] | None, add) -> dict:
    if not target_role and not job_texts:
        add("info", "keywords", "keywords", "No target role or job description: keyword checks skipped.",
            question="Which role are you aiming for? Paste 1-3 job ads if you have them.")
        return {}
    text = p.plain_text()
    job_kw: list[str] = []
    for jt in job_texts or []:
        job_kw += [k for k in extract_keywords(jt) if k not in job_kw]
    role_kw = _role_terms(target_role or "")
    result = match_job(text, " ".join(job_texts or []), extra_terms=None) if job_texts else None
    out: dict = {"target_terms": role_kw}
    if role_kw:
        lower = text.lower()
        absent = [t for t in role_kw if t not in lower]
        if len(absent) == len(role_kw):
            add("medium", "keywords", "keywords", f"The target role '{target_role}' appears nowhere in the profile.",
                hint="Recruiters search by title: use the role's words in the headline, About and matching role titles.",
                question=f"Which of your roles was closest to '{target_role}', and what did you do there that fits it?")
        elif absent:
            add("low", "keywords", "keywords", f"Target role words missing from the profile: {', '.join(absent)}.")
    if result:
        out |= {"match_pct": result.match_pct, "matched": result.matched, "missing": result.missing}
        if result.match_pct < 50:
            sev = "high" if result.match_pct < 30 else "medium"
        elif result.match_pct < 70:
            sev = "low"
        else:
            sev = ""
        if sev:
            add(sev, "keywords", "keywords", f"Profile covers {result.match_pct}% of the job keywords.",
                text=", ".join(result.missing[:15]),
                hint="Ignore company/product names. Add only the skills you really have, in Skills and a role description.",
                question=f"Which of these do you actually use: {', '.join(result.missing[:8])}?")
        top = [k for k in job_kw[:8] if k in result.matched]
        top_head = [k for k in top if k in (p.headline + " " + p.about[:ABOUT_VISIBLE]).lower()]
        if top and not top_head:
            add("low", "keywords", "headline", "The headline and the visible About don't use any of the job's top keywords you have.",
                text=", ".join(top[:5]), hint="Move 2-3 of them into the headline or the first lines of About.")
    return out


def _check_misc(p: LinkedInProfile, add) -> None:
    if not p.education:
        add("medium", "education", "education", "No education entries.",
            hint="Add degrees, bootcamps or courses; LinkedIn uses schools for alumni search.",
            question="Any degree, course or bootcamp to list (even unfinished)?")
    if not p.certifications:
        add("low", "certifications", "certifications", "No certifications.",
            question="Do you hold any certification (cloud, language, agile...) worth listing?")
    if not p.languages:
        add("low", "languages", "languages", "No languages listed.",
            question="Which languages do you speak, and at what level?")
    if not p.location:
        add("medium", "location", "location", "No location: recruiters filter searches by location.",
            question="Which city/region should recruiters see (and are you open to remote/relocation)?")
    if p.custom_url is None:
        add("info", "custom_url", "custom_url", "Public profile URL unknown.",
            question="Have you set a custom URL (linkedin.com/in/your-name), or does it end in random characters?")
    elif not p.custom_url:
        add("low", "custom_url", "custom_url", "No public profile URL found.")
    elif is_default_url(p.custom_url):
        add("medium", "custom_url", "custom_url", "Profile URL is the auto-generated one (ends in random characters).",
            text=p.custom_url, hint="Edit it under 'Public profile & URL': e.g. linkedin.com/in/firstname-lastname.")
    if p.featured is None:
        add("info", "featured", "featured", "Featured section not in the export.",
            question="Do you have anything to pin in Featured (portfolio, repo, article, talk, case study)?")
    elif not p.featured:
        add("low", "featured", "featured", "Featured section is empty.",
            hint="Pin 1-3 items that prove your best claims: a repo, a demo, a write-up, a talk.")
    if p.open_to_work is None:
        add("info", "open_to_work", "open_to_work", "Open to Work status unknown.",
            question="Are you job hunting? If so: visible to all, recruiters only, or not at all?")


def _check_style(p: LinkedInProfile, add) -> None:
    texts = [("headline", p.headline), ("about", p.about),
             *((f"experience[{i}].description", e.description) for i, e in enumerate(p.experience))]
    for loc, text in texts:
        found = _filler(text)
        if found:
            add("medium" if len(found) > 1 else "low", "style", loc,
                f"Generic filler: {', '.join(repr(f) for f in found)}.", text=text[:200],
                hint="Replace with the concrete fact behind it: what exactly, how, for whom, what changed.")
    lines = [ln for e in p.experience for ln in _desc_lines(e.description)]
    openers = [_opener(ln) for ln in lines]
    if len(openers) >= 6:
        top, count = max(((v, openers.count(v)) for v in set(openers) if v), key=lambda x: x[1], default=("", 0))
        if count / len(openers) > 0.4:
            add("low", "style", "experience", f"'{top}...' opens {count} of {len(openers)} lines.",
                hint="Monotone openings read as generated. Vary verbs; lead some lines with the problem or result.")
    para = [x for x in re.split(r"\n\s*\n", p.about) if x.strip()]
    if p.about and len(p.about) > 800 and len(para) < 2:
        add("low", "style", "about", "About is one long block of text.",
            hint="Split into 3-5 short paragraphs or a short list: most readers skim on mobile.")


def score_linkedin(profile, target_role: str | None = None, job_texts: list[str] | None = None,
                   vault=None) -> LinkedInReport:
    """Score a LinkedIn profile section by section.

    `profile`: LinkedInProfile, Resume, or their dict/JSON forms. `target_role`: e.g. 'Data Engineer'.
    `job_texts`: job descriptions to check keyword coverage against.
    `vault`: a career Vault (or its path) to diff against: facts on the resume but not on LinkedIn, and
    the reverse, become 'consistency' issues with questions.
    """
    p = coerce_profile(profile)
    issues: list[LinkedInIssue] = []
    bullet_issue_ids: set[int] = set()

    def add(severity, section, location, message, text="", hint="", question="", bullet=False):
        issues.append(LinkedInIssue(severity=severity, section=section, location=location, message=message,
                                    text=text, hint=hint, question=question))
        if bullet:
            bullet_issue_ids.add(id(issues[-1]))

    target_terms: list[str] = []  # job-ad keywords; role title words aren't skills
    for jt in job_texts or []:
        target_terms += extract_keywords(jt)[:10]
    _check_headline(p, target_role, add)
    _check_about(p, add)
    bullets = _check_experience(p, add)
    _check_skills(p, target_terms, add)
    keywords = _check_keywords(p, target_role, job_texts, add)
    _check_misc(p, add)
    _check_style(p, add)
    if vault is not None:
        from resume_kit.linkedin.vault import compare_vault

        issues.extend(compare_vault(vault, p))

    scores = {}
    for sec in SECTIONS:
        sec_issues = [i for i in issues if i.section == sec]
        penalty = sum(_PENALTY[i.severity] for i in sec_issues if id(i) not in bullet_issue_ids)
        if bullets:  # bullet issues normalised per bullet, so long profiles aren't punished for detail
            penalty += sum(_PENALTY[i.severity] for i in sec_issues if id(i) in bullet_issue_ids) * 3 / bullets
        scores[sec] = max(0, round(100 - penalty * 4))
    # A section we know nothing about (only 'info' questions) is neither good nor bad: leave it out.
    known = {s: w for s, w in _WEIGHTS.items()
             if not (issues_in := [i for i in issues if i.section == s]) or any(i.severity != "info" for i in issues_in)}
    total = round(sum(scores[s] * w for s, w in known.items()) / sum(known.values()))
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    issues.sort(key=lambda i: order[i.severity])
    stats = {
        "headline_chars": len(p.headline), "about_chars": len(p.about),
        "about_visible_chars": min(len(p.about), ABOUT_VISIBLE), "experience_entries": len(p.experience),
        "experience_bullets": bullets, "skills": len(p.skills), "top_skills": len(p.top_skills),
        "source": p.source,
    }
    return LinkedInReport(score=total, section_scores=scores, issues=issues, stats=stats, keywords=keywords)
