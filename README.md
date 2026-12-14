# resume-kit

**Bring your own AI agent to read, score and improve resumes and LinkedIn profiles.**

resume-kit is not an app and doesn't call any LLM. It handles the parts AI is unreliable at:
parsing files, a strict schema, consistent scoring, job-keyword matching and clean rendering.
Your agent (Claude Code, Claude Desktop, Cursor, any MCP client, or your own code) does the
reasoning and writing.

```
your agent ──MCP──▶ resume-kit: parse · validate · score · match · render
     │                       ▲
     └── rewrites bullets ───┘  (check_bullets verifies the rewrites)
```

## Install

```bash
pip install "resume-kit[mcp]"          # core + MCP server
```

PDF export uses an installed Chrome or Edge, so most machines need nothing extra. If neither browser
is installed (e.g. a server or CI), use Playwright instead:

```bash
pip install "resume-kit[all]" && playwright install chromium
```

From source:

```bash
git clone https://github.com/JoaoOLMdev/resume-kit && cd resume-kit
pip install -e ".[mcp,dev]"
pytest
```

## Use it with an AI agent (MCP)

**Claude Code**

```bash
claude mcp add resume-kit -- resume-kit-mcp
```

**Claude Desktop / Cursor / other MCP clients**: add this to the client's MCP config:

```json
{ "mcpServers": { "resume-kit": { "command": "resume-kit-mcp" } } }
```

Then just ask:

> Improve my resume at ~/Downloads/cv.pdf

> Tailor ~/cv.json to this job: <paste job description>

> Here's my LinkedIn export (Profile.pdf). Rewrite my headline and About section.

### Tools

| Tool | What it does |
|---|---|
| `parse_resume` | Reads .pdf, .docx, .txt, .md or a LinkedIn .zip: raw text, sections, warnings, and a structured resume for LinkedIn exports |
| `get_resume_schema` | The JSON schema (based on [JSON Resume](https://jsonresume.org/schema)) the agent fills |
| `validate_resume` | Validates and normalizes a structured resume |
| `score_resume` | 0-100 score, category scores, prioritized issues with location and fix hints |
| `score_raw_text` | Quick ATS checks before structuring |
| `check_bullets` | Checks proposed bullet rewrites |
| `match_job` | Weighted match % plus matched, missing and missing *required* keywords for a job description |
| `save_resume` / `render_resume` | Save JSON; export HTML, Markdown or PDF (ATS-safe template) |
| `score_linkedin` | LinkedIn profile score per section (headline, About, experience, skills, keywords...) against LinkedIn's limits, with hints and questions to ask you |
| `draft_linkedin_sections` | Drafts LinkedIn sections from a resume: headline candidates, an About skeleton, skills and top skills |

### Prompts

`guidelines`, `improve_resume`, `tailor_to_job`, `optimize_linkedin` and `career_vault` are step-by-step workflows
in [`src/resume_kit/prompts/`](src/resume_kit/prompts). They're plain markdown: improve them and the agent improves.

### Claude skill: resume-coach

[`skills/resume-coach`](skills/resume-coach) makes Claude interview you *while* it analyzes your resume.
It asks a few one-click questions at a time (target role, metrics as ranges, CV vs LinkedIn conflicts)
and rewrites with your real answers instead of leaving `[X]` placeholders.

```bash
# Claude Code: install for all projects (or copy into <project>/.claude/skills/)
cp -r skills/resume-coach ~/.claude/skills/
```

Then: *"improve my CV at ~/Downloads/cv.pdf"*.

### Claude agent: resume-reviewer

[`agents/resume-reviewer.md`](agents/resume-reviewer.md) is a Claude Code subagent that reads your draft like a
skeptical tech lead. Bullet by bullet, it flags generic or AI-sounding text, says what depth is missing
(problem, approach, decisions, outcome) and writes depth questions with suggested answers. It never
invents facts. resume-coach calls it after the first rewrite.

```bash
cp agents/resume-reviewer.md ~/.claude/agents/   # or <project>/.claude/agents/
```

## Use it without MCP

```bash
resume-kit score examples/sample_resume.json
resume-kit match examples/sample_resume.json examples/sample_job.txt
resume-kit parse linkedin-export.zip -o me.json
resume-kit render me.json                    # final PDF -> output/<name>/ (--lang pt|en|es, --format html|md)
resume-kit render me.json me.html            # or any path ending in .pdf / .md
resume-kit prompt improve_resume             # paste into any chat AI
```

Python:

```python
from resume_kit import parse_file, score_resume, match_job

result = parse_file("Profile.pdf")           # LinkedIn PDF -> structured resume
report = score_resume(result.resume)
print(report.summary())
```

## ATS alignment, before/after compare and page fit

The score includes checks modelled on external ATS scanners: experience entries in standard form
(title, company, `YYYY-MM` dates, location, plain titles like "Developer Intern" rather than
"Developer (intern)"), an Education section, listed skills that also appear in your experience,
prose-length bullets, and length against career span. `score --json` adds `years_experience`,
`skills_evidenced_pct`, `avg_bullet_words` and `est_pages` to the stats.

A rewrite can read better and still lose ATS points, usually by dropping real numbers. Compare the
two versions before trusting the new score:

```bash
resume-kit compare before.json after.json          # score/category deltas, lost numbers, new issues
resume-kit compare before.json after.json --json
resume-kit render me.json --template modern        # second ATS-safe template (single column, real text)
```

Publishing a PDF counts its pages and warns when it runs past **1 page under 10 years of
experience, 2 pages from 10 years on** (the common recruiter rule; the file is still written).

| MCP tool | What it does |
|---|---|
| `compare_resumes` | Before/after: score and category deltas, numbers that disappeared (with location), issues fixed and new |
| `check_page_fit` | Page count of a rendered PDF against the 1-or-2-page limit |

`render_resume` appends the page-fit warning to its result when a published PDF is too long.

## LinkedIn profile optimizer

Scores a LinkedIn profile section by section, using LinkedIn's limits (headline 220 chars, About 2,600
with ~300 visible before "see more", 2,000 per role description, up to 100 skills and 5 top skills).
It checks for a headline that's more than "Title at Company", a hook in the visible part of About,
first-person voice, keyword coverage for a target role or job ads, roles without descriptions, skills
your experience mentions but your Skills list doesn't, a default profile URL, and generic filler.
Anything the export doesn't include (Featured, Open to Work, the custom URL in a ZIP) comes back as a
question for you instead of a penalty.

```bash
resume-kit linkedin score Profile.pdf --role "Data Engineer" --job job1.txt --job job2.txt
resume-kit linkedin score linkedin-export.zip --json      # also accepts a profile or resume JSON
resume-kit linkedin draft me.json --role "Data Engineer"  # headline candidates, About skeleton, skills
resume-kit linkedin score --use-vault                       # score the profile built from your career vault
resume-kit linkedin score Profile.pdf --use-vault --import-to-vault  # + resume vs LinkedIn diff, merge export
resume-kit linkedin draft --use-vault                       # drafts with vault stories and verified metrics
```

```python
from resume_kit.linkedin import load_profile, score_linkedin, linkedin_from_resume

report = score_linkedin(load_profile("Profile.pdf"), target_role="Data Engineer")
print(report.summary(), report.section_scores)
```

With a career vault, the score also lists facts your resume shows but LinkedIn lacks (and the
reverse) as questions. Drafts include each role's story and only the metrics marked verified;
unverified ones come back as questions. `--import-to-vault` merges the export and prints the conflicts
(values that differ are never overwritten). MCP: `score_linkedin(vault=true, import_to_vault=true)`,
`draft_linkedin_sections(vault=true)`.

The `optimize_linkedin` prompt is the agent workflow: score, ask you a few questions, rewrite each
section, then score again.

## Find jobs

`resume-kit jobs` searches free public job APIs that need no key, then ranks the jobs against your
resume with `match_job`. Sources: [Remotive](https://remotive.com/remote-jobs/api) (remote jobs),
[Arbeitnow](https://www.arbeitnow.com/blog/job-board-api) (mostly Europe), and the public
[Greenhouse](https://developers.greenhouse.io/job-board.html) and [Lever](https://github.com/lever/postings-api)
boards of companies you name (the slug in `boards.greenhouse.io/<slug>` or `jobs.lever.co/<slug>`).
It doesn't scrape LinkedIn, Indeed or any site whose terms forbid it.

```bash
resume-kit jobs search python --remote --json jobs.json          # Remotive + Arbeitnow
resume-kit jobs search "data engineer" --company acmewidgets --company lever:bluefinch --json jobs.json
resume-kit jobs search python --location berlin --source arbeitnow
resume-kit jobs rank me.json jobs.json --title "Backend Engineer"   # score + matched/missing keywords
resume-kit jobs rank jobs.json --vault ~/.resume-kit/career --title "Backend Engineer"  # from a career vault
resume-kit jobs save jobs.json 0 -o job-acme.txt                   # then: match / render --variant <tech>
```

Every word of the query must appear in the job, so keep it short. Remote jobs open to anyone
("Worldwide", "Anywhere") pass a `--location` filter. The rank score is the weighted % of the job's keywords your
resume covers (requirements count 3x, nice-to-haves 1x; benefits, about-us and equal-opportunity text
are ignored), plus 10 when the job title shares a word with `--title` (default: your headline).
Remotive asks you to credit it and link to its job page, and to query it at most a few times a day.

MCP tools: `search_jobs`, `rank_jobs`, `save_job_description`; prompt: `find_jobs`.

## Career vault

A resume and a LinkedIn profile each hold only part of your career. The career vault keeps **all** of
it in one place, as plain Markdown files with YAML frontmatter, so resumes and LinkedIn sections are
generated from it and no agent asks you the same question twice.

Where it lives: `--vault DIR` if given, else `$RESUME_KIT_HOME/career`, else `career/` at the root of a
resume-kit checkout (when you run it inside one), else `~/.resume-kit/career/`. The `career/` folder is
git-ignored by this public repo. Keep it as **its own private git repo** to sync it between machines:

```bash
resume-kit career init --git --remote git@github.com:<you>/career-private.git   # once
resume-kit career sync -m "Add 2024 metrics"    # commit, pull --rebase, push; never force-pushes
```

On a pull conflict, `sync` stops, keeps your commit, and tells you what to run. It never resolves
conflicts for you.

```
profile.md        name, contacts, links, languages, target roles, summary
skills.md         skill -> level, years, evidence (ids of entries that prove it)
experience/       2021-03-northwind-backend-engineer.md  (facts in frontmatter, story in the body)
projects/  education/  certifications/  achievements/
qa/               interview answers (question, answer, date, source)
```

Frontmatter holds the facts (dates, company, employment type, tech, metrics as
`{value, unit, context, verified}`, tags, `visibility: resume|linkedin|both|private`, `sources`,
`updated`). The body holds the story: problem, approach, decisions, outcome.

```bash
resume-kit career init
resume-kit career import Profile.pdf          # LinkedIn PDF/zip, or a resume .json
resume-kit career gaps                        # missing dates, metrics, stories, skill evidence, resume-only facts
resume-kit career add-answer -q "Employment type?" -a contract \
    --entry experience/2021-03-northwind-backend-engineer --field employment_type
resume-kit career export --role "Backend Engineer" --out me.json   # then: resume-kit render me.json
resume-kit career export --role "Tech Lead" --tags leadership     # explicit tags select; the role still ranks
resume-kit career export --linkedin           # LinkedIn sections as JSON
resume-kit career show [--entry <id>] [--json]
```

Imports fill empty fields and add new bullets, but **never overwrite** a value already in the vault: a
different value is listed as a conflict for you to resolve.

`--role` picks content on its own. It derives tags from the role ("Backend Engineer" -> backend, api,
sql...). Then it keeps untagged entries and bullets, drops bullets tagged for other targets, and puts
the best matches first.

A tailored resume can have its own headline, summary and skill section. Put them under `variants` in
`profile.md`, keyed by the tag you export with:

```yaml
variants:
  go:
    headline: Go Backend Engineer
    summary: Backend engineer writing Go services for ...
    skills:
      Backend: [Go, gRPC, PostgreSQL]
      Tools: [Docker, GitHub Actions]
```

`resume-kit career export --tags go` (or a role that implies the tag) then uses them; empty fields
fall back to the profile and `skills.md`. Answers saved with `add-answer` record the field they fill, so `gaps` stops
asking about it even if the next agent words the question differently.

MCP tools: `career_get`, `career_import`, `career_add_fact`, `career_gaps`, `career_export_resume`,
`career_sync`;
prompt `career_vault` is the agent workflow (read the vault, ask only about gaps, write answers back).

## Getting your LinkedIn data

LinkedIn has no public API for full profiles, and resume-kit doesn't scrape. You export your own data:

- **Profile PDF** (instant): your profile -> **More** -> **Save to PDF**
- **Data archive** (most complete, a few minutes): **Settings -> Data privacy -> Get a copy of your data**, then pass the ZIP

## Privacy

Everything runs locally. resume-kit sends nothing anywhere: your agent decides what goes to its model.
The one exception is `resume-kit jobs` / `search_jobs`: it sends your search words (never your
resume) to the public job APIs listed above.

## Project layout

```
src/resume_kit/
  schema.py          Resume model (JSON Resume based)
  parsers/           pdf, word (.docx), linkedin_pdf, linkedin_zip
  scoring/           rule-based checks + word lists (extend them!)
  matching.py        job description keyword matching
  render.py          HTML / Markdown / PDF output, templates/ for HTML
  career/            career vault: Markdown store, import/merge, export, gaps
  prompts/           agent workflows (markdown)
  mcp_server.py      MCP tools + prompts
  cli.py             command line
```

## Contributing

Good first contributions: more languages in `scoring/wordlists.py` and section headings in
`parsers/base.py`, new templates in `templates/`, LinkedIn PDF layout fixes (with an anonymized sample).

## License

MIT
