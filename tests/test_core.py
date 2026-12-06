import csv
import io
import json
import zipfile
from pathlib import Path

import pymupdf
import pytest

from resume_kit import match_job, parse_file, score_resume
from resume_kit.parsers.base import split_sections
from resume_kit.render import detect_language, publish, slugify, to_html, to_markdown
from resume_kit.schema import Project, Resume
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
    md = to_markdown(sample)
    assert "## Experience" in md and "**Backend:** Python, Go" in md


def test_render_portuguese(sample):
    sample.work[0].highlights = ["Desenvolvi a integração de pagamentos com uma equipe de cinco pessoas."]
    sample.basics.summary = "Desenvolvedor com experiência em sistemas de pagamento e integração de APIs."
    assert detect_language(sample) == "pt"
    html = to_html(sample)
    assert "Experiência Profissional" in html and "mar 2021" in html and "Atual" in html
    assert "Summary" not in html
    assert "Experience" in to_html(sample, lang="en")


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


def _make_linkedin_pdf(path: Path) -> None:
    """Build a PDF that mimics LinkedIn's export layout (sidebar + main column, sized fonts)."""
    grey, dark, white = (0.69, 0.69, 0.69), (0.1, 0.1, 0.1), (1, 1, 1)
    sidebar = [("Contato", 13, white), ("ana@example.com", 10.5, white),
               ("www.linkedin.com/in/anasilva", 11, white), ("(LinkedIn)", 11, grey),
               ("Principais competências", 13, white), ("Apache Airflow", 10.5, white), ("Python", 10.5, white),
               ("Languages", 13, white), ("English (Full Professional)", 10.5, white)]
    main = [("Ana Silva", 26, dark), ("Data Engineer | Spark, Airflow,", 12, dark), ("AWS", 12, dark),
            ("São Paulo, Brasil", 12, grey), ("Resumo", 15.8, dark), ("Construo pipelines de dados.", 12, dark),
            ("Experiência", 15.8, dark),
            ("Nubank", 12, dark), ("2 anos 11 meses", 10.5, dark),
            ("Data Engineer", 11.5, dark), ("janeiro de 2024 - Present (1 ano)", 10.5, dark),
            ("São Paulo, Brasil", 10.5, grey), ("- Built Airflow DAGs orchestrating", 10.5, dark),
            ("200 daily jobs", 10.5, dark),
            ("Junior Data Engineer", 11.5, dark), ("março de 2022 - dezembro de 2023 (1 ano 10 meses)", 10.5, dark),
            ("Maintained ETL jobs.", 10.5, dark),
            ("Startly", 12, dark), ("Developer", 11.5, dark), ("2020 - 2021 (1 ano)", 10.5, dark),
            ("Formação acadêmica", 15.8, dark), ("Universidade de São Paulo", 12, dark),
            ("Bacharelado, Ciência da Computação · (2015 - 2019)", 10.5, dark)]
    doc = pymupdf.open()
    page = doc.new_page()
    for x, items in ((22, sidebar), (224, main)):
        y = 40
        for text, size, color in items:
            page.insert_text((x, y), text, fontsize=size, color=color)
            y += size + 6
    page.insert_text((384, 820), "Page 1 of 1", fontsize=9)
    doc.save(path)


def test_linkedin_pdf(tmp_path):
    pdf = tmp_path / "Profile.pdf"
    _make_linkedin_pdf(pdf)
    result = parse_file(pdf)
    assert result.source == "linkedin_pdf"
    r = result.resume
    assert r.basics.name == "Ana Silva"
    assert r.basics.label == "Data Engineer | Spark, Airflow, AWS"
    assert r.basics.location.city == "São Paulo, Brasil"
    assert r.basics.email == "ana@example.com"
    assert r.basics.summary == "Construo pipelines de dados."
    assert [(w.name, w.position, w.startDate, w.endDate) for w in r.work] == [
        ("Nubank", "Data Engineer", "2024-01", ""),
        ("Nubank", "Junior Data Engineer", "2022-03", "2023-12"),
        ("Startly", "Developer", "2020", "2021"),
    ]
    assert r.work[0].location == "São Paulo, Brasil"
    assert r.work[0].highlights == ["Built Airflow DAGs orchestrating 200 daily jobs"]
    assert r.work[1].summary == "Maintained ETL jobs."
    assert (r.education[0].studyType, r.education[0].area, r.education[0].endDate) == (
        "Bacharelado", "Ciência da Computação", "2019")
    assert [s.name for s in r.skills] == ["Apache Airflow", "Python"]
    assert (r.languages[0].language, r.languages[0].fluency) == ("English", "Full Professional")


def test_portuguese_headings():
    sections = split_sections("Nome\nRESUMO PROFISSIONAL\nDev\nCOMPETÊNCIAS TÉCNICAS\nPHP")
    assert set(sections) == {"header", "summary", "skills"}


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


def test_publish_to_output_folder(tmp_path, sample):
    assert slugify("Zoë Núñez Gonçalves") == "zoe-nunez-goncalves"
    path = publish(sample, fmt="md", lang="en", out_dir=tmp_path)
    assert path == (tmp_path / "alex-rivera" / "alex-rivera-cv-en.md").resolve()
    saved = Resume.model_validate_json((tmp_path / "alex-rivera" / "resume-en.json").read_text(encoding="utf-8"))
    assert saved == sample
    tailored = publish(sample, fmt="md", lang="en", out_dir=tmp_path, variant="Acme Corp")
    assert tailored.name == "alex-rivera-cv-en-acme-corp.md" and path.exists()


def test_style_flags_filler_and_monotony(sample):
    sample.work[0].highlights = [
        "Built the checkout API with high availability for 2M users.",
        "Built a seamless billing flow, cutting refunds 10%.",
        "Built robust dashboards used by 40 analysts.",
    ]
    issues = [i for i in score_resume(sample).issues if i.category == "style"]
    messages = " ".join(i.message for i in issues)
    assert "high availability" in messages and "seamless" in messages and "robust" in messages
    assert "3 bullets start with 'built...'" in messages


def test_concrete_bullet_without_number_is_low_severity():
    deep = check_bullet("b", "Ported the legacy widgets to React with Storybook for the Shopify Hydrogen migration.")
    vague = check_bullet("b", "Worked on improvements to the website components.")
    assert [i.severity for i in deep if "No number" in i.message] == ["low"]
    assert any(i.severity == "medium" and "few concrete details" in i.message for i in vague)


def test_match_job_portuguese_list_and_versions(sample):
    sample.skills[0].keywords += ["CSS3", "MySQL"]
    jd = ("Requisitos: PHP 8+; Laravel; SQL e PostgreSQL; HTML, CSS e JavaScript.\n"
          "Realizar testes; Auxiliar o time; métodos GET e POST.")
    result = match_job(sample, jd)
    assert {"css", "sql"} <= set(result.matched)
    assert "laravel" in result.missing
    assert not {"realizar", "auxiliar", "get", "post"} & set(result.job_keywords)


def test_render_clickable_links(sample):
    sample.projects = [Project(name="Demo", url="github.com/acme/demo")]
    html = to_html(sample)
    assert 'href="mailto:alex.rivera@example.com"' in html
    assert 'href="https://github.com/acme/demo"' in html
