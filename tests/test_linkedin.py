"""LinkedIn optimizer tests. All people, companies and numbers here are fictional."""

import csv
import io
import json
import zipfile
from pathlib import Path

import pymupdf
import pytest
from typer.testing import CliRunner

from resume_kit.cli import app
from resume_kit.linkedin import (
    LIMITS,
    LinkedInProfile,
    compare_vault,
    draft_from_vault,
    linkedin_from_resume,
    load_profile,
    profile_from_resume,
    profile_from_vault,
    score_linkedin,
)
from resume_kit.linkedin.model import is_default_url
from resume_kit.schema import Resume

EXAMPLES = Path(__file__).parent.parent / "examples"

STRONG_ABOUT = (
    "I cut checkout latency from 900ms to 180ms for 2M monthly shoppers at Orbital Pay by moving billing "
    "to Go microservices.\n\n"
    "I'm a backend engineer who builds payment APIs that stay fast during sales peaks. For 5 years I have "
    "worked on checkout, billing and fraud services for marketplaces and fintechs.\n\n"
    "Some results:\n- Migrated 14 billing jobs from cron to Kafka consumers, cutting failed charges by 30%.\n"
    "- Built the refund API used by 3 partner banks.\n- Mentored 4 junior engineers through their first on-call.\n\n"
    "I work with Go, Python, PostgreSQL, Kafka, Docker and AWS.\n\n"
    "Open to senior backend roles in payments. Message me here or at mara@example.com."
)


def strong_profile() -> LinkedInProfile:
    return LinkedInProfile(
        name="Mara Quell",
        headline="Senior Backend Engineer | Go, Python, Kafka | Payment APIs that stay fast at peak",
        about=STRONG_ABOUT,
        location="Porto, Portugal",
        custom_url="linkedin.com/in/maraquell",
        open_to_work=True,
        experience=[{
            "title": "Backend Engineer", "company": "Orbital Pay", "startDate": "2021-02",
            "description": "Checkout and billing team (6 engineers, 2M monthly shoppers).\n"
                           "- Migrated billing from a Django monolith to Go microservices, cutting p95 latency from 900ms to 180ms.\n"
                           "- Moved 14 cron jobs to Kafka consumers, cutting failed charges by 30%.\n"
                           "- Built the refund API used by 3 partner banks, on PostgreSQL and AWS.",
        }, {
            "title": "Software Developer", "company": "Tidewell", "startDate": "2019-01", "endDate": "2021-01",
            "description": "Internal tools team.\n- Rebuilt the invoicing service in Python, cutting month-end close from 3 days to 1.\n"
                           "- Containerised 12 services with Docker for the first CI pipeline.",
        }],
        education=[{"school": "Northgate Polytechnic", "degree": "BSc", "field": "Computer Science"}],
        skills=["Go", "Python", "Kafka", "PostgreSQL", "Docker", "AWS", "Microservices", "Django"],
        top_skills=["Go", "Kafka", "PostgreSQL"],
        featured=[{"title": "Billing migration write-up", "url": "https://example.com/post", "kind": "article"}],
        certifications=[{"name": "AWS Certified Developer", "issuer": "Amazon Web Services"}],
        languages=[{"name": "English", "proficiency": "Full professional"}],
    )


def weak_profile() -> LinkedInProfile:
    return LinkedInProfile(
        name="Teo Brandt",
        headline="Developer at Lumacorp",
        about="Hi, I'm Teo, a passionate and results-driven developer and team player.",
        custom_url="https://www.linkedin.com/in/teo-brandt-8f3a21b9",
        experience=[{"title": "Developer", "company": "Lumacorp", "description": ""},
                    {"title": "Intern", "company": "Brightfold", "description": "Responsible for tests."}],
        skills=["Teamwork"],
        featured=[],
        open_to_work=False,
    )


def _issues(report, section):
    return [i for i in report.issues if i.section == section]


def test_strong_profile_scores_high():
    report = score_linkedin(strong_profile(), target_role="Backend Engineer")
    assert report.score >= 90, [(i.severity, i.location, i.message) for i in report.issues]
    assert not [i for i in report.issues if i.severity == "high"]


def test_weak_profile_scores_low_with_questions():
    weak = score_linkedin(weak_profile(), target_role="Backend Engineer")
    assert weak.score < score_linkedin(strong_profile(), target_role="Backend Engineer").score - 25
    messages = " ".join(i.message for i in weak.issues)
    assert "just a job title" in messages
    assert "greeting" in messages                   # About hook wasted on "Hi, I'm..."
    assert "auto-generated" in messages             # default URL with a hash suffix
    assert "has no description" in messages
    assert any("passionate" in i.message for i in _issues(weak, "style"))
    assert any(i.question for i in weak.issues)     # gaps become questions, not invented text


def test_limits_enforced():
    p = strong_profile()
    p.headline = "Backend Engineer | " + "Go, " * 60
    p.about = "I build APIs. " * 200
    p.experience[0].description = "- Built 3 APIs in Go.\n" * 120
    report = score_linkedin(p)
    highs = {i.location for i in report.issues if i.severity == "high"}
    assert {"headline", "about", "experience[0].description"} <= highs
    assert len(p.headline) > LIMITS["headline"] and len(p.about) > LIMITS["about"]


def test_about_hook_and_voice():
    p = strong_profile()
    p.about = "Mara is a backend engineer. She builds things for companies. " * 12
    report = score_linkedin(p)
    msgs = [i.message for i in _issues(report, "about")]
    assert any("third person" in m for m in msgs)
    assert any("visible" in m for m in msgs)


def test_first_person_bullets_not_flagged():
    p = strong_profile()
    p.experience[0].description = "- I migrated 14 billing jobs to Kafka, cutting failed charges by 30%."
    report = score_linkedin(p)
    assert not any("first person" in i.message for i in report.issues)


def test_keywords_against_job():
    job = "We need a Backend Engineer with Go, Kafka, Kubernetes, Terraform and PostgreSQL."
    report = score_linkedin(strong_profile(), "Backend Engineer", [job])
    assert {"kubernetes", "terraform"} <= set(report.keywords["missing"])
    assert {"go", "kafka"} <= set(report.keywords["matched"])
    no_target = score_linkedin(strong_profile())
    assert any(i.severity == "info" and i.section == "keywords" for i in no_target.issues)


def test_skills_alignment():
    p = strong_profile()
    p.skills = ["Go", "Figma", "Excel", "Salesforce", "Tableau", "SAP"]
    p.top_skills = ["Figma", "Excel"]
    report = score_linkedin(p, "Backend Engineer", ["Backend Engineer: Go, Kafka, PostgreSQL"])
    msgs = " ".join(i.message for i in _issues(report, "skills"))
    assert "not in Skills" in msgs and "kafka" in msgs
    assert "top skills" in msgs


def test_default_url_detection():
    assert is_default_url("https://www.linkedin.com/in/jo-doe-4b2a19c7/")
    assert not is_default_url("linkedin.com/in/jodoe")


def test_unknown_sections_are_questions_not_penalties():
    p = strong_profile()
    p.featured, p.open_to_work, p.custom_url = None, None, None
    report = score_linkedin(p, "Backend Engineer")
    unknown = [i for i in report.issues if i.section in {"featured", "open_to_work", "custom_url"}]
    assert unknown and all(i.severity == "info" and i.question for i in unknown)
    assert report.score >= score_linkedin(strong_profile(), "Backend Engineer").score - 1


@pytest.fixture
def sample() -> Resume:
    return Resume.model_validate_json((EXAMPLES / "sample_resume.json").read_text(encoding="utf-8"))


def test_profile_from_resume(sample):
    p = profile_from_resume(sample)
    assert p.headline == sample.basics.label
    assert p.experience[0].company == "Acme Payments"
    assert "• Migrated the billing service" in p.experience[0].description
    assert "Backend" not in p.skills and "Python" in p.skills  # group label dropped, keywords kept
    assert p.featured is None and p.open_to_work is None


def test_draft_from_resume(sample):
    d = linkedin_from_resume(sample, target_role="Backend Engineer")
    assert d.headline_candidates and all(len(h) <= LIMITS["headline"] for h in d.headline_candidates)
    assert all(h.startswith("Backend Engineer") for h in d.headline_candidates)
    assert d.hook_candidates[0].startswith("Migrated the billing service")  # the bullet with real numbers
    assert "900ms" in d.about_skeleton and "[" in d.about_skeleton           # facts + slots, no invention
    assert "Acme Payments" in d.about_skeleton
    assert len(d.top_skills) <= LIMITS["top_skills"] and "Python" in d.skills
    assert any("Startly" in q for q in d.questions)                            # role without bullets -> question
    assert d.lang == "en"


def test_draft_portuguese():
    r = Resume.model_validate({
        "basics": {"label": "Desenvolvedora Backend"},
        "work": [{"name": "Ventoria", "position": "Desenvolvedora", "highlights": [
            "Desenvolvi a API de pagamentos em Python para 40 lojas parceiras, com integração de notificações."]}],
    })
    d = linkedin_from_resume(r)
    assert d.lang == "pt" and "Sou Desenvolvedora Backend" in d.about_skeleton


def _csv(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def test_load_zip_export(tmp_path):
    z = tmp_path / "export.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Profile.csv", _csv([{"First Name": "Lia", "Last Name": "Okafor",
                                         "Headline": "Data Engineer at Quarrystone", "Summary": "I build pipelines.",
                                         "Geo Location": "Leeds"}]))
        zf.writestr("Positions.csv", _csv([{"Company Name": "Quarrystone", "Title": "Data Engineer",
                                           "Description": "- Built Airflow DAGs for 120 daily jobs",
                                           "Started On": "Mar 2022", "Finished On": ""}]))
        zf.writestr("Skills.csv", _csv([{"Name": "Airflow"}, {"Name": "Spark"}]))
    p = load_profile(z)
    assert p.source == "linkedin_zip" and p.skills_complete and p.skills == ["Airflow", "Spark"]
    assert p.custom_url is None  # not in the export -> asked, not penalised
    report = score_linkedin(p, "Data Engineer")
    assert any("just a job title" in i.message for i in report.issues)


def _make_linkedin_pdf(path: Path) -> None:
    """Mimic LinkedIn's PDF layout (sidebar + main column, sized fonts). ASCII only."""
    grey, dark, white = (0.69, 0.69, 0.69), (0.1, 0.1, 0.1), (1, 1, 1)
    sidebar = [("Contact", 13, white), ("rui@example.com", 10.5, white),
               ("www.linkedin.com/in/rui-vanter-3c9e7a12", 11, white), ("(LinkedIn)", 11, grey),
               ("Top Skills", 13, white), ("Kotlin", 10.5, white), ("Android", 10.5, white)]
    main = [("Rui Vanter", 26, dark), ("Mobile Developer at Pellucid", 12, dark),
            ("Lyon, France", 12, grey), ("Summary", 15.8, dark), ("I build Android apps.", 12, dark),
            ("Experience", 15.8, dark),
            ("Pellucid", 12, dark), ("Mobile Developer", 11.5, dark), ("January 2023 - Present (1 year)", 10.5, dark),
            ("Lyon, France", 10.5, grey),
            ("- Shipped the offline mode used by 80 field technicians", 10.5, dark),
            ("- Cut app start time from 4s to 1.5s", 10.5, dark),
            ("- Moved crash reporting to a self-hosted Sentry", 10.5, dark),
            ("Education", 15.8, dark), ("Rhone Institute of Technology", 12, dark),
            ("BSc, Software Engineering (2018 - 2022)", 10.5, dark)]
    doc = pymupdf.open()
    page = doc.new_page()
    for x, items in ((22, sidebar), (224, main)):
        y = 40
        for text, size, color in items:
            page.insert_text((x, y), text, fontsize=size, color=color)
            y += size + 6
    page.insert_text((384, 820), "Page 1 of 1", fontsize=9)
    doc.save(path)


def test_load_pdf_export(tmp_path):
    pdf = tmp_path / "Profile.pdf"
    _make_linkedin_pdf(pdf)
    p = load_profile(pdf)
    assert p.source == "linkedin_pdf" and p.headline == "Mobile Developer at Pellucid"
    assert [(e.company, e.title) for e in p.experience] == [("Pellucid", "Mobile Developer")]
    assert "80 field technicians" in p.experience[0].description and p.education[0].school.startswith("Rhone")
    assert p.top_skills == ["Kotlin", "Android"] and not p.skills_complete
    report = score_linkedin(p, "Android Developer")
    skills = _issues(report, "skills")
    assert any(i.severity == "info" for i in skills)            # partial list: ask, don't penalise
    assert not any(i.message.startswith("Only") for i in skills)
    assert any("auto-generated" in i.message for i in report.issues)


def test_cli_linkedin(tmp_path, sample):
    profile = tmp_path / "profile.json"
    profile.write_text(strong_profile().model_dump_json(), encoding="utf-8")
    job = tmp_path / "job.txt"
    job.write_text("Backend Engineer: Go, Kafka, Kubernetes.", encoding="utf-8")
    runner = CliRunner()
    out = runner.invoke(app, ["linkedin", "score", str(profile), "--role", "Backend Engineer", "--job", str(job)])
    assert out.exit_code == 0, out.output
    assert "LinkedIn score" in out.output and "kubernetes" in out.output

    resume = tmp_path / "resume.json"
    resume.write_text(sample.model_dump_json(), encoding="utf-8")
    out = runner.invoke(app, ["linkedin", "draft", str(resume), "--role", "Backend Engineer"])
    assert out.exit_code == 0, out.output
    assert json.loads(out.output)["headline_candidates"]


def test_mcp_tools(tmp_path, sample):
    pytest.importorskip("mcp")
    from resume_kit import mcp_server

    report = mcp_server.score_linkedin(strong_profile().model_dump(), "Backend Engineer")
    assert report["score"] >= 90 and "section_scores" in report
    assert mcp_server.score_linkedin(sample.model_dump())["profile"]["experience"]
    draft = mcp_server.draft_linkedin_sections(sample.model_dump())
    assert draft["headline_candidates"] and draft["questions"]


# ---- career vault ------------------------------------------------------------------


def _vault(tmp_path):
    """A fictional vault: one role on both, one resume-only role, a verified and an unverified metric."""
    from resume_kit.career import Vault, add_fact, import_resume, init_vault

    root = init_vault(tmp_path / "career")
    v = Vault.load(root)
    import_resume(v, Resume.model_validate({
        "basics": {"name": "Ines Marlow", "label": "Platform Engineer", "summary": "I keep deploys boring."},
        "work": [
            {"name": "Glasswing Ltd", "position": "Platform Engineer", "startDate": "2022-04",
             "highlights": ["Cut deploy time from 40 to 9 minutes by caching Docker layers"]},
            {"name": "Owlbridge", "position": "Support Engineer", "startDate": "2019-02", "endDate": "2022-03",
             "highlights": ["Wrote the runbook used by 3 support teams"]},
        ],
        "education": [{"institution": "Harrowgate College", "studyType": "BSc", "area": "Physics"}],
        "skills": [{"name": "Infra", "keywords": ["Terraform", "Docker"]}],
    }), ref="cv.json")
    gw = next(e for e in v.entries if "glasswing" in e)
    ow = next(e for e in v.entries if "owlbridge" in e)
    add_fact(v, "Deploys per week?", "About 30", entry=gw, field="metrics",
             value={"value": 30, "unit": "deploys/week", "context": "deploy frequency", "verified": True})
    add_fact(v, "Cost saved?", "Maybe 20%", entry=gw, field="metrics",
             value={"value": 20, "unit": "%", "context": "cloud cost cut", "verified": False})
    add_fact(v, "Story?", "The pipeline rebuilt every image from scratch; I split base layers.", entry=gw, field="story")
    add_fact(v, "Show on LinkedIn?", "resume only", entry=ow, field="visibility", value="resume")
    v.save()
    return root


def test_profile_from_vault(tmp_path):
    p = profile_from_vault(_vault(tmp_path))
    assert p.source == "vault" and p.headline == "Platform Engineer"
    assert [e.company for e in p.experience] == ["Glasswing Ltd"]          # resume-only role left out
    assert "• Cut deploy time" in p.experience[0].description
    assert p.featured is None and p.open_to_work is None


def test_draft_from_vault_flags_unverified_metrics(tmp_path):
    d = draft_from_vault(_vault(tmp_path))
    assert [m["context"] for m in d.verified_metrics] == ["deploy frequency"]
    assert [m["context"] for m in d.unverified_metrics] == ["cloud cost cut"]
    assert d.hook_candidates[0].startswith("deploy frequency: 30 deploys/week")
    assert "20%" not in d.about_skeleton and not any("20%" in h for h in d.hook_candidates)
    assert any("cloud cost cut" in q and "unverified" in q for q in d.questions)
    assert any("split base layers" in s for s in d.stories.values())


def test_compare_vault_resume_vs_linkedin(tmp_path):
    root = _vault(tmp_path)
    issues = compare_vault(root)                     # vault resume-visible vs vault linkedin-visible
    msgs = [i.message for i in issues]
    assert any("missing on LinkedIn: Support Engineer at Owlbridge" in m for m in msgs)
    assert all(i.section == "consistency" and i.question for i in issues)

    li = profile_from_vault(root)                    # a LinkedIn profile with an extra, LinkedIn-only role
    li.experience.append(li.experience[0].model_copy(update={"company": "Quietfield", "title": "Volunteer Mentor"}))
    li.skills = [s for s in li.skills if s != "Terraform"]
    issues = compare_vault(root, li)
    msgs = " ".join(i.message for i in issues)
    assert "On LinkedIn but not on your resume: Volunteer Mentor at Quietfield" in msgs
    assert "Skills on your resume but not on LinkedIn: Terraform" in msgs
    assert "Glasswing" not in msgs                   # 'Glasswing Ltd' on both sides is the same company


def test_score_with_vault_adds_consistency(tmp_path):
    root = _vault(tmp_path)
    report = score_linkedin(profile_from_vault(root), "Platform Engineer", vault=root)
    assert "consistency" in report.section_scores and report.section_scores["consistency"] < 100
    assert any(i.section == "consistency" for i in report.issues)


def test_cli_linkedin_vault_and_import(tmp_path):
    root = _vault(tmp_path)
    runner = CliRunner()
    out = runner.invoke(app, ["linkedin", "score", "--vault", str(root), "--role", "Platform Engineer"])
    assert out.exit_code == 0, out.output
    assert "consistency" in out.output and "Owlbridge" in out.output

    out = runner.invoke(app, ["linkedin", "draft", "--vault", str(root)])
    assert out.exit_code == 0, out.output
    assert json.loads(out.output)["unverified_metrics"]

    pdf = tmp_path / "Profile.pdf"
    _make_linkedin_pdf(pdf)
    out = runner.invoke(app, ["linkedin", "score", str(pdf), "--vault", str(root), "--import-to-vault"])
    assert out.exit_code == 0, out.output
    assert "Imported into the vault: linkedin" in out.output
    assert "Conflicts were not applied" in out.output                # differing values reported, not written
    from resume_kit.career import Vault

    assert any("pellucid" in e for e in Vault.load(root).entries)   # the PDF's role was saved to the vault


def test_mcp_linkedin_vault(tmp_path):
    pytest.importorskip("mcp")
    from resume_kit import mcp_server

    root = str(_vault(tmp_path))
    report = mcp_server.score_linkedin(vault=root)
    assert report["profile"]["source"] == "vault" and "consistency" in report["section_scores"]
    draft = mcp_server.draft_linkedin_sections(vault=root)
    assert draft["verified_metrics"] and draft["unverified_metrics"]
