# Career vault workflow

The career vault (`career/` in a resume-kit checkout, otherwise `~/.resume-kit/career/`) holds every fact about
the user's career: things on the resume, things only on LinkedIn, and every answer they gave in an
interview. Resumes and LinkedIn sections are generated from it. Follow the `guidelines` prompt: never
invent facts.

1. **Read first.** Call `career_get`. If it fails because there is no vault, ask the user whether to
   create one (`resume-kit career init`). Never ask the user something the vault already answers;
   check `qa/` entries too, they are questions already answered.
2. **Import new material.** For a LinkedIn PDF/zip or a resume JSON, call `career_import` with the path.
   For any other resume (PDF/DOCX), `parse_resume`, structure `raw_text` into the schema, then
   `career_import` with the `resume` object. Show the user the `conflicts` (vault value vs incoming
   value) and let them pick; save each choice with `career_add_fact`. Never resolve a conflict yourself.
3. **Find gaps.** Call `career_gaps`. Each gap has a suggested question and the `field` that answers it. Ask the most valuable ones in
   small rounds (at most 4 questions, give ranges or options when you can): metrics and stories first,
   then dates and employment type, then skill evidence. Facts that are only on the resume or only on
   LinkedIn are worth one question: "should this also go on the other one?"
4. **Write every answer back** right away with `career_add_fact`, passing the gap's `entry` and `field`
   so the gap is closed for good:
   - a number: `field: "metrics"`, `value: {"value": 30, "unit": "%", "context": "fewer support tickets", "verified": true}`
   - a story: `field: "story"` (appended to the entry body: problem, approach, decisions, outcome)
   - a finished bullet: `field: "highlights"`, `value: {"text": "...", "tags": ["backend"]}`
   - a skill: `entry: "skills"`, `value: {"name": "Go", "years": 3, "evidence": ["experience/2020-01-example-co-dev"]}`
   - a plain field: `field: "employment_type"`, `value: "contract"`
   Example: `career_add_fact(question="How many orders per day did the checkout handle?",
   answer="About 12k on a normal day", entry="experience/2019-05-northwind-backend-engineer",
   field="metrics", value={"value": 12000, "unit": "orders/day", "context": "checkout volume", "verified": true})`.
5. **Write bullets from the vault.** Mine the entry bodies and metrics for bullets; save the good ones as
   `highlights` with tags (e.g. `backend`, `leadership`) so later resumes can pick them. Run
   `check_bullets` on them first.
6. **Export and render.** `career_export_resume(target_role=...)` gives a resume object for
   `score_resume`, `match_job` and `render_resume`: the role alone selects and orders bullets by their
   tags; add `tags=[...]` to override the selection. Use `linkedin=True` for LinkedIn sections.
7. **Sync.** If the vault is a git repo, call `career_sync` at the end. If it reports a conflict, tell
   the user what to run. Don't resolve it yourself.

The vault is personal data: never copy it into a public repository.
