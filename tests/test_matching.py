"""Keyword extraction on long, fictional job ads: section weights and noise removal."""

from pathlib import Path

import pytest

from resume_kit.matching import analyze_job, extract_keywords, match_job
from resume_kit.schema import Basics, Resume, Skill, Work

FIX = Path(__file__).parent / "fixtures" / "jobs"

# What the old extractor (KNOWN_TERMS + every mid-sentence capitalised word, top 40) returned:
# 40 terms each, about half of them company, product, place and benefits words.
NOISE_BEFORE_EN = {"brightwave", "dublin", "bakers", "ireland", "spain", "canada", "mission", "loaf",
                   "counts", "studio", "owners", "managers", "banks", "monday", "office", "lisbon",
                   "hub", "europe"}
NOISE_BEFORE_PT = {"padaria", "curitiba", "pessoas", "desenvolvedora", "pleno", "padarias", "brasil",
                   "tecnologia", "pequeno", "gptw", "requisitos", "diferenciais", "plano", "unimed",
                   "gympass", "remoto", "paulo", "diversidade", "pcd", "sexual"}


def _ad(name: str) -> str:
    return (FIX / f"{name}.txt").read_text(encoding="utf-8")


def test_long_english_ad_drops_noise_and_splits_required():
    kws = analyze_job(_ad("long_ad_en"))
    terms = [k.term for k in kws]
    assert len(terms) <= 16
    assert not NOISE_BEFORE_EN & set(terms)
    kind = {k.term: k.kind for k in kws}
    for t in ["python", "go", "postgresql", "redis", "docker", "kubernetes", "aws", "ci/cd", "github actions"]:
        assert kind[t] == "required", t
    assert kind["kafka"] == kind["terraform"] == "nice"
    # Requirements come first and weigh more than nice-to-haves.
    w = {k.term: k.weight for k in kws}
    assert terms[0] in {"python", "go"} and w["python"] > w["kafka"]
    assert "github" not in terms  # only ever part of "GitHub Actions"


def test_long_portuguese_ad_drops_noise_and_splits_required():
    kws = analyze_job(_ad("long_ad_pt"))
    terms = [k.term for k in kws]
    assert not NOISE_BEFORE_PT & set(terms)
    kind = {k.term: k.kind for k in kws}
    assert {t for t, k in kind.items() if k == "required"} >= {"php", "laravel", "mysql", "postgresql", "docker", "git"}
    assert {t for t, k in kind.items() if k == "nice"} == {"redis", "vue.js", "aws"}
    assert kind["scrum"] == "other"  # in "O que você vai fazer"


def test_inline_labels_and_company_param():
    jd = ("Platform Engineer\n\nRequirements:\n- Python and Postgres\n- Nice to have: Kafka, Zephyr\n\n"
          "The role\nYou will join Quokka Labs. Quokka Labs runs Zephyr and Nimbus in production.")
    kws = {k.term: k for k in analyze_job(jd, company="Quokka Labs")}
    assert kws["kafka"].kind == "nice" and kws["python"].kind == "required"
    assert "quokka" not in kws and "labs" not in kws
    assert kws["zephyr"].kind == "other"  # nice-to-have line + the role text: the stronger section wins
    assert "nimbus" not in kws  # said once, outside any list: not enough evidence


def test_unstructured_ad_still_finds_tools():
    # No headings at all: capitalised words mid-sentence still count, at a lower weight than known terms.
    kws = {k.term: k for k in analyze_job("We use Elixir and Phoenix with PostgreSQL on Fly.")}
    assert {"elixir", "phoenix", "postgresql"} <= set(kws)
    assert kws["postgresql"].weight > kws["elixir"].weight


def test_weighted_match_separates_good_and_poor_fit():
    good = Resume(basics=Basics(label="Backend Engineer"),
                  work=[Work(position="Backend Engineer", highlights=[
                      "Built Python and Go services on PostgreSQL and Redis, shipped with Docker on Kubernetes (AWS).",
                      "Designed REST APIs and microservices; CI/CD with GitHub Actions."])])
    poor = Resume(basics=Basics(label="Product Designer"),
                  skills=[Skill(name="Design", keywords=["Figma", "Kafka", "Terraform", "Fintech"])])
    ad = _ad("long_ad_en")
    g, p = match_job(good, ad, company="Brightwave"), match_job(poor, ad, company="Brightwave")
    assert g.match_pct >= 80 and g.required_pct == 100.0 and g.missing_required == []
    # The poor fit covers every nice-to-have: plain % looks fine-ish, weighted % shows the gap.
    assert p.match_pct < p.plain_pct and p.match_pct < 20
    assert set(p.missing_required) >= {"python", "postgresql"}
    assert g.match_pct - p.match_pct >= 60


def test_extract_keywords_keeps_signature():
    assert extract_keywords(_ad("long_ad_en"), top_n=3) == [k.term for k in analyze_job(_ad("long_ad_en"))][:3]
    assert extract_keywords("Requirements: Elm", extra_terms=["Elm"]) == ["elm"]


@pytest.mark.parametrize("name", ["long_ad_en", "long_ad_pt"])
def test_no_heading_word_becomes_a_keyword(name):
    terms = set(extract_keywords(_ad(name)))
    assert not terms & {"requirements", "benefits", "requisitos", "diferenciais", "beneficios", "about"}
