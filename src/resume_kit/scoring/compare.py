"""Compare two versions of a resume (before/after a rewrite).

The internal score can rise while an external ATS score falls: a rewrite that turns numbers into
prose reads better to a human but loses the quantified results scanners reward. This report makes
that visible: per-category deltas, plus every number that disappeared and where it used to be.
"""

from __future__ import annotations

import re
from collections import Counter

from pydantic import BaseModel, Field

from resume_kit.schema import Resume
from resume_kit.scoring.rules import score_resume

# A standalone number with an optional currency prefix and unit suffix: "40%", "R$ 2M", "1,200",
# "3x", "180ms". Digits glued to words (HTML5, EC2) and 4-digit years are not numbers here.
_NUMBER = re.compile(
    r"(?<![^\W_])(?:R\$|US\$|[$€£])?\s?(?!(?:19|20)\d{2}\b)\d+(?:[.,]\d+)*\+?"
    r"(?:\s?(?:%|ms\b|[kKmMxX]\b|mi\b|bi\b|h\b))?"
)


class NumberChange(BaseModel):
    value: str
    location: str
    text: str


class CompareReport(BaseModel):
    score_before: int
    score_after: int
    score_delta: int
    category_deltas: dict[str, dict[str, int]] = Field(description="{category: {before, after, delta}}")
    stats_before: dict[str, int | float]
    stats_after: dict[str, int | float]
    lost_numbers: list[NumberChange] = Field(description="Numbers in 'before' that no longer appear in 'after'")
    added_numbers: list[NumberChange]
    fixed_issues: int
    new_issues: list[dict] = Field(description="High/medium issues present only in 'after'")
    warnings: list[str]

    def summary(self) -> str:
        sign = "+" if self.score_delta >= 0 else ""
        return (f"Score {self.score_before} -> {self.score_after} ({sign}{self.score_delta}); "
                f"{len(self.lost_numbers)} numbers lost, {len(self.added_numbers)} added; "
                f"{self.fixed_issues} issues fixed, {len(self.new_issues)} new high/medium issues")


def _norm(value: str) -> str:
    return re.sub(r"\s+", "", value).lower()


def extract_numbers(resume: Resume) -> list[tuple[str, str, str]]:
    """(normalised number, location, text) for every number in the summary, role summaries and bullets."""
    texts = [("basics.summary", resume.basics.summary)]
    texts += [(f"work[{i}].summary", w.summary) for i, w in enumerate(resume.work)]
    texts += resume.all_bullets()
    out = []
    for loc, text in texts:
        out += [(_norm(m.group()), loc, text) for m in _NUMBER.finditer(text or "")]
    return out


def _diff(a: list[tuple[str, str, str]], b: list[tuple[str, str, str]]) -> list[NumberChange]:
    """Entries of a whose value occurs fewer times in b (multiset difference, keeps a's order)."""
    left = Counter(v for v, _, _ in a) - Counter(v for v, _, _ in b)
    out = []
    for value, loc, text in a:
        if left[value] > 0:
            left[value] -= 1
            out.append(NumberChange(value=value, location=loc, text=text))
    return out


def compare_resumes(before: Resume, after: Resume) -> CompareReport:
    rb, ra = score_resume(before), score_resume(after)
    cats = {c: {"before": rb.category_scores[c], "after": ra.category_scores[c],
                "delta": ra.category_scores[c] - rb.category_scores[c]} for c in rb.category_scores}
    nb, na = extract_numbers(before), extract_numbers(after)
    lost, added = _diff(nb, na), _diff(na, nb)

    key = lambda i: (i.location, i.message)  # noqa: E731
    before_keys, after_keys = {key(i) for i in rb.issues}, {key(i) for i in ra.issues}
    fixed = len(before_keys - after_keys)
    new = [i.model_dump() for i in ra.issues if key(i) not in before_keys and i.severity != "low"]

    warnings = []
    if lost:
        warnings.append(
            f"{len(lost)} number(s) from the original are gone ({', '.join(n.value for n in lost[:8])}). "
            "External ATS scanners reward quantified bullets: put each real number back, or confirm "
            "with the user that it was wrong.")
        if ra.score >= rb.score:
            warnings.append("The internal score didn't fall, but losing real numbers is the pattern that "
                            "made an external ATS score drop. Don't trust the internal score here.")
    pct_b, pct_a = rb.stats.get("bullets_with_metrics_pct", 0), ra.stats.get("bullets_with_metrics_pct", 0)
    if pct_a < pct_b - 10:
        warnings.append(f"Quantified bullets fell from {pct_b}% to {pct_a}%.")
    words_b, words_a = rb.stats.get("avg_bullet_words", 0), ra.stats.get("avg_bullet_words", 0)
    if words_b and words_a > words_b * 1.3 and words_a > 25:
        warnings.append(f"Bullets grew from {words_b} to {words_a} words on average: keep them to 1-2 lines.")

    return CompareReport(
        score_before=rb.score, score_after=ra.score, score_delta=ra.score - rb.score,
        category_deltas=cats, stats_before=rb.stats, stats_after=ra.stats,
        lost_numbers=lost, added_numbers=added, fixed_issues=fixed, new_issues=new, warnings=warnings,
    )
