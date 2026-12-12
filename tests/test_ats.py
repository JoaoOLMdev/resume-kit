"""ATS-alignment checks, before/after comparison, page fit and templates. All data is fictional."""

import warnings
from datetime import date
from pathlib import Path

import pymupdf
import pytest

from resume_kit import render
from resume_kit.schema import Resume
from resume_kit.scoring import compare_resumes, score_resume
from resume_kit.scoring.ats import recommended_pages, unevidenced_skills, years_of_experience
from resume_kit.scoring.compare import extract_numbers


def make(work=None, skills=None, education=True, **basics) -> Resume:
    data = {
        "basics": {"name": "Rosa Quintero", "label": "Backend Engineer", "email": "rosa@example.com",
                   "summary": "Backend engineer building payment APIs.", **basics},
        "work": work if work is not None else [{
            "name": "Lumen Freight", "position": "Backend Engineer", "location": "Porto, Portugal",
            "startDate": "2021-04", "endDate": "",
            "highlights": ["Cut invoice API latency from 800ms to 150ms with a Redis cache in Go.",
                           "Migrated 14 cron jobs to Airflow, ending weekly manual reruns.",
                           "Built the carrier webhook service in Python handling 40k events a day."]}],
        "skills": skills if skills is not None else [{"name": "Backend", "keywords": ["Go", "Python", "Redis", "Airflow"]}],
        "education": [{"institution": "Escola Norte", "studyType": "BSc", "area": "Informatics"}] if education else [],
    }
    return Resume.model_validate(data)


def messages(resume: Resume) -> list[str]:
    return [i.message for i in score_resume(resume).issues]


# --- experience entries in standard form -------------------------------------------------------

def test_clean_resume_has_no_ats_issues():
    report = score_resume(make())
    assert [i for i in report.issues if i.category == "ats"] == []
    assert report.stats["skills_evidenced_pct"] == 100.0


def test_missing_title_is_high():
    r = make(work=[{"name": "Lumen Freight", "startDate": "2021-04", "highlights": ["Built 3 things in Go."]}])
    issue = next(i for i in score_resume(r).issues if i.location == "work[0].position")
    assert issue.severity == "high"


def test_title_with_parenthesised_qualifier():
    r = make()
    r.work[0].position = "Developer (intern)"
    issue = next(i for i in score_resume(r).issues if i.location == "work[0].position")
    assert issue.severity == "low" and "Developer Intern" in issue.hint


def test_non_standard_date():
    r = make()
    r.work[0].startDate = "April 2021"
    assert any(m.startswith("Non-standard date 'April 2021'") for m in messages(r))


def test_year_only_start_date_is_low_note():
    r = make()
    r.work[0].startDate = "2021"
    issue = next(i for i in score_resume(r).issues if "Year-only" in i.message)
    assert issue.severity == "low"


def test_several_current_roles():
    r = make()
    r.work.append(r.work[0].model_copy(update={"name": "Ostra Labs", "startDate": "2018-01"}))
    assert any("roles have no end date" in m for m in messages(r))


def test_no_education_section():
    assert "No Education section." in messages(make(education=False))


# --- quantified results ----------------------------------------------------------------------

def test_recent_role_without_any_number_is_low_note_only():
    r = make()
    r.work[0].highlights = ["Rebuilt the invoice API in Go with a Redis cache.",
                            "Moved the cron jobs to Airflow and removed manual reruns.",
                            "Wrote the carrier webhook service in Python."]
    issue = next(i for i in score_resume(r).issues if i.message.startswith("No bullet in"))
    assert issue.severity == "low" and "leave it out" in issue.hint  # never push invented numbers


# --- skills evidenced in experience ------------------------------------------------------------

def test_skills_not_evidenced():
    r = make(skills=[{"name": "Stack", "keywords": ["Go", "Python", "Kafka", "Terraform", "Elixir", "C#"]}])
    missing, total = unevidenced_skills(r)
    assert missing == ["Kafka", "Terraform", "Elixir", "C#"] and total == 6
    issue = next(i for i in score_resume(r).issues if i.location == "skills" and i.category == "ats")
    assert issue.severity == "medium"


def test_skill_match_respects_word_boundaries():
    r = make(skills=[{"name": "Langs", "keywords": ["Go", "R", "Node.js", "CI/CD"]}])
    r.work[0].highlights = ["Ran Node.js workers behind a CI/CD pipeline for 9 teams in Go."]
    assert unevidenced_skills(r)[0] == ["R"]  # the 'r' inside 'workers' doesn't count


# --- prose bullets and length ------------------------------------------------------------------

def test_prose_bullets_flagged():
    long = ("Worked closely with the platform and finance teams over many months to carefully redesign "
            "the way invoices were generated, reviewed and delivered to carriers, which involved a lot "
            "of coordination, analysis of edge cases and careful rollout across all regions")
    r = make()
    r.work[0].highlights = [long, long + " again", long + " once more"]
    report = score_resume(r)
    assert any(m.startswith("Bullets average") for m in messages(r))
    assert report.stats["avg_bullet_words"] > 32


def test_too_long_for_career_length():
    r = make()
    r.work[0].highlights = [f"Shipped feature {n} of the carrier portal in Go with Redis and Airflow, used by {n}0 shippers."
                            for n in range(1, 50)]
    issue = next(i for i in score_resume(r).issues if i.message.startswith("About"))
    assert issue.category == "length" and issue.severity == "medium"


def test_years_of_experience_and_page_limit():
    r = make(work=[{"name": "A", "position": "Dev", "startDate": "2012-01", "endDate": "2016-01"},
                   {"name": "B", "position": "Dev", "startDate": "2016-02", "endDate": "2023-01"}])
    assert years_of_experience(r, today=date(2026, 1, 1)) == 11.0
    assert recommended_pages(r) == 2
    assert recommended_pages(make()) == 1


# --- compare -----------------------------------------------------------------------------------

def test_extract_numbers_skips_years_and_names():
    r = make()
    r.work[0].highlights = ["Moved 3 HTML5 apps to EC2 in 2023, saving R$ 40k and 25% of build time."]
    values = [v for v, _, _ in extract_numbers(r)]
    assert values == ["3", "r$40k", "25%"]


def test_compare_reports_lost_numbers():
    before = make()
    after = make()
    # a "depth" rewrite that keeps the detail but drops the figures
    after.work[0].highlights = [
        "Cut invoice API latency by adding a Redis read-through cache in front of the Go service.",
        "Migrated the cron jobs to Airflow DAGs, ending manual reruns.",
        "Built the carrier webhook service in Python with idempotent retries.",
    ]
    report = compare_resumes(before, after)
    lost = {n.value for n in report.lost_numbers}
    assert {"800ms", "150ms", "14", "40k"} <= lost
    assert report.lost_numbers[0].location == "work[0].highlights[0]"
    assert any("number(s) from the original are gone" in w for w in report.warnings)
    assert report.category_deltas["bullets"]["delta"] == (report.category_deltas["bullets"]["after"]
                                                         - report.category_deltas["bullets"]["before"])


def test_compare_identical_resumes():
    report = compare_resumes(make(), make())
    assert report.score_delta == 0 and not report.lost_numbers and not report.warnings
    assert report.fixed_issues == 0 and report.new_issues == []


def test_compare_counts_fixed_and_new_issues():
    before = make(education=False)
    after = make()
    after.work[0].position = ""
    report = compare_resumes(before, after)
    assert report.fixed_issues >= 1  # education added
    assert any(i["location"] == "work[0].position" for i in report.new_issues)


# --- rendering ---------------------------------------------------------------------------------

def test_templates_available_and_validated():
    assert {"classic", "modern"} <= set(render.available_templates())
    html = render.to_html(make(), template="modern")
    assert "Rosa Quintero" in html and "<table" not in html and "<img" not in html
    with pytest.raises(ValueError, match="Unknown template"):
        render.to_html(make(), template="fancy")


def _fake_pdf(path: Path, pages: int) -> Path:
    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page().insert_text((72, 72), "Rosa Quintero")
    doc.save(path)
    return path


def test_page_fit(tmp_path):
    r = make()
    assert render.page_fit(r, _fake_pdf(tmp_path / "one.pdf", 1)) == {
        "pages": 1, "max_pages": 1, "fits": True, "message": "1 page(s), within the 1-page limit."}
    two = render.page_fit(r, _fake_pdf(tmp_path / "two.pdf", 2))
    assert not two["fits"] and "aim for 1" in two["message"]
    assert render.page_fit(r, tmp_path / "two.pdf", max_pages=2)["fits"]


def test_publish_warns_when_pdf_too_long(tmp_path, monkeypatch):
    monkeypatch.setattr(render, "to_pdf", lambda resume, target, *a: _fake_pdf(Path(target), 3))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        render.publish(make(), "pdf", "en", out_dir=tmp_path)
    assert [w.category for w in caught] == [render.PageFitWarning]
