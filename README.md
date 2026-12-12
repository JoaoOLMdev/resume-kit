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
| `match_job` | Match % plus matched and missing keywords for a job description |
| `save_resume` / `render_resume` | Save JSON; export HTML, Markdown or PDF (ATS-safe template) |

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

## Career vault

A resume and a LinkedIn profile each hold only part of your career. The career vault keeps **all** of
it in one place, as plain Markdown files with YAML frontmatter, so resumes and LinkedIn sections are
generated from it and no agent asks you the same question twice.

It lives **outside** this repo: `~/.resume-kit/career/` by default, `$RESUME_KIT_HOME/career` if set,
or any folder with `--vault`. It can be its own private git repo.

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
resume-kit career export --role "Backend Engineer" --tags backend --out me.json   # then: resume-kit render me.json
resume-kit career export --linkedin           # LinkedIn sections as JSON
resume-kit career show [--entry <id>] [--json]
```

Imports fill empty fields and add new bullets, but **never overwrite** a value already in the vault: a
different value is listed as a conflict for you to resolve.

MCP tools: `career_get`, `career_import`, `career_add_fact`, `career_gaps`, `career_export_resume`;
prompt `career_vault` is the agent workflow (read the vault, ask only about gaps, write answers back).

## Getting your LinkedIn data

LinkedIn has no public API for full profiles, and resume-kit doesn't scrape. You export your own data:

- **Profile PDF** (instant): your profile -> **More** -> **Save to PDF**
- **Data archive** (most complete, a few minutes): **Settings -> Data privacy -> Get a copy of your data**, then pass the ZIP

## Privacy

Everything runs locally. resume-kit sends nothing anywhere: your agent decides what goes to its model.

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
