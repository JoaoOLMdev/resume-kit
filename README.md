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

`guidelines`, `improve_resume`, `tailor_to_job` and `optimize_linkedin` are step-by-step workflows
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
resume-kit jobs save jobs.json 0 -o job-acme.txt                   # then: match / render --variant acme
```

Every word of the query must appear in the job, so keep it short. Remote jobs open to anyone
("Worldwide", "Anywhere") pass a `--location` filter. The rank score is the % of the job's keywords your
resume covers, plus 10 when the job title shares a word with `--title` (default: your headline).
Remotive asks you to credit it and link to its job page, and to query it at most a few times a day.

MCP tools: `search_jobs`, `rank_jobs`, `save_job_description`; prompt: `find_jobs`.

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
  prompts/           agent workflows (markdown)
  mcp_server.py      MCP tools + prompts
  cli.py             command line
```

## Contributing

Good first contributions: more languages in `scoring/wordlists.py` and section headings in
`parsers/base.py`, new templates in `templates/`, LinkedIn PDF layout fixes (with an anonymized sample).

## License

MIT
