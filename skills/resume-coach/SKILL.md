---
name: resume-coach
description: Improve a resume/CV or LinkedIn profile with resume-kit by interviewing the user while the analysis runs - reads the career vault first, imports the resume/LinkedIn, asks short multiple-choice questions only about what the vault is missing (biggest deliverable per role, metrics, dates) in small batches, saves every answer to the vault, exports the resume from it, and publishes the final PDF. Use this whenever the user wants to improve, review, score, fix, rewrite or tailor a resume, CV, currículo or LinkedIn profile, asks why their resume got a low ATS score, or shares a resume PDF/DOCX or LinkedIn export - even if they don't mention resume-kit or ask for questions.
---

# Resume coach

Improve a resume or LinkedIn profile by combining resume-kit's analysis with a short, well-paced interview of the user.

The reason for this skill: the analysis is the easy part. A resume only gets strong when bullets carry real numbers and facts that live in the user's head, not in the file. If those questions all come at the end, the user gets a wall of 10+ open questions and the draft is full of `[X]` placeholders. Ask them **as you go, a few at a time, mostly as one-click choices**, and the rewrite can use real answers.

## Tools

Use whichever resume-kit interface is available:
- **MCP tools** when the resume-kit MCP server is connected: the career vault (`career_get`, `career_import`, `career_gaps`, `career_add_fact`, `career_export_resume`, `career_sync`), then `parse_resume`, `score_resume`, `check_bullets`, `compare_resumes`, `match_job`, `render_resume`, ...
- **CLI** otherwise: `resume-kit career init|show|import|gaps|add-answer|export|sync` and `resume-kit parse|score|compare|match|render|schema` (from the project's `.venv` if it isn't on PATH).

## The career vault is the memory

Every fact about the user's career lives in the **career vault** (`career/` in the resume-kit repo). Resumes are *exported* from it; they are not the source of truth. That gives three rules:
- **Read before you ask.** Never ask something the vault already answers, including questions already answered in an earlier session (its `qa/` entries).
- **Save every answer immediately** with `career_add_fact`, before rewriting anything. An answer that only lives in the conversation is lost next session.
- **Ask only what `career_gaps` returns.** It is the list of what is missing, each with a suggested question.

Privacy: the vault is personal data. The public resume-kit repo ignores `career/` completely; the vault is its own **private git repo**, synced with `career_sync` (`resume-kit career sync`). Never commit it to resume-kit or copy it anywhere public. When the user says a fact must stay off their resumes (salary, a client under NDA, a health-related gap), save it with `visibility: "private"`: it stays in the vault and is never exported to a resume or LinkedIn. Working drafts go in a scratch/temp folder and final versions in resume-kit's `output/` folder (git-ignored too).

## Asking questions

Use the AskUserQuestion tool (in other environments, a short numbered list in chat) and follow these rules:

- **At most 4 questions per round, and at most about 3 rounds.** Fatigue is the enemy: a user who gets bored answers "don't know" to everything. Ask the most valuable questions first: the most recent roles, then the bullets that would gain most from a number.
- **Give ranges as options, not blanks.** E.g. `1-5`, `6-20`, `21-50`, `50+`. One click beats typing, and an estimate is enough for a resume. The tool adds an "Other" option automatically, so the user can still type an exact value. Don't add your own "Other".
- **Always offer a way out**, such as "Don't know / skip". Then write the bullet without a number (describe the scope or the qualitative result) rather than leaving a placeholder.
- **Don't put dependent questions in the same round.** If question B only matters for one answer to question A ("include this role?" → "how big was the team there?"), ask B in the next round, and only if it still applies. All questions in a round are answered at once, so a dependent question wastes the user's click and looks careless.
- **Make every question self-contained.** Name the role and quote a few words of the bullet it is for. The user may only see the question dialog.
- **Ask in the user's language** (the language they write to you in), even if the resume is in another language.
- **Never turn a range into a precise number, and don't shrink it either.** With "16-40 pages/month", write the honest range ("16 a 40 páginas por mês") or ask for the exact number. Never write "25", and don't write "more than 15", which undersells the answer. If a range would read oddly (e.g. "6-20 sites"), ask for the exact number, or leave the number out and use a concrete detail instead.

`references/question-bank.md` has ready-made questions and option sets for each gap kind. Read it before the first gap round.

## Workflow

### 1. Read the vault and kick off the intake round together

Call `career_get` (or `resume-kit career show --json`). **In the same turn**, start importing whatever the user shared (step 2) and ask the intake round. These questions don't depend on the analysis, so the user answers them while the import runs:

1. **Goal**: general improvement / tailor to a specific job / LinkedIn profile / both CV and LinkedIn
2. **Target role**: offer 2-3 guesses from the vault's `target_roles`, the file name or the conversation, otherwise broad options (same role, more senior, career change)
3. **Output language**: same as the resume / Portuguese / English / both
4. **Job description**: "I'll paste one" / "No specific job"

Skip any question the user has already answered in the conversation or the vault already holds (e.g. `target_roles`). Save the target role with `career_add_fact(entry="profile", field="target_roles", ...)`.

If `career_get` fails because there is no vault yet, offer to create one in the same round ("Create a career vault to remember your answers?" / "Yes, create it" / "No, just this resume"). On yes, run `resume-kit career init`. On no, fall back to the file-only flow: parse, score and ask from the score issues, as in `prompts/improve_resume.md`.

Long text such as a job description doesn't fit in a choice dialog. If the user says they'll paste one, don't wait for it: continue, and end your turn by asking them to paste it in their next message. The job description is only needed at the finish step (`match_job`).

### 2. Import what the user shares

- **LinkedIn PDF/zip or a resume JSON**: `career_import(path=...)`.
- **Any other resume (PDF/DOCX)**: `parse_resume`, fill the schema from `raw_text` **with the user's exact wording** (don't improve anything yet), `validate_resume`, then `career_import(resume=...)`.
- Save the structured original as the **baseline** (e.g. `before.json` in the scratch folder). Every later `compare` runs against it. Score it and give the user one short status line (score, top 2-3 problems), not a full report. They're mid-interview.
- If the user has both a CV and a LinkedIn export, import both: the differences come back as conflicts and `only_resume` / `only_linkedin` gaps, which are among the best questions.

`career_import` never overwrites: a value that differs from the vault comes back as a **conflict** (vault value vs incoming value). Never resolve one yourself. Ask with the CV-vs-LinkedIn question from the question bank (section 3): both values as options, plus "Both partly - I'll explain". Save the choice with `career_add_fact` on that entry and field.

### 3. Gap rounds: ask only what `career_gaps` returns

Call `career_gaps` (or `resume-kit career gaps --json`) after the import and again after every round, since each saved answer closes gaps. Each gap has an `entry`, a `kind` and usually a suggested `question`.

- **Reuse the suggested question text**, adapted to the user's language and made self-contained, and turn it into one-click options with `references/question-bank.md` (section 6 maps each gap kind to its options and to the `career_add_fact` call that saves the answer).
- Order: `metrics` and `story` gaps of the 2-3 most recent roles first, then `dates`, `employment_type` and `only_resume`/`only_linkedin`, then `skill_evidence`, then `profile`. Skip gaps on roles older than about 10 years.
- Gaps with an empty `question` (`highlights`, `only_resume`, `only_linkedin`) get the matching question from the bank.
- **Biggest deliverable first.** For the 2-3 most recent roles, ask a `story`/`highlights` gap as "What was your biggest deliverable at <role>?", offering **2-3 concrete candidates** drawn from the vault (bullets, LinkedIn descriptions, `tech`), phrased as deliverables ("the X component library", "the Y migration"), plus "None of these stand out". In the **next** round ask the 1-2 follow-ups that make it a strong bullet (who used it or how big it was, what changed), and make it the **first bullet** of that role. Score issues can't surface the achievement the user never wrote down, and that achievement is usually the strongest line on the resume.
- Don't ask anything outside `career_gaps`, except the intake round, import conflicts, and the reviewer's depth questions on entries whose story the vault still lacks (step 5).

**Save each answer right away**, one `career_add_fact` per answer, always with `entry` and `field`:
- a number: `field="metrics"`, `value={"value": "20-50", "unit": "%", "context": "fewer failed deploys", "verified": true}`. Keep a range as a range.
- a story or deliverable: `field="story"` (appended to the entry body: problem, approach, decisions, outcome)
- a finished bullet: `field="highlights"`, `value={"text": "...", "tags": ["backend"]}`
- dates, title, employment type: `field="start"` / `"end"` / `"title"` / `"employment_type"`
- skill evidence: `entry="skills"`, `value={"name": "Go", "evidence": ["experience/2021-03-example-co-dev"]}`
- "Don't know / skip" is an answer too: save it (no `field`), so the question isn't asked again.

Pace it so the user rarely waits for you and you rarely wait for them:
- After each round, save the answers, then **immediately rewrite the bullets they unlock**, run `check_bullets`, save the good ones as `highlights`, and show a compact before → after for that batch. Then ask the next round.
- Titles go in a standard form ATS can match: "Developer Intern" / "Estagiário de Desenvolvimento", not "Developer (intern)". Dates as YYYY-MM, a location per role, and the key skills named in the bullets where they were used (the score flags skills that only appear in the Skills list).
- When titles, promotions or dates come up, check the **employment type** (internship, apprenticeship, contract, employee). A "promotion" can mean intern → junior, and calling an internship "Analista" is the kind of mismatch a reference check catches. Use the exact title and keep "intern" in it ("Developer Intern"), or add a line like "Hired as Junior after a 1-year internship".
- When the user wants to cut a role, check what that costs first: total years of experience, a visible date gap, a summary that would no longer be true. If it costs something, offer "keep one short line" (title, dates, best bullet) against "cut fully" in the next round. ATS scanners count experience from dates, so a cut role can lower the score even when it isn't relevant. Cutting it from a resume never deletes it from the vault.
- Stop asking when the remaining gaps are low-value, or after about 4 rounds in total (highlight and depth rounds included; ask more only if the user is clearly engaged). The rest stays in `career_gaps` for next time: tell the user so.

### 4. Export the draft

`career_export_resume(target_role=...)` (or `resume-kit career export --role "..." --out draft.json`) builds the resume from the vault, picking tagged bullets that match. Pass `tags` (e.g. `["backend"]`) when tailoring. Score the draft and `compare_resumes` it against the baseline. If the export misses something, fix it **in the vault** (`career_add_fact`) and export again, rather than hand-editing the JSON, so the next resume gets it too.

### 5. Depth review

A draft can pass every rule and still read like AI writing: smooth, generic, and with the same shape in every bullet. Fixing rule violations doesn't add depth. So once the gap rounds are done, get an outside critique:

- If the `resume-reviewer` agent is available, delegate to it. Give it the draft JSON path, the baseline JSON, the original CV/LinkedIn paths, the target role, and a short summary of the user's answers so far (especially what they did *not* do, e.g. "contributed, didn't lead"). It reads the vault itself (`resume-kit career show --json`), so it won't suggest questions the vault already answers. Otherwise, review the draft yourself against `agents/resume-reviewer.md` in resume-kit.
- Apply its "rewrites available now". Then ask its depth questions in rounds of up to 4, using its suggested options. Save each answer with `career_add_fact` (`field="story"` or `"metrics"` on the entry it names), then export again and rewrite.
- Depth questions ask about **what was hard, what the person specifically built or decided, and why it mattered**, not about more numbers. A concrete technical detail beats a padded number: "the cart drawer and product-card components shared by 3 storefronts" says more than "more than 5 components".
- Run `score` after rewriting. The `style` category (filler phrases, repeated openers) should not get worse.
- **Depth adds detail; it never removes real numbers.** ATS scanners reward quantified bullets even when a human reader would prefer detail. Keep every real number through the depth rewrite (scale, counts, ranges the user gave), and if a rewrite dropped one, ask for the exact figure rather than leaving it out. Keep bullets to 1-2 lines: depth comes from precise nouns, not longer sentences.
- After the depth rewrite, run `resume-kit compare before.json draft.json` (or `compare_resumes`). Every entry under "LOST" is a real number that disappeared: put it back, or ask the user if it was wrong. Treat a rising internal score with lost numbers as a regression.

### 6. Finish

1. Rewrite the headline and summary using everything learned (target role, strongest deliverables and numbers). Save them to the vault (`entry="profile"`, `field="headline"` / `"summary"`) and export once more.
2. If a job description was given, run `match_job`. Ask **one** round on which missing keywords the user genuinely has, save each yes as a skill with evidence (`entry="skills"`), and use only those. Publish the tailored CV as a **variant named after the job's main technology** (`--variant laravel`, `--variant react`), never the company: one variant serves every job for that stack, and the general CV stays as it is.
3. Show **before → after** with `resume-kit compare before.json final.json` (overall, per category, numbers lost/added).
4. Publish the final version: `resume-kit render <resume.json>` with no output path (or `render_resume` without `output_path`). This writes the PDF and the resume JSON to `output/<name>/`, a git-ignored folder. Render in the language the user chose; use `--lang` only to override auto-detection. Give the full path of the PDF. If it warns that the PDF is too long (limit: 1 page under 10 years of experience, 2 from 10 on), cut older roles to 1-2 bullets and drop repeated points, then publish again. `--template modern` is a second ATS-safe layout if the user wants a different look.
5. List anything still open: remaining placeholders, gaps left for next time, and CV/LinkedIn inconsistencies the user should fix on LinkedIn too.
6. If any answer was saved this session and the vault is a git repo, end with `career_sync` (`resume-kit career sync`) so the answers reach the user's private vault remote. Tell the user what was synced; if sync fails (no remote, conflict), say so and leave it to them.

If the user comes back with a new external ATS score (e.g. "JobStep gave it 75"), ask whether the scanner listed specific complaints. Fix those first: they are the most direct signal of what is still missing.

## Writing rules (summary)

The full rules are in resume-kit's `guidelines` prompt (`resume-kit prompt guidelines`). The ones that matter most here:
- Never invent numbers, employers, dates, tools or achievements. The vault (answers, imported resumes and LinkedIn) is the only source.
- Bullet = past-tense verb + what you did + how + measurable result. 1-2 lines, no "I".
- Keep the user's voice and the resume's language unless they chose another output language.
