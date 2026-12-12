---
name: resume-coach
description: Improve a resume/CV or LinkedIn profile with resume-kit by interviewing the user while the analysis runs - asks short multiple-choice questions (target role, biggest deliverable per role, metrics, dates) in small batches as issues are found, rewrites with the real answers instead of [X] placeholders, and publishes the final PDF. Use this whenever the user wants to improve, review, score, fix, rewrite or tailor a resume, CV, currículo or LinkedIn profile, asks why their resume got a low ATS score, or shares a resume PDF/DOCX or LinkedIn export - even if they don't mention resume-kit or ask for questions.
---

# Resume coach

Improve a resume or LinkedIn profile by combining resume-kit's analysis with a short, well-paced interview of the user.

The reason for this skill: the analysis is the easy part. A resume only gets strong when bullets carry real numbers and facts that live in the user's head, not in the file. If those questions all come at the end, the user gets a wall of 10+ open questions and the draft is full of `[X]` placeholders. Ask them **as you go, a few at a time, mostly as one-click choices**, and the rewrite can use real answers.

## Tools

Use whichever resume-kit interface is available:
- **MCP tools** (`parse_resume`, `score_resume`, `check_bullets`, `match_job`, `render_resume`, ...) when the resume-kit MCP server is connected.
- **CLI** otherwise: `resume-kit parse|score|match|render|schema` (from the project's `.venv` if it isn't on PATH).

Keep the user's resume files and drafts out of version control. Working drafts go in a scratch/temp folder; final versions go in resume-kit's `output/` folder, which is git-ignored. They are personal data, and an accidental commit would publish them.

## Asking questions

Use the AskUserQuestion tool (in other environments, a short numbered list in chat) and follow these rules:

- **At most 4 questions per round, and at most about 3 rounds.** Fatigue is the enemy: a user who gets bored answers "don't know" to everything. Ask the most valuable questions first: the most recent roles, then the bullets that would gain most from a number.
- **Give ranges as options, not blanks.** E.g. `1-5`, `6-20`, `21-50`, `50+`. One click beats typing, and an estimate is enough for a resume. The tool adds an "Other" option automatically, so the user can still type an exact value. Don't add your own "Other".
- **Always offer a way out**, such as "Don't know / skip". Then write the bullet without a number (describe the scope or the qualitative result) rather than leaving a placeholder.
- **Don't put dependent questions in the same round.** If question B only matters for one answer to question A ("include this role?" → "how big was the team there?"), ask B in the next round, and only if it still applies. All questions in a round are answered at once, so a dependent question wastes the user's click and looks careless.
- **Make every question self-contained.** Name the role and quote a few words of the bullet it is for. The user may only see the question dialog.
- **Ask in the user's language** (the language they write to you in), even if the resume is in another language.
- **Never turn a range into a precise number, and don't shrink it either.** With "16-40 pages/month", write the honest range ("16 a 40 páginas por mês") or ask for the exact number. Never write "25", and don't write "more than 15", which undersells the answer. If a range would read oddly (e.g. "6-20 sites"), ask for the exact number, or leave the number out and use a concrete detail instead.

`references/question-bank.md` has ready-made questions and option sets for each issue type. Read it before the first gap round.

## Workflow

### 1. Kick off the analysis and the intake round together

Start parsing in the background (e.g. run `resume-kit parse <file>` with run_in_background, or call `parse_resume`). **In the same turn**, ask the intake round. These questions don't depend on the analysis, so the user answers them while the parser works:

1. **Goal**: general improvement / tailor to a specific job / LinkedIn profile / both CV and LinkedIn
2. **Target role**: offer 2-3 guesses from the file name or conversation if you have any, otherwise broad options (same role, more senior, career change)
3. **Output language**: same as the resume / Portuguese / English / both
4. **Job description**: "I'll paste one" / "No specific job"

Skip any question the user has already answered in the conversation.

Long text such as a job description doesn't fit in a choice dialog. If the user says they'll paste one, don't wait for it: continue the analysis and gap rounds, and end your turn by asking them to paste it in their next message. The job description is only needed at the finish step (`match_job`).

If the user has both a CV and a LinkedIn export (e.g. `Profile.pdf` or a LinkedIn ZIP), parse both: comparing them is one of the best sources of questions.

### 2. Structure and score

- If the parser returned `resume: null` (any non-LinkedIn file), fill the resume schema from `raw_text` **with the user's exact wording**, then validate. Don't improve anything yet. The "before" score needs to be honest.
- Score it. Give the user one short status line (score, top 2-3 problems), not a full report. They're mid-interview.
- Save this first structure as the **baseline** (e.g. `before.json` in the scratch folder). Every later `compare` runs against it.

### 3. Highlight round: the biggest deliverable per role

Do this before fixing individual bullets. Score issues only show what is *wrong* with existing bullets. They can't surface the achievement the user never wrote down, and that achievement is usually the strongest line on the resume. Recruiters skim the first bullet of each role, and ATS scanners reward specific, concrete deliverables. So for the 2-3 most recent roles or projects, ask:

> "What was your biggest deliverable at <role / project>?"

This question is open-ended, but don't leave it blank. Offer **2-3 concrete candidates drawn from the resume and LinkedIn**, phrased as deliverables ("the X component library", "the Y migration", "launching the Z pages"), plus a "None of these stand out" option. The automatic "Other" field takes the real answer when it's something else. Users find it far easier to recognize or correct a candidate than to recall from nothing.

In the **next** round, ask the 1-2 follow-ups that turn the deliverable into a strong bullet (see the question bank): who used it or how big it was, and what changed because of it. Then write it as the **first bullet** of that role.

### 4. Gap rounds (interleaved with the work)

Turn the remaining score issues into questions, using `references/question-bank.md`:

| Issue found | Question to ask |
|---|---|
| Bullet has no measurable result | The best-fitting metric for that bullet (count, %, time, team size, frequency) as ranges |
| CV and LinkedIn disagree (dates, titles, missing roles or certifications) | Show both versions as options: "Which is correct?" |
| Role hidden inside a bullet, or a gap in dates | Confirm the title and dates |
| Vague claim ("high traffic", "large scale") | The scale behind it, as ranges |

Pace it so the user rarely waits for you and you rarely wait for them:
- After each round of answers, **immediately rewrite the bullets those answers unlock**, run `check_bullets` on them, and show a compact before → after for that batch. Then ask the next round.
- Titles go in a standard form ATS can match: "Developer Intern" / "Estagiário de Desenvolvimento", not "Developer (intern)". Dates as YYYY-MM, a location per role, and the key skills named in the bullets where they were used (the score flags skills that only appear in the Skills list).
- When titles, promotions or dates come up, check the **employment type** (internship, apprenticeship, contract, employee). A "promotion" can mean intern → junior, and calling an internship "Analista" is the kind of mismatch a reference check catches. Use the exact title and mark internships ("Desenvolvedor (estágio)" / "Developer (intern)"), or add a line like "Hired as Junior after a 1-year internship".
- When the user wants to cut a role, check what that costs first: total years of experience, a visible date gap, a summary that would no longer be true. If it costs something, offer "keep one short line" (title, dates, best bullet) against "cut fully" in the next round. ATS scanners count experience from dates, so a cut role can lower the score even when it isn't relevant.
- Don't ask about things that will be cut anyway (e.g. a "Stack:" bullet that moves to Skills) or about roles older than about 10 years.
- Stop asking when the remaining issues are low-severity, or after about 4 rounds in total (highlight and depth rounds included; ask more only if the user is clearly engaged). Note what is left instead of pushing on.

### 5. Depth review

A draft can pass every rule and still read like AI writing: smooth, generic, and with the same shape in every bullet. Fixing rule violations doesn't add depth. So once the gap rounds are done, get an outside critique:

- If the `resume-reviewer` agent is available, delegate to it. Give it the draft JSON path, the original CV/LinkedIn paths, the target role, and a short summary of the user's answers so far (especially what they did *not* do, e.g. "contributed, didn't lead"). Otherwise, review the draft yourself against `agents/resume-reviewer.md` in resume-kit.
- Apply its "rewrites available now". Then ask its depth questions in rounds of up to 4, using its suggested options, and rewrite after each round.
- Depth questions ask about **what was hard, what the person specifically built or decided, and why it mattered**, not about more numbers. A concrete technical detail beats a padded number: "the cart drawer and product-card components shared by 3 storefronts" says more than "more than 5 components".
- Run `score` after rewriting. The `style` category (filler phrases, repeated openers) should not get worse.
- **Depth adds detail; it never removes real numbers.** ATS scanners reward quantified bullets even when a human reader would prefer detail. Keep every real number through the depth rewrite (scale, counts, ranges the user gave), and if a rewrite dropped one, ask for the exact figure rather than leaving it out. Keep bullets to 1-2 lines: depth comes from precise nouns, not longer sentences.
- After the depth rewrite, run `resume-kit compare before.json draft.json` (or `compare_resumes`). Every entry under "LOST" is a real number that disappeared: put it back, or ask the user if it was wrong. Treat a rising internal score with lost numbers as a regression.

### 6. Finish

1. Rewrite the headline and summary using everything learned (target role, strongest deliverables and numbers).
2. If a job description was given, run `match_job`. Ask **one** round on which missing keywords the user genuinely has, and use only those.
3. Show **before → after** with `resume-kit compare before.json final.json` (overall, per category, numbers lost/added).
4. Publish the final version: `resume-kit render <resume.json>` with no output path (or `render_resume` without `output_path`). This writes the PDF and the resume JSON to `output/<name>/`, a git-ignored folder. Render in the language the user chose; use `--lang` only to override auto-detection. Give the full path of the PDF. If it warns that the PDF is too long (limit: 1 page under 10 years of experience, 2 from 10 on), cut older roles to 1-2 bullets and drop repeated points, then publish again. `--template modern` is a second ATS-safe layout if the user wants a different look.
5. List anything still open: remaining placeholders, and CV/LinkedIn inconsistencies the user should fix on LinkedIn too.

If the user comes back with a new external ATS score (e.g. "JobStep gave it 75"), ask whether the scanner listed specific complaints. Fix those first: they are the most direct signal of what is still missing.

## Writing rules (summary)

The full rules are in resume-kit's `guidelines` prompt (`resume-kit prompt guidelines`). The ones that matter most here:
- Never invent numbers, employers, dates, tools or achievements. Answers and the resume itself are the only sources.
- Bullet = past-tense verb + what you did + how + measurable result. 1-2 lines, no "I".
- Keep the user's voice and the resume's language unless they chose another output language.
