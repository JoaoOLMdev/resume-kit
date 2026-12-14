# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**resume-kit**: an agent-agnostic toolkit to parse, score and improve resumes and LinkedIn profiles.
Public repo: https://github.com/JoaoOLMdev/resume-kit

The core design decision: **the package never calls an LLM.** It does the deterministic work AI is bad
at (parsing files, a strict schema, consistent scoring, keyword matching, rendering). The user's own
agent does the reasoning and writing, over MCP, the CLI, or the Python API. Keep it that way: no API
keys, no model calls in `src/`.
The package makes HTTP requests only in `jobs/`, only to the public no-key job APIs listed there
(Remotive, Arbeitnow, Greenhouse/Lever boards), and sends only search words, never a resume. No scraping.

## Commands

Windows dev machine; the venv is `.venv/` (use `.venv/Scripts/...`, or `.venv/bin/...` elsewhere).

```bash
python -m venv .venv && .venv/Scripts/python -m pip install -e ".[mcp,dev]"   # setup
.venv/Scripts/python -m pytest -q                                            # all tests
.venv/Scripts/python -m pytest -q tests/test_core.py::test_linkedin_pdf      # one test
.venv/Scripts/ruff check src tests            # lint (add --fix); project rules in pyproject.toml
.venv/Scripts/resume-kit score examples/sample_resume.json
.venv/Scripts/resume-kit render examples/sample_resume.json   # publishes to output/<name>/
.venv/Scripts/resume-kit render tailored.json --variant laravel   # tailored copy, keeps the general one
.venv/Scripts/resume-kit match resume.json job.txt
.venv/Scripts/resume-kit compare before.json after.json       # score deltas + numbers lost in a rewrite
.venv/Scripts/resume-kit render resume.json --template modern # second ATS-safe template
.venv/Scripts/resume-kit linkedin score Profile.pdf --role "Data Engineer" --job job.txt
.venv/Scripts/resume-kit linkedin draft resume.json          # LinkedIn section drafts from a resume
.venv/Scripts/resume-kit linkedin score Profile.pdf --use-vault --import-to-vault   # + resume-vs-LinkedIn diff, merge
.venv/Scripts/resume-kit linkedin draft --vault DIR          # drafts from the vault (no PATH = vault)
.venv/Scripts/resume-kit-mcp                                  # MCP server (stdio)
.venv/Scripts/resume-kit career init [--git --remote URL]|import <file>|show|gaps|export|add-answer|sync   # vault
```

Set `PYTHONIOENCODING=utf-8` when running the CLI in Git Bash, or Portuguese text prints garbled.

## Architecture

```
src/resume_kit/
  schema.py        Pydantic Resume model (JSON Resume based). Everything else speaks this type.
  parsers/         parse_file() dispatches by extension and content -> ParseResult
  scoring/         rules.py (checks + score), wordlists.py (multilingual word lists)
  scoring/ats.py   ATS-alignment checks (title/date form, skills evidence, prose bullets, page budget)
  scoring/compare.py  before/after diff: category deltas, numbers lost/added
  matching.py      job description -> keywords -> matched/missing
  render.py        HTML/Markdown/PDF, localization, publish() to output/
  career/          career vault: models, store (Markdown+YAML I/O), importer, export (+add_fact), gaps, sync, cli
  templates/       Jinja2 HTML templates (classic, modern)
  prompts/         markdown workflows the agent follows (shipped as package data)
  linkedin/        LinkedIn optimizer: model.py (profile + mapping), scoring.py, draft.py
  mcp_server.py    MCP tools + prompts wrapping the above
  cli.py           Typer CLI wrapping the above
  jobs/            job search: one file per source (JobSource), http.py (the only network code), search.py
skills/resume-coach/       Claude skill: interviews the user while analysing (SKILL.md + question bank)
agents/resume-reviewer.md  Claude subagent: critical depth/"AI slop" review, returns questions
output/                    final resumes per person (git-ignored except README)
```

### Data flow
`parse_file` -> `ParseResult{raw_text, sections, resume|None, warnings}`. Only **LinkedIn exports**
come back with a structured `resume`; for any other PDF/DOCX `resume` is `None` *by design*: the agent
fills the schema from `raw_text` and calls `validate_resume`. Then `score_resume` -> the agent rewrites
-> `check_bullets` verifies the rewrites -> `match_job` -> `render`/`publish`.

### Parsers
- `parsers/linkedin_pdf.py` classifies lines by **font size and x-position**, not line order. LinkedIn's
  layout: sidebar at x≈22 (headings 13pt), main column at x≈224 (name 26 > section 15.8 > company 12 >
  title 11.5 > body 10.5; grey = location). Sizes are compared *relative to the body size*, so small
  layout changes don't break it. Multi-role companies have a duration line ("3 anos 1 mês") that
  must be skipped. Detection (`is_linkedin_pdf`) runs on sorted text, and the footer "Page 1 of N" isn't
  on its own line there.
- `parsers/linkedin_zip.py` reads the data-export CSVs. Its `to_iso_date` handles en/pt/es/fr month names
  and is reused by the PDF parser.
- `parsers/base.py:split_sections` recognises headings through `SECTION_ALIASES` (en/pt/es). Add
  aliases there when a real resume's headings aren't detected.

### Scoring (`scoring/rules.py`)
Issues have a `severity` (high 10 / medium 4 / low 1 penalty) and a `category`. Category scores are
weighted (bullets 3, experience 2, style 2, others 1); the bullets penalty is normalised per bullet.
Key subtleties, each one a real bug fixed before:
- `_METRIC` ignores digits glued to words (HTML5, EC2) and 4-digit years. A digit is a metric only when
  it stands alone.
- `_LABEL` strips "Label: text" bullet prefixes before the opener checks. A "Stack:"/"Tecnologias:"
  label means a tech list, not an achievement.
- A bullet with no number but `specificity() >= 3` (named tools/proper nouns) gets a **low** note, not
  a medium issue. The scorer must not push agents to pad bullets with weak numbers.
- `check_style`: `GENERIC_PHRASES` filler and repeated openers, compared by **6-char stem** so
  "Desenvolvi/Desenvolvo" count as the same verb.
- `score_text` (raw text, before structuring) is shallow by design. It isn't the real score.
- The internal score is **not calibrated to external ATS scanners**. In one real test, a depth rewrite
  that removed numbers and added internship labels raised our score (96→98) while an external ATS fell
  (75→68), mostly in "experience". Treat external scores and their category breakdowns as the ground
  truth. Never trade real numbers for prose.
- `scoring/ats.py` targets that external-ATS pattern without asking for invented numbers: plain titles
  ("Developer Intern", not "Developer (intern)"), ISO dates, location, Education present, listed skills
  that appear in work text (word-boundary match, so "R" doesn't match "workers"), average bullet
  length (>32 words = prose), and words vs career span. Its per-role "no number" note is **low** only.
- `compare_resumes` is the guard for depth rewrites: numbers are a multiset diff of summary + bullets
  (years and glued digits excluded). It warns on lost numbers even when the internal score rose.

### Matching (`matching.py`)
Keywords = `KNOWN_TERMS` found in the job text + capitalised words that aren't sentence openers.
Portuguese job ads separate list items with ";", so a word after `.:;!?` is skipped *unless* it's a list
item (followed by `;`, `,`, `(`). That's how "Realizar testes" gets skipped while "Laravel;" is kept.
`_same_skill` matches version suffixes (css~css3), SQL dialects (sql~mysql) and fuzzy variants.
- Long real ads used to give ~40 keywords, half of them company/place/benefit words, and match
  scores of 5-30% even for good fits. `analyze_job` now splits the ad into sections by heading
  (`_HEADINGS`, en/pt, longest phrase wins: "about you" = requirements, "about" = company text).
  A heading changes the section of the lines below it; "Nice to have: Kafka" changes only its own line.
- Weights: requirements 3, rest of the ad 2, nice-to-have 1, x1.5 for known terms. Boilerplate (about
  us, benefits, EEO/legal lines found by `_BOILERPLATE_CUES` anywhere) gives no capitalised keywords,
  and a capitalised word seen there is dropped everywhere. That is how company and product names go.
- A capitalised non-vocabulary word needs to sit in a requirements/nice list or repeat. When an ad
  has no such sections, one mention is enough (otherwise plain-prose ads lose their tools).
- Places (`_PLACES`), HR words (`_GENERIC`) and HR acronyms (`_ACRONYM_STOP`) are never keywords. Add
  to these sets when a real ad leaks noise. Pass `company=` (rank_jobs does) to drop the employer's name.
- `match_pct` is weighted; `plain_pct` is the old unweighted %. `required`, `nice_to_have`,
  `missing_required` and `required_pct` come from the ad's own sections (`required_pct` is None if it
  marks none). The default `top_n` is 25, most important first.

### Rendering (`render.py`)
Headings, month names and "Present" come from `LABELS`/`MONTHS` per language. `lang="auto"` runs
`detect_language` (en/pt/es word counts). `to_pdf` uses Playwright if installed, otherwise an installed
**Chrome/Edge headless** (`--print-to-pdf`). `publish()` writes `output/<slug>/<slug>-cv-<lang>[-<variant>].<fmt>`
plus `resume-<lang>[-<variant>].json` (the source of truth to edit and re-render). **Variant naming rule:** a
variant is named after the *target technology* (`laravel`, `react`, `drupal`), never the company, so one
tailored CV serves every job for that stack. Templates must stay ATS-safe:
single column, real text, no tables or images. URLs and emails render as clickable links through the `href` filter (adds `https://` or `mailto:`).
Page budget: **1 page under 10 years of experience, 2 from 10 on** (`ats.recommended_pages`, span from
earliest start to latest end). `publish()` counts PDF pages with PyMuPDF and emits `PageFitWarning`;
the CLI prints it and `render_resume` appends it. Unknown `--template` names raise a ValueError listing
`available_templates()`. A new template is just a `templates/<name>.html.j2` file and must stay ATS-safe.
`h2` has `break-after: avoid` so a heading never ends a
page alone. Check that a real resume still fits **one page** after changing spacing.

### LinkedIn optimizer (`linkedin/`)
`load_profile` (PDF/ZIP/profile JSON/resume JSON) -> `LinkedInProfile` -> `score_linkedin(profile, target_role, job_texts)`
-> section scores + issues with `hint` and `question`. `linkedin_from_resume` drafts sections without an LLM.
- `None` means **unknown** (featured, open_to_work, custom_url from a ZIP). Unknowns become `info` issues with
  a question, carry no penalty, and an info-only section is left out of the total. Don't turn them into penalties.
- The PDF export only has the 3 "Top skills": `skills_complete=False`, so the skill count isn't checked.
- `check_bullet` is reused on description lines, minus its first-person note (first person is normal on LinkedIn).
  Marked lines ("- ", "• ") are bullets. When no line is marked, every line is one, so a lone
  "Responsible for tests." is still checked.
- The hook check counts named details per sentence. Plain `specificity()` counted "She builds..." as a name.
- Top-skill alignment compares against job-ad keywords only. Role title words ("backend", "engineer") aren't skills.
- Vault wiring (`linkedin/vault.py`) uses only career's public API (`Vault.load`, `to_linkedin_sections`,
  `to_resume`, `import_linkedin`). `compare_vault` diffs resume-visible vs LinkedIn facts into a `consistency`
  section; LinkedIn-only facts are `info` (may be deliberate). Unverified vault metrics go to
  `unverified_metrics` + a question, never into draft text. Typer can't give `--vault` an optional value,
  so CLI = `--vault DIR` | `--use-vault` (default vault) | no PATH (= vault); MCP takes `vault=true|"dir"`.
- The synthetic LinkedIn PDF needs more 10.5pt body lines than 12pt lines: the parser takes the most
  common size as body, and with too few body lines it silently finds no roles.
- `LIMITS` come from third-party guides (LinkedIn's Help Center has no table), checked 2026-12-12. Re-check them in the live editor.

### Career vault (`career/`)
The source of truth for all career facts. Location (first match): `--vault`, `$RESUME_KIT_HOME/career`,
`<checkout>/career` when run inside a resume-kit checkout, `~/.resume-kit/career`. Inside a checkout
`resolve_vault_path` allows only `<checkout>/career` and refuses any other folder. `/career/` and
`/.resume-kit/` are git-ignored at the root (an unanchored `career/` pattern would ignore
`src/resume_kit/career/`). The vault is its **own private git repo**: `career init --git --remote URL`,
then `career sync` (`sync.py`: add, commit, `pull --rebase`, push). It never force-pushes. On a pull
conflict it runs `rebase --abort` and raises `GitError` with the commands to run, so it never
auto-resolves. Two machines editing adjacent lines of one file (e.g. profile.md) do conflict.
- One `.md` per entry: YAML frontmatter = facts, body = story. Entry id = path without `.md`
  (`experience/2021-03-acme-dev`). Files starting with `_` are templates and are skipped.
- Round trip: `load_entry` keeps the raw text and the loaded frontmatter; `dump_entry` returns the raw
  text unchanged unless the frontmatter dict or body changed, so user comments/CRLF/spacing survive.
  Always read/write bytes (Windows `write_text` turns `\n` into `\r\n`). YAML turns `2021-03-01` into a
  date and `2021` into an int: `_Base._clean` converts them back to strings.
- Import never overwrites a non-empty field: a different value becomes a `Conflict`. Dates at different
  precision (`2021-03` vs `2021-03-01`) and company suffixes (`Acme Ltd` vs `Acme`) are not conflicts.
  Experience match = same company (`_company_key`, fuzzy) + overlapping dates, or similar title when
  dates are missing. Bullets/links/languages/skills are unioned.
- `add_fact` always writes a `qa/` entry with the `field` it filled (`skills.<name>` for skills) and
  applies the answer directly, since it is the user's own word. `find_gaps` treats a gap as answered when
  a qa/ record has the same entry + field (field groups: dates/start/end, story/description/summary).
  When both sides record a field, only the field counts. Otherwise it falls back to a loose question
  match (`similar_questions`: no accents/punctuation/stopwords, Dice >= 0.6 or difflib >= 0.8).
- `to_resume` tag rule: untagged items are always kept; tagged ones only on overlap with the filter.
  The filter is the explicit `tags`, else `role_terms(target_role)` ∩ tags used in the vault. That
  intersection keeps a role from emptying a vault tagged with other words. Ranking uses both sets:
  shared tag = 2, term in the text = 1. Work stays in date order; bullets, projects and skills are
  reordered. Because a shared tag ranks first, a bullet tagged for one variant jumps above the
  untagged ones: tag bullets shared by two variants with both tags to keep the file order.
- `profile.variants.<tag>` (`ProfileVariant`: headline, summary, skills as category -> names) is how a
  tailored resume gets its own headline/summary/skill section; `skills.md` items have no tags. The
  first explicit tag with a variant wins, else a role-implied one (variant keys count as vault tags).
  Empty fields fall back. `Profile.frontmatter` drops an empty `variants` so old profiles stay unchanged.

### Skill + agent
`skills/` and `agents/` are the sources. `.claude/skills/resume-coach` and `.claude/agents` are local
**directory junctions** to them (`.claude/` is git-ignored), so editing the sources updates Claude Code.
Subagent definitions load at session start: a new or renamed agent isn't available until the next
session. The skill's question rules (≤4 per round, ranges as options, no dependent questions in the
same round, ranges written honestly and never shrunk, check employment type) each came from a real
test. Keep them unless a new test disproves them.
The coach and the reviewer run on the career vault: `career_get` first -> `career_import` what the user
shares (conflicts asked as the CV-vs-LinkedIn question, never auto-resolved) -> ask **only** what
`career_gaps` returns, reusing its question text -> `career_add_fact` each answer at once, with `entry` +
`field` -> `career_export_resume(target_role)` -> score/compare/render. Fixes go into the vault, not the
exported JSON. No vault: offer `career init`, else fall back to the file-only flow. Private answers get
`visibility: private` (kept in the vault, never exported). The vault (`<repo>/career/`, ignored by the
public repo) is its own private git repo: sessions that saved answers end with `career_sync`. `question-bank.md` section 6 maps each gap
kind to its options and its save call; keep it in sync when `career/gaps.py` adds a kind.

### Job search (`jobs/`)
`resume-kit jobs search|rank|save`, MCP `search_jobs`/`rank_jobs`/`save_job_description`, prompt `find_jobs`.
Every source takes a `fetch(url, params)`; tests pass a fake serving `tests/fixtures/jobs/*.json` (fictional),
so no test hits the network. `RESUME_KIT_LIVE=1` runs the one live smoke test.
- `http.get_json` uses urllib (no extra dependency), a generic User-Agent, a timeout, and a per-host
  minimum interval (`HOST_INTERVALS`: Remotive 30 s, it blocks >2 requests/min). Check a new API's terms
  and note them in the source's docstring before adding it.
- Only Remotive searches server-side, and its `search` returns unrelated jobs: every source re-filters
  locally (`apply_filters`: every query word must appear). Arbeitnow, Greenhouse and Lever have no search.
- Arbeitnow descriptions are entity-escaped HTML with a real `<p>` footer appended; Greenhouse `content`
  is escaped too. `html_to_text` loops (parse, unescape) until no tag is left.
- Remote jobs whose location is "Worldwide"/"Anywhere"/"Remote" pass any location filter, by design.
- `search_jobs` interleaves sources before `limit`, otherwise the first source fills a small limit.
- `jobs rank --vault <dir>` builds the resume with `career.to_resume(Vault.load(dir), target_role=--title)`
  (public career API only); then the only positional argument is the jobs JSON.

## Gotchas

- **MCP SDK 2.x**: `FastMCP` was renamed `MCPServer` (`from mcp.server.mcpserver import MCPServer`).
  Same decorators (`@mcp.tool()`, `@mcp.prompt()`).
- **Python heredocs in Git Bash**: `\b`, `\w` inside a non-raw Python string written through a heredoc
  become control characters (a literal backspace ended up in a regex once). Edit regexes with the
  Edit tool, or verify them with `od -c`.
- **Synthetic PDF tests**: PyMuPDF's built-in font can't encode "•" and other non-Latin-1 glyphs. Use
  ASCII in generated test PDFs (the real LinkedIn parser handles "•" fine).
- `extract_pdf_text(path, sort=True)` mixes LinkedIn's two columns; the LinkedIn parser reads spans
  itself.

## Privacy rules (this repo is public)

Resumes are personal data, and real ones have been tested in this repo.
- Never commit real resumes, drafts or parsed output. `*.pdf`, `*.docx`, `*.zip` and `output/*` are
  ignored; keep working drafts in a scratch/temp folder.
- **Examples, tests, docstrings and prompts must be fictional.** When a real resume inspired a rule,
  rewrite the example with invented companies, numbers, dates and names. Names, clients, employers
  and dates taken from a real CV have slipped into examples here before.
- Before every commit, grep the staged diff for any personal details from the session (names, emails,
  phone, employers, clients) and scrub them.
- The owner's career vault lives in `career/` at the repo root, which is git-ignored. It is a separate
  private repo synced with `resume-kit career sync`. Never commit it, or anything copied from it, to
  this public repo.

## Keeping this file current

This file is meant to grow with the project. **Whenever you finish a change, update CLAUDE.md in the
same commit if any of these happened:**
- You added or changed a command, module, data flow, CLI/MCP option or output location.
- You fixed a bug whose cause wasn't obvious from the code, which is how most "Key subtleties" and
  "Gotchas" above got here. Add one line: what breaks, and why.
- A test on a real resume changed a rule in the scorer, the skill or the agent. Record the rule and
  the reason (fictional example only).
- Something here turned out to be wrong or obsolete. Fix or delete it. A stale CLAUDE.md is worse than
  a short one.

Keep entries short and specific to this repo. Don't restate what the code or README already makes obvious.
