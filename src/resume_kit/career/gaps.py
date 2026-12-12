"""What the vault is missing, so the agent asks only about real gaps."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from pydantic import BaseModel

from resume_kit.career.models import Answer, Education, Entry, Experience, Project
from resume_kit.career.store import Vault, has_story


class Gap(BaseModel):
    entry: str
    kind: str
    message: str
    question: str = ""
    field: str = ""  # the entry field that answers it; pass it to career_add_fact


# Gap kind -> the field an answer fills. Fields in one group answer the same gap.
_KIND_FIELD = {"dates": "dates", "employment_type": "employment_type", "metrics": "metrics",
               "unverified_metrics": "metrics", "story": "story", "highlights": "highlights"}
_FIELD_GROUPS = [{"dates", "start", "end", "current", "date"}, {"story", "description", "summary"}]

_QUESTION_STOPWORDS = set("""
a an the and or of to in on at for with as is are was were be do does did you your yours this that it
what when where which who how why any some there have has had can could would should
o os as de do da dos das em no na nos nas que qual quais quando onde como voce seu sua seus suas e ou
um uma para por com foi era tem
el la los las del en cual cuales cuando donde tu su sus y un una con fue es
""".split())


def _same_field(a: str, b: str) -> bool:
    return a == b or any(a in g and b in g for g in _FIELD_GROUPS)


def _tokens(question: str) -> list[str]:
    text = unicodedata.normalize("NFKD", question).encode("ascii", "ignore").decode().lower()
    return [w for w in re.findall(r"[a-z0-9+#]+", text) if w not in _QUESTION_STOPWORDS]


def similar_questions(a: str, b: str) -> bool:
    """Loose match: same words after dropping accents, punctuation and stopwords, in any order."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return False
    dice = 2 * len(set(ta) & set(tb)) / (len(set(ta)) + len(set(tb)))
    return dice >= 0.6 or SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio() >= 0.8


def is_answered(gap: Gap, answers: list[Answer]) -> bool:
    """A gap is answered by a qa/ record for the same entry and field, or, when either side has no
    field recorded, by a similar question (for the same entry, or with no entry at all)."""
    for a in answers:
        if gap.entry in a.related:
            if a.field and gap.field:
                if _same_field(a.field, gap.field):
                    return True
                continue
            if similar_questions(gap.question, a.question):
                return True
        elif not a.related and similar_questions(gap.question, a.question):
            return True
    return False


def _label(e: Entry) -> str:
    if isinstance(e, Experience):
        return f"{e.title or '?'} at {e.company or '?'}"
    return getattr(e, "name", "") or getattr(e, "institution", "") or e.id


def find_gaps(vault: Vault) -> list[Gap]:
    gaps: list[Gap] = []
    p = vault.profile
    for field, question in (("name", "What is your full name as it should appear on the resume?"),
                            ("email", "Which email should recruiters use?"),
                            ("headline", "What headline describes you in one line (role + focus)?"),
                            ("target_roles", "Which roles are you targeting next?"),
                            ("summary", "How would you summarise your career in 2-3 sentences?")):
        if not getattr(p, field):
            gaps.append(Gap(entry="profile", kind="profile", message=f"profile has no {field}", question=question,
                            field=field))

    for e in vault.of_type(Experience):
        assert isinstance(e, Experience)
        name = _label(e)
        if not e.start or not (e.end or e.current):
            gaps.append(Gap(entry=e.id, kind="dates", message=f"{name}: start or end date missing",
                            question=f"When did you start and leave {e.company or 'this job'} (month/year)?"))
        if not e.employment_type:
            gaps.append(Gap(entry=e.id, kind="employment_type", message=f"{name}: employment type unknown",
                            question=f"Was {name} full-time, part-time, contract, freelance or an internship?"))
        if not e.metrics:
            gaps.append(Gap(entry=e.id, kind="metrics", message=f"{name}: no metrics",
                            question=f"What changed because of your work as {name}? Any number (users, time, "
                                     "money, errors, volume), even a range?"))
        elif not any(m.verified for m in e.metrics):
            gaps.append(Gap(entry=e.id, kind="unverified_metrics", message=f"{name}: metrics not confirmed",
                            question=f"Can you confirm the numbers for {name}?"))
        if not has_story(e):
            gaps.append(Gap(entry=e.id, kind="story", message=f"{name}: no story in the body",
                            question=f"What was the hardest problem you solved as {name}, how did you approach "
                                     "it, and what was the result?"))
        if not e.highlights:
            gaps.append(Gap(entry=e.id, kind="highlights", message=f"{name}: no bullets"))

    for e in vault.of_type(Project):
        assert isinstance(e, Project)
        if not has_story(e) and not e.description:
            gaps.append(Gap(entry=e.id, kind="story", message=f"project {e.name}: no description or story",
                            question=f"What does {e.name} do, and what was your part?"))
    for e in vault.of_type(Education):
        assert isinstance(e, Education)
        if not e.end and not e.start:
            gaps.append(Gap(entry=e.id, kind="dates", message=f"{e.institution}: no dates",
                            question=f"When did you study at {e.institution} (or expected end)?"))

    for s in vault.skills.skills:
        if not s.evidence:
            gaps.append(Gap(entry="skills", kind="skill_evidence", message=f"skill {s.name}: no evidence",
                            question=f"Where did you use {s.name} (which job or project)?", field=f"skills.{s.name}"))

    # facts that exist only on one side
    for e in [p, *vault.entries.values()]:
        if isinstance(e, Answer) or e.visibility == "private":
            continue
        kinds = e.source_kinds()
        if "resume" in kinds and "linkedin" not in kinds:
            gaps.append(Gap(entry=e.id, kind="only_resume", message=f"{_label(e)}: on the resume, not on LinkedIn"))
        elif "linkedin" in kinds and "resume" not in kinds:
            gaps.append(Gap(entry=e.id, kind="only_linkedin", message=f"{_label(e)}: on LinkedIn, not on the resume"))

    for g in gaps:
        g.field = g.field or _KIND_FIELD.get(g.kind, "")
    answers = [a for a in vault.of_type(Answer) if isinstance(a, Answer)]
    return [g for g in gaps if not g.question or not is_answered(g, answers)]
