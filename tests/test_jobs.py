"""Job search tests. No network: sources get a fake fetch that serves fictional fixtures.
Set RESUME_KIT_LIVE=1 to also run one live smoke test against the real APIs."""

import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from resume_kit.cli import app
from resume_kit.jobs import (
    Job,
    JobSourceError,
    dedupe,
    html_to_text,
    load_jobs,
    rank_jobs,
    search_jobs,
)
from resume_kit.jobs import http as jobs_http
from resume_kit.jobs.arbeitnow import ArbeitnowSource
from resume_kit.jobs.greenhouse import GreenhouseSource
from resume_kit.jobs.lever import LeverSource
from resume_kit.jobs.remotive import RemotiveSource
from resume_kit.jobs.search import build_sources
from resume_kit.schema import Resume

FIX = Path(__file__).parent / "fixtures" / "jobs"
ROOT = Path(__file__).parent.parent


def _fixture(name):
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


class FakeFetch:
    """Serves a fixture by URL; records every call. Unknown Greenhouse/Lever boards are 404s."""

    def __init__(self):
        self.calls = []

    def __call__(self, url, params=None):
        self.calls.append((url, params))
        if "remotive.com" in url:
            return _fixture("remotive")
        if "arbeitnow.com" in url:
            return _fixture("arbeitnow")
        if url.endswith("/boards/acmewidgets/jobs"):
            return _fixture("greenhouse")
        if url.endswith("/postings/bluefinch"):
            return _fixture("lever")
        raise JobSourceError(f"HTTP 404 from {url}")


@pytest.fixture
def fetch():
    return FakeFetch()


@pytest.fixture
def sample():
    return Resume.model_validate_json((ROOT / "examples" / "sample_resume.json").read_text(encoding="utf-8"))


def test_html_to_text_plain_and_escaped():
    assert html_to_text("<p>Hi <b>there</b></p><ul><li>Go</li><li>SQL</li></ul>") == "Hi there\n\n- Go\n\n- SQL"
    assert html_to_text("&lt;p&gt;Airflow &amp;amp; Spark&lt;/p&gt;") == "Airflow & Spark"
    assert html_to_text("") == ""
    # Arbeitnow: an escaped body followed by a real footer tag
    assert html_to_text("&lt;p&gt;Go &amp;amp; SQL&lt;/p&gt;<p>Footer</p>") == "Go & SQL\n\nFooter"


def test_remotive(fetch):
    jobs = RemotiveSource(fetch).search("python", limit=5)
    assert [j.company for j in jobs] == ["Quokka Labs", "Lumen Pixel"]
    j = jobs[0]
    assert j.remote and j.source == "remotive" and j.posted == "2026-11-20"
    assert j.salary == "$90k - $110k" and "<" not in j.description and "Docker and AWS" in j.description
    assert fetch.calls[0][1]["search"] == "python"
    assert RemotiveSource(fetch).search("python", remote=False) == []
    assert [j.company for j in RemotiveSource(fetch).search("python", location="Portugal")] == ["Quokka Labs"]


def test_arbeitnow_filters_locally(fetch):
    src = ArbeitnowSource(fetch)
    assert [j.title for j in src.search("python")] == ["Python Developer (m/w/d)", "Backend Engineer (Python)"]
    assert [j.company for j in src.search("python", remote=True)] == ["Quokka Labs"]
    assert [j.location for j in src.search("", location="munich", remote=False)] == ["Munich"]
    # A job whose location is just "Remote" is open from anywhere, so it passes a location filter.
    assert [j.location for j in src.search("", location="munich")] == ["Remote", "Munich"]
    assert len(fetch.calls) == 4  # one page each: links.next is null


def test_greenhouse(fetch):
    jobs = GreenhouseSource(fetch, company="acmewidgets").search()
    data = jobs[0]
    assert data.remote and data.company == "Acme Widgets" and data.tags == ["Data"]
    assert "Airflow" in data.description and "&lt;" not in data.description
    assert jobs[1].company == "Acme Widgets" and not jobs[1].remote
    assert fetch.calls[0] == ("https://boards-api.greenhouse.io/v1/boards/acmewidgets/jobs", {"content": "true"})
    with pytest.raises(JobSourceError, match="no Greenhouse board named 'nope'"):
        GreenhouseSource(fetch, company="nope").search()
    with pytest.raises(ValueError):
        GreenhouseSource(fetch)


def test_lever(fetch):
    jobs = LeverSource(fetch, company="bluefinch").search()
    p = jobs[0]
    assert p.title == "Platform Engineer" and not p.remote and p.location == "Lisbon, Portugal"
    assert p.salary == "EUR 60,000-75,000 per year salary"
    assert "What you bring" in p.description and "AWS" in p.description
    assert jobs[1].remote and jobs[1].posted == "2025-11-23"
    LeverSource(fetch, company="eu:bluefinch").search()
    assert fetch.calls[-1][0] == "https://api.eu.lever.co/v0/postings/bluefinch"


def test_search_dedupes_and_reports_failures(fetch):
    res = search_jobs("python", fetch=fetch)
    titles = [(j.title, j.source) for j in res.jobs]
    # Quokka Labs is on Remotive and Arbeitnow: kept once, from the first source.
    assert titles.count(("Backend Engineer (Python)", "remotive")) == 1
    assert ("Backend Engineer (Python)", "arbeitnow") not in titles
    # Sources are interleaved, so a small limit still shows both.
    assert {j.source for j in search_jobs("python", limit=2, fetch=fetch).jobs} == {"remotive", "arbeitnow"}
    res = search_jobs("", companies=["acmewidgets", "lever:bluefinch", "ghost"], fetch=fetch)
    assert {j.source for j in res.jobs} == {"greenhouse", "lever"}
    assert any("ghost" in w for w in res.warnings)


def test_dedupe_normalises():
    a = Job(title="Data Engineer (m/w/d)", company="Kiwi Data GmbH", source="arbeitnow")
    b = Job(title="data  engineer", company="Kiwi Data", source="remotive")
    assert dedupe([a, b]) == [a]


def test_build_sources_rules(fetch):
    assert [s.name for s in build_sources(fetch=fetch)] == ["remotive", "arbeitnow"]
    srcs = build_sources(["greenhouse", "lever"], ["greenhouse:acmewidgets", "bluefinch"], fetch)
    assert [(s.name, s.company) for s in srcs] == [("greenhouse", "acmewidgets"), ("greenhouse", "bluefinch"),
                                                   ("lever", "bluefinch")]
    with pytest.raises(ValueError):
        build_sources(["monster"])
    with pytest.raises(ValueError):
        build_sources(["lever"])


def test_rank_jobs(fetch, sample):
    jobs = search_jobs("", companies=["acmewidgets", "lever:bluefinch"], fetch=fetch).jobs
    jobs += search_jobs("python", fetch=fetch).jobs
    ranked = rank_jobs(sample, jobs, title="Backend Engineer")
    assert ranked[0].score >= ranked[-1].score
    top = next(r for r in ranked if r.job.title == "Backend Engineer (Python)")
    assert any("title shares backend" in r for r in top.reasons)
    assert top.matched and top.reasons[0].startswith("resume covers")
    assert all(r.job.remote for r in rank_jobs(sample, jobs, remote=True))
    # Toronto office + remote jobs open to anyone ("Worldwide", "Anywhere")
    assert {r.job.company for r in rank_jobs(sample, jobs, location="toronto")} == {"Acme Widgets", "Quokka Labs", "Bluefinch"}
    assert len(rank_jobs(sample, jobs, top=2)) == 2


def test_load_jobs_accepts_every_shape(fetch, sample):
    res = search_jobs("python", fetch=fetch)
    ranked = rank_jobs(sample, res.jobs)
    assert load_jobs(res.model_dump()) == res.jobs
    assert load_jobs([r.model_dump() for r in ranked])[0] == ranked[0].job


def test_get_json_sends_generic_user_agent_and_timeout(monkeypatch):
    seen = {}

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"ok": true}'

    def fake_urlopen(req, timeout):
        seen.update(url=req.full_url, ua=req.get_header("User-agent"), timeout=timeout)
        return Resp()

    monkeypatch.setattr(jobs_http, "urlopen", fake_urlopen)
    monkeypatch.setattr(jobs_http, "_wait_for_host", lambda host: None)
    assert jobs_http.get_json("https://example.test/api", {"q": "go", "empty": ""}) == {"ok": True}
    assert seen["url"] == "https://example.test/api?q=go"
    assert seen["ua"].startswith("resume-kit/") and "@" not in seen["ua"]
    assert seen["timeout"] == jobs_http.TIMEOUT


def test_rate_limit_waits_per_host(monkeypatch):
    now = [100.0]
    slept = []
    monkeypatch.setattr(jobs_http, "_last_request", {})
    clock = lambda: now[0]  # noqa: E731
    sleep = slept.append
    jobs_http._wait_for_host("remotive.com", clock, sleep)
    now[0] += 5
    jobs_http._wait_for_host("remotive.com", clock, sleep)
    jobs_http._wait_for_host("api.lever.co", clock, sleep)
    assert slept == [25.0]


def test_cli_jobs_search_rank_save(tmp_path, monkeypatch, fetch):
    import resume_kit.jobs.base as base

    monkeypatch.setattr(base.http, "get_json", fetch)
    runner = CliRunner()
    jobs_file = tmp_path / "jobs.json"
    r = runner.invoke(app, ["jobs", "search", "python", "--remote", "--json", str(jobs_file)])
    assert r.exit_code == 0, r.output
    assert "Quokka Labs" in r.output and jobs_file.exists()
    r = runner.invoke(app, ["jobs", "rank", str(ROOT / "examples" / "sample_resume.json"), str(jobs_file)])
    assert r.exit_code == 0, r.output
    assert "resume covers" in r.output
    out = tmp_path / "job.txt"
    r = runner.invoke(app, ["jobs", "save", str(jobs_file), "0", "-o", str(out)])
    assert r.exit_code == 0, r.output
    text = out.read_text(encoding="utf-8")
    assert text.startswith("Backend Engineer (Python)") and "Source: remotive https://remotive.com" in text
    r = runner.invoke(app, ["match", str(ROOT / "examples" / "sample_resume.json"), str(out)])
    assert r.exit_code == 0 and "Match:" in r.output
    r = runner.invoke(app, ["jobs", "search", "--source", "lever"])
    assert r.exit_code != 0


def test_mcp_tools(monkeypatch, fetch):
    pytest.importorskip("mcp")
    import resume_kit.jobs.base as base
    from resume_kit import mcp_server

    monkeypatch.setattr(base.http, "get_json", fetch)
    res = mcp_server.search_jobs("python")
    assert res["jobs"] and res["warnings"] == []
    ranked = mcp_server.rank_jobs(str(ROOT / "examples" / "sample_resume.json"), res, top=1)
    assert len(ranked) == 1 and ranked[0]["reasons"]


@pytest.mark.skipif(os.environ.get("RESUME_KIT_LIVE") != "1", reason="live API test: set RESUME_KIT_LIVE=1")
def test_live_smoke():
    res = search_jobs("python", sources=["remotive", "arbeitnow"], limit=5)
    assert res.jobs or res.warnings
    for j in res.jobs:
        assert j.title and j.url.startswith("http") and "<p>" not in j.description


def test_rank_reports_required_keywords(fetch, sample):
    long_ad = (FIX / "long_ad_en.txt").read_text(encoding="utf-8")
    ad = Job(id="x:1", title="Backend Engineer, Payments Platform", company="Brightwave", description=long_ad)
    [r] = rank_jobs(sample, [ad])
    assert r.required_pct is not None and "kubernetes" in r.missing_required
    assert any(x.startswith("required: ") and "missing" in x for x in r.reasons)
    assert "brightwave" not in r.missing


def test_cli_jobs_rank_with_vault(tmp_path, monkeypatch, fetch, sample):
    import resume_kit.jobs.base as base
    from resume_kit.career import Vault, import_resume, init_vault

    monkeypatch.setattr(base.http, "get_json", fetch)
    root = init_vault(tmp_path / "career")
    v = Vault.load(root)
    import_resume(v, sample, ref="sample.json")
    v.save()
    jobs_file = tmp_path / "jobs.json"
    runner = CliRunner()
    assert runner.invoke(app, ["jobs", "search", "python", "--json", str(jobs_file)]).exit_code == 0
    r = runner.invoke(app, ["jobs", "rank", str(jobs_file), "--vault", str(root), "--title", "Backend Engineer"])
    assert r.exit_code == 0, r.output
    assert "title shares backend with 'Backend Engineer'" in r.output
    r = runner.invoke(app, ["jobs", "rank", str(jobs_file)])
    assert r.exit_code != 0
