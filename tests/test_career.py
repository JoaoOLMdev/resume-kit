"""Career vault tests. All data is fictional."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from resume_kit.career import (
    Vault,
    add_fact,
    find_gaps,
    import_linkedin,
    import_resume,
    init_vault,
    resolve_vault_path,
    to_linkedin_sections,
    to_resume,
)
from resume_kit.career.export import role_terms
from resume_kit.career.gaps import similar_questions
from resume_kit.career.models import Experience, Highlight, ProfileVariant, Project
from resume_kit.parsers.base import ParseResult
from resume_kit.schema import Basics, Education, Resume, Skill, Work


def _resume() -> Resume:
    return Resume(
        basics=Basics(name="Dana Example", label="Backend Engineer", email="dana@example.com"),
        work=[
            Work(name="Northwind Ltd", position="Backend Engineer", startDate="2021-03", endDate="",
                 highlights=["Cut checkout latency 40% by caching price lookups in Redis"]),
            Work(name="Fabrikam", position="Junior Developer", startDate="2018-01", endDate="2021-02",
                 highlights=["Built the invoice export used by 300 clients"]),
        ],
        education=[Education(institution="Example State University", studyType="BSc",
                             area="Computer Science", endDate="2017")],
        skills=[Skill(name="Backend", keywords=["Python", "Redis"])],
    )


def _linkedin() -> ParseResult:
    r = Resume(
        basics=Basics(name="Dana Example", label="Senior Backend Engineer at Northwind"),
        work=[
            Work(name="Northwind", position="Backend Engineer", startDate="2021-03-01", location="Lisbon",
                 highlights=["Mentored two interns"]),
            Work(name="Contoso Labs", position="Volunteer Developer", startDate="2016-05", endDate="2017-06"),
        ],
        skills=[Skill(name="Go")],
    )
    return ParseResult(source="linkedin_zip", raw_text="", resume=r)


@pytest.fixture
def vault(tmp_path) -> Vault:
    init_vault(tmp_path / "career")
    return Vault.load(tmp_path / "career")


def test_init_creates_layout(tmp_path):
    root = init_vault(tmp_path / "v")
    for name in ("profile.md", "skills.md", "README.md", "experience/_template.md", "qa/_template.md"):
        assert (root / name).exists(), name
    v = Vault.load(root)
    assert v.entries == {}  # templates are ignored
    assert init_vault(root) == root  # idempotent


def test_vault_path_env_checkout_and_repo_guard(tmp_path, monkeypatch):
    monkeypatch.setenv("RESUME_KIT_HOME", str(tmp_path / "home"))
    assert resolve_vault_path() == tmp_path / "home" / "career"
    repo_root = Path(__file__).resolve().parents[1]
    monkeypatch.delenv("RESUME_KIT_HOME")
    monkeypatch.chdir(repo_root / "tests")
    assert resolve_vault_path() == repo_root / "career"  # inside a checkout: <repo>/career (git-ignored)
    assert resolve_vault_path(repo_root / "career") == repo_root / "career"
    with pytest.raises(ValueError, match="inside the resume-kit repository"):
        resolve_vault_path(repo_root / "output" / "career")
    monkeypatch.chdir(tmp_path)
    assert resolve_vault_path() == Path.home() / ".resume-kit" / "career"


def test_round_trip_keeps_user_text(vault):
    f = vault.root / "experience" / "2020-01-acme-dev.md"
    text = ("---\r\ncompany: Acme   # my note\r\ntitle: Dev\r\nstart: 2020-01-15\r\n---\r\n"
            "## Problem\r\n\r\nLegacy   build took *forever*.\r\n\r\n  - odd   spacing kept\r\n")
    f.write_bytes(text.encode())
    v = Vault.load(vault.root)
    e = v.get("experience/2020-01-acme-dev")
    assert isinstance(e, Experience) and e.start == "2020-01-15" and e.company == "Acme"
    assert v.save() == []
    assert f.read_bytes().decode() == text  # unchanged entry: byte for byte, comment and CRLF included

    e.tech.append("Bazel")
    v.save()
    new = f.read_bytes().decode()
    assert new.endswith("## Problem\r\n\r\nLegacy   build took *forever*.\r\n\r\n  - odd   spacing kept\r\n")
    assert "Bazel" in new and Vault.load(vault.root).get(e.id).tech == ["Bazel"]


def test_import_resume_then_linkedin_merges_and_reports_conflicts(vault):
    r1 = import_resume(vault, _resume(), ref="cv.json")
    assert len([a for a in r1.added if a.startswith("experience/")]) == 2
    assert "experience/2021-03-northwind-ltd-backend-engineer" in r1.added
    assert not r1.conflicts
    vault.save()

    v = Vault.load(vault.root)
    r2 = import_linkedin(v, _linkedin(), ref="export.zip")
    nw = v.get("experience/2021-03-northwind-ltd-backend-engineer")
    assert isinstance(nw, Experience)
    # same company (suffix ignored) + overlapping dates -> merged, empty location filled, bullet added
    assert nw.location == "Lisbon" and nw.current
    assert [h.text for h in nw.highlights] == ["Cut checkout latency 40% by caching price lookups in Redis",
                                               "Mentored two interns"]
    assert {s.kind for s in nw.sources} == {"resume", "linkedin"}
    assert nw.start == "2021-03"  # same date at another precision is not a conflict
    # the headline differs: reported, not overwritten
    assert v.profile.headline == "Backend Engineer"
    assert [(c.entry, c.field) for c in r2.conflicts] == [("profile", "headline")]
    assert any(a.startswith("experience/2016-05-contoso") for a in r2.added)
    assert v.skills.find("go") and v.skills.find("Python").category == "Backend"
    v.save()

    # importing the same file again changes nothing
    v2 = Vault.load(vault.root)
    r3 = import_linkedin(v2, _linkedin(), ref="export.zip")
    assert not r3.added and not r3.updated and v2.save() == []


def test_export_resume_and_linkedin(vault):
    import_resume(vault, _resume(), ref="cv.json")
    nw = vault.get("experience/2021-03-northwind-ltd-backend-engineer")
    add_fact(vault, "Which bullet shows leadership?", "Led the on-call rotation for 6 engineers",
             entry=nw.id, field="highlights",
             value={"text": "Led the on-call rotation for 6 engineers", "tags": ["leadership"]})
    add_fact(vault, "Infra bullet?", "Moved CI to self-hosted runners", entry=nw.id, field="highlights",
             value={"text": "Moved CI to self-hosted runners", "tags": ["infra"]})
    fab = vault.get("experience/2018-01-fabrikam-junior-developer")
    fab.visibility = "linkedin"

    r = to_resume(vault, target_role="Engineering Lead", tags=["leadership"])
    assert r.basics.label == "Engineering Lead"
    assert [w.name for w in r.work] == ["Northwind Ltd"]  # linkedin-only entry left out
    assert r.work[0].highlights[0].startswith("Led the on-call")  # tagged bullet first
    assert all("CI" not in h for h in r.work[0].highlights)  # other tag dropped
    assert r.skills[0].name == "Backend" and r.skills[0].keywords == ["Python", "Redis"]
    Resume.model_validate(r.model_dump())

    li = to_linkedin_sections(vault)
    assert [x["company"] for x in li["experience"]] == ["Northwind Ltd", "Fabrikam"]
    assert "• Moved CI" in li["experience"][0]["description"]


def test_add_fact_saves_answer_and_metric(vault):
    import_resume(vault, _resume(), ref="cv.json")
    eid = "experience/2021-03-northwind-ltd-backend-engineer"
    gaps_before = {(g.entry, g.kind) for g in find_gaps(vault)}
    assert (eid, "metrics") in gaps_before and (eid, "employment_type") in gaps_before

    res = add_fact(vault, "How much faster was checkout?", "About 40% at p95", entry=eid, field="metrics",
                   value=json.dumps({"value": 40, "unit": "%", "context": "p95 checkout latency", "verified": True}))
    add_fact(vault, "Employment type?", "contract", entry=eid, field="employment_type")
    add_fact(vault, "Hardest problem?", "Prices were recomputed on every request; cached them per region.",
             entry=eid, field="story")
    add_fact(vault, "Where did you use Python?", "Northwind", entry="skills",
             value={"name": "Python", "years": 4, "evidence": [eid]})
    vault.save()

    v = Vault.load(vault.root)
    e = v.get(eid)
    assert e.metrics[0].value == 40 and e.metrics[0].verified and e.employment_type == "contract"
    assert "cached them per region" in e.body
    assert v.get(res["answer_id"]).question == "How much faster was checkout?"
    assert v.skills.find("python").evidence == [eid]
    gaps_after = {(g.entry, g.kind) for g in find_gaps(v)}
    for kind in ("metrics", "employment_type", "story", "unverified_metrics"):
        assert (eid, kind) not in gaps_after
    assert ("skills", "skill_evidence") in gaps_after  # Redis still has none
    assert (eid, "only_resume") in gaps_after

    with pytest.raises(ValueError):
        add_fact(v, "q", "a", entry=eid, field="not_a_field")
    with pytest.raises(KeyError):
        add_fact(v, "q", "a", entry="experience/missing")


def test_cli(tmp_path):
    from resume_kit.cli import app

    runner = CliRunner()
    vdir = str(tmp_path / "vault")
    cv = tmp_path / "cv.json"
    cv.write_text(_resume().model_dump_json(), encoding="utf-8")
    assert runner.invoke(app, ["career", "init", "--vault", vdir]).exit_code == 0
    res = runner.invoke(app, ["career", "import", str(cv), "--vault", vdir])
    assert res.exit_code == 0 and "added" in res.output
    res = runner.invoke(app, ["career", "add-answer", "-q", "Type?", "-a", "full-time", "--vault", vdir,
                              "--entry", "experience/2018-01-fabrikam-junior-developer",
                              "--field", "employment_type"])
    assert res.exit_code == 0, res.output
    res = runner.invoke(app, ["career", "gaps", "--vault", vdir, "--json"])
    assert res.exit_code == 0 and json.loads(res.output)
    out = tmp_path / "resume.json"
    res = runner.invoke(app, ["career", "export", "--vault", vdir, "--role", "Backend Engineer", "--out", str(out)])
    assert res.exit_code == 0
    assert Resume.model_validate_json(out.read_text(encoding="utf-8")).work[0].name == "Northwind Ltd"
    assert runner.invoke(app, ["career", "show", "--vault", vdir]).exit_code == 0


def test_loose_qa_matching(vault):
    import_resume(vault, _resume(), ref="cv.json")
    eid = "experience/2018-01-fabrikam-junior-developer"
    kinds = lambda: {g.kind for g in find_gaps(vault) if g.entry == eid}  # noqa: E731
    assert {"metrics", "story", "employment_type"} <= kinds()

    # same entry + field: answered, whatever the wording
    add_fact(vault, "Numbers?", "300 clients", entry=eid, field="metrics", value={"value": 300, "unit": "clients"})
    assert "metrics" not in kinds() and "unverified_metrics" not in kinds()
    # no field recorded: a reworded question still counts (accents, punctuation, word order)
    add_fact(vault, "Qual foi o problema mais difícil que você resolveu, e o resultado?", "...", entry=eid)
    assert "story" in kinds()  # different language: not similar enough
    add_fact(vault, "hardest problem you solved as Junior Developer at Fabrikam - approach & result", "...",
             entry=eid)
    assert "story" not in kinds()
    # a recorded field that differs is not overridden by similar wording
    add_fact(vault, "Was Junior Developer at Fabrikam full-time, part-time, contract, freelance or an internship?",
             "Remote", entry=eid, field="location")
    assert "employment_type" in kinds()
    # skills: the answer records skills.<name>
    add_fact(vault, "Python where?", "Northwind", entry="skills", value={"name": "Python", "evidence": [eid]})
    assert not any(g.field == "skills.Python" for g in find_gaps(vault))
    # gap fields can be passed straight back to add_fact
    add_fact(vault, "Redis where?", "At Northwind", entry="skills", field="skills.Redis",
             value="experience/2021-03-northwind-ltd-backend-engineer")
    assert vault.skills.find("redis").evidence == ["experience/2021-03-northwind-ltd-backend-engineer"]
    add_fact(vault, "Dates?", "Jan 2018 to Feb 2021", entry=eid, field="dates",
             value={"start": "2018-01", "end": "2021-02"})
    assert "dates" not in kinds()

    assert similar_questions("When did you start and leave Acme (month/year)?",
                             "When did you start at Acme, and when did you leave?")
    assert not similar_questions("Where did you use Python?", "Where did you use Redis?")


def test_target_role_selects_and_orders(vault):
    import_resume(vault, _resume(), ref="cv.json")
    nw = vault.get("experience/2021-03-northwind-ltd-backend-engineer")
    nw.highlights = [Highlight(text="Redesigned the onboarding screens in React", tags=["frontend"]),
                     Highlight(text="Wrote the team's incident runbook"),
                     Highlight(text="Split the billing monolith into three services behind a REST API",
                               tags=["backend"]),
                     Highlight(text="Moved nightly reports to SQL views")]
    vault.add(Project(name="Pixel Garden", description="React component gallery", tech=["react"],
                      tags=["frontend"]), "pixel-garden")
    vault.add(Project(name="Queue Lens", description="Kafka lag dashboard", tech=["python", "kafka"]),
              "queue-lens")

    assert {"backend", "api", "sql"} <= role_terms("Senior Backend Engineer")
    assert {"data", "sql"} <= role_terms("Engenheiro de Dados")

    r = to_resume(vault, target_role="Senior Backend Engineer")
    bullets = r.work[0].highlights
    assert bullets[0].startswith("Split the billing monolith")  # tagged + text match first
    assert bullets[1].startswith("Moved nightly reports to SQL")  # text match next
    assert all("React" not in b for b in bullets)  # tagged for another target: left out
    assert "Wrote the team's incident runbook" in bullets  # untagged: kept
    assert [p.name for p in r.projects] == ["Queue Lens"]
    assert r.basics.label == "Senior Backend Engineer"

    # explicit tags win the selection; the role still orders
    r = to_resume(vault, target_role="Senior Backend Engineer", tags=["frontend"])
    assert all("Split the billing" not in b for b in r.work[0].highlights)  # tagged backend: filtered out
    assert r.work[0].highlights[0].startswith("Redesigned")
    assert next(p.name for p in r.projects) == "Pixel Garden"
    # a role whose terms match no tag in the vault filters nothing
    r = to_resume(vault, target_role="Product Designer")
    assert len(r.work[0].highlights) == 4


def test_profile_variant_overrides_headline_summary_and_skills(vault):
    import_resume(vault, _resume(), ref="cv.json")
    p = vault.profile
    p.headline, p.summary = "Backend Engineer", "General summary."
    p.variants = {"Go": ProfileVariant(headline="Go Backend Engineer", summary="Go summary.",
                                       skills={"Backend": ["Go", "gRPC"], "Data": ["PostgreSQL"]}),
                  "data": ProfileVariant(summary="Data summary.")}
    vault.save()
    reloaded = Vault.load(vault.root)
    assert "variants:" in (vault.root / "profile.md").read_text(encoding="utf-8")
    assert reloaded.profile.variants["Go"].skills["Backend"] == ["Go", "gRPC"]

    r = to_resume(reloaded, tags=["go"])  # tag match is case-insensitive
    assert (r.basics.label, r.basics.summary) == ("Go Backend Engineer", "Go summary.")
    assert [(s.name, s.keywords) for s in r.skills] == [("Backend", ["Go", "gRPC"]), ("Data", ["PostgreSQL"])]
    # empty variant fields fall back; an explicit role wins over the profile headline only
    r = to_resume(reloaded, target_role="Data Engineer", tags=["data"])
    assert (r.basics.label, r.basics.summary) == ("Data Engineer", "Data summary.")
    assert r.skills[0].keywords == ["Python", "Redis"]  # no variant skills: skills.md
    # a role that implies a variant's tag picks it; no tag or other tags: the general profile
    assert to_resume(reloaded, target_role="Go Developer").basics.summary == "Go summary."
    assert to_resume(reloaded, tags=["general"]).basics.summary == "General summary."
    assert to_resume(reloaded).basics.label == "Backend Engineer"


def test_profile_without_variants_writes_no_key(vault):
    vault.profile.summary = "Changed."
    vault.save()
    assert "variants" not in (vault.root / "profile.md").read_text(encoding="utf-8")


def _git_env(monkeypatch):
    for k, v in (("GIT_AUTHOR_NAME", "Test"), ("GIT_AUTHOR_EMAIL", "test@example.com"),
                 ("GIT_COMMITTER_NAME", "Test"), ("GIT_COMMITTER_EMAIL", "test@example.com")):
        monkeypatch.setenv(k, v)


def test_sync_with_local_bare_remote(tmp_path, monkeypatch):
    import shutil
    import subprocess

    from resume_kit.career.sync import GitError, init_git, sync

    if shutil.which("git") is None:
        pytest.skip("git not installed")
    _git_env(monkeypatch)
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(remote), "symbolic-ref", "HEAD", "refs/heads/main"], check=True)
    a = init_vault(tmp_path / "a")
    with pytest.raises(GitError, match="not a git repo"):
        sync(a)
    info = init_git(a, str(remote))
    assert info["created"] and (a / ".gitattributes").exists()
    r = sync(a, "first")
    assert r["committed"] and r["pushed"] and not r["pulled"]
    assert sync(a)["committed"] is False  # nothing changed

    # a second machine clones, edits and pushes; the first one pulls it back
    b = tmp_path / "b"
    subprocess.run(["git", "clone", str(remote), str(b)], check=True, capture_output=True)
    vb = Vault.load(b)
    vb.profile.headline = "Platform Engineer"
    vb.save()
    assert sync(b)["pushed"]
    va = Vault.load(a)
    add_fact(va, "Target role?", "Platform engineering")  # a new qa/ file: no overlap with B's edit
    va.save()
    r = sync(a)
    assert r["committed"] and r["pulled"] and r["pushed"]
    assert Vault.load(a).profile.headline == "Platform Engineer"

    # conflicting edits: sync stops, aborts the rebase and pushes nothing
    for root, value in ((b, "From B"), (a, "From A")):
        v = Vault.load(root)
        v.profile.summary = value
        v.save()
    sync(b)
    with pytest.raises(GitError, match="conflict"):
        sync(a)
    assert not (a / ".git" / "rebase-merge").exists()
    assert Vault.load(a).profile.summary == "From A"
