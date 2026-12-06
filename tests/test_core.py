import csv
import io
import json
import zipfile
from pathlib import Path

import pymupdf
import pytest

from resume_kit import match_job, parse_file, score_resume
from resume_kit.parsers.base import split_sections
from resume_kit.parsers.linkedin_pdf import parse_linkedin_pdf
from resume_kit.render import to_html, to_markdown
from resume_kit.schema import Resume
from resume_kit.scoring.rules import check_bullet

EXAMPLES = Path(__file__).parent.parent / "examples"


@pytest.fixture
def sample() -> Resume:
    return Resume.model_validate_json((EXAMPLES / "sample_resume.json").read_text(encoding="utf-8"))


def test_weak_bullet_flagged():
    kinds = {i.message.split(" ")[0] for i in check_bullet("b", "Responsible for the checkout API.")}
    assert "Starts" in kinds and "No" in kinds


def test_strong_bullet_passes():
    assert check_bullet("b", "Rebuilt the checkout API in Go, cutting p95 latency from 900ms to 180ms.") == []


def test_score_sample(sample):
    report = score_resume(sample)
    assert 0 < report.score < 100
    locations = {i.location for i in report.issues}
    assert "work[0].highlights[0]" in locations
    assert "work[1].highlights" in locations
    assert report.issues[0].severity in ("high", "medium")


def test_match_job(sample):
    result = match_job(sample, (EXAMPLES / "sample_job.txt").read_text(encoding="utf-8"))
    assert "postgresql" in result.matched and "go" in result.matched
    assert "kubernetes" in result.missing and "redis" in result.missing


def test_split_sections():
    text = "Jane Doe\njane@x.com\n\nEXPERIENCE\nDev at X\n\nEducação\nUSP\n\nSkills:\nPython"
    sections = split_sections(text)
    assert set(sections) == {"header", "experience", "education", "skills"}


def test_render(sample):
    html = to_html(sample)
    assert "Alex Rivera" in html and "Mar 2021" in html and "Present" in html
    assert "## Experience" in to_markdown(sample)


def test_linkedin_zip(tmp_path):
    def csv_bytes(rows):
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
        return buf.getvalue().encode("utf-8-sig")

    z = tmp_path / "Basic_LinkedInDataExport.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Profile.csv", csv_bytes([{"First Name": "Ana", "Last Name": "Silva",
                                              "Headline": "Data Engineer", "Summary": "Builds pipelines."}]))
        zf.writestr("Positions.csv", csv_bytes([{"Company Name": "Nubank", "Title": "Data Engineer",
                                                "Description": "- Built Airflow DAGs for 200 jobs\n- Cut costs 30%",
                                                "Location": "São Paulo", "Started On": "Jan 2022", "Finished On": ""}]))
        zf.writestr("Skills.csv", csv_bytes([{"Name": "Airflow"}, {"Name": "Spark"}]))
    result = parse_file(z)
    r = result.resume
    assert r.basics.name == "Ana Silva"
    assert r.work[0].startDate == "2022-01" and len(r.work[0].highlights) == 2
    assert [s.name for s in r.skills] == ["Airflow", "Spark"]


LINKEDIN_PDF_TEXT = """Contact
ana@example.com
www.linkedin.com/in/anasilva (LinkedIn)
Top Skills
Apache Airflow
Python
Languages
English (Full Professional)
Ana Silva
Data Engineer at Nubank
São Paulo, Brazil
Summary
I build reliable data pipelines.
Experience
Nubank
Data Engineer
January 2022 - Present (2 years 11 months)
São Paulo, Brazil
- Built Airflow DAGs orchestrating 200 daily jobs
Page 1 of 2
Startly
Junior Developer
March 2019 - December 2021 (2 years 10 months)
Built internal dashboards.
Education
Universidade de São Paulo
Bachelor's degree, Computer Science · (2015 - 2019)
Page 2 of 2"""


def test_linkedin_pdf_text():
    r = parse_linkedin_pdf(LINKEDIN_PDF_TEXT).resume
    assert (r.basics.name, r.basics.label) == ("Ana Silva", "Data Engineer at Nubank")
    assert r.basics.email == "ana@example.com"
    assert [(w.name, w.position, w.startDate, w.endDate) for w in r.work] == [
        ("Nubank", "Data Engineer", "2022-01", ""),
        ("Startly", "Junior Developer", "2019-03", "2021-12"),
    ]
    assert r.work[0].location == "São Paulo, Brazil"
    assert r.work[0].highlights == ["Built Airflow DAGs orchestrating 200 daily jobs"]
    assert r.education[0].studyType == "Bachelor's degree" and r.education[0].endDate == "2019"
    assert [s.name for s in r.skills] == ["Apache Airflow", "Python"]
    assert r.languages[0].fluency == "Full Professional"


def test_parse_generic_pdf(tmp_path, sample):
    pdf = tmp_path / "cv.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), to_markdown(sample).replace("#", "").replace("*", ""), fontsize=9)
    doc.save(pdf)
    result = parse_file(pdf)
    assert result.source == "pdf" and result.resume is None
    assert "experience" in result.sections and "Alex Rivera" in result.raw_text


def test_schema_roundtrip(sample):
    assert Resume.model_validate(json.loads(sample.model_dump_json())) == sample
