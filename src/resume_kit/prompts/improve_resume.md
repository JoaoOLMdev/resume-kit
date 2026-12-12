# Improve a resume

Resume file: `{{path}}`

Follow the resume-kit guidelines (prompt `guidelines`): never invent facts; ask the user instead.
The career vault (prompt `career_vault`) is the memory: read it before asking, save every answer to it,
and export the resume from it.

1. **Read the vault.** Call `career_get`. If there is no vault, offer to create one (`resume-kit career init`).
   If the user declines, skip the `career_*` steps: structure, score and ask from the score issues instead.
2. **Import.** For a LinkedIn PDF/zip or a resume JSON, `career_import(path=...)`. For any other file,
   `parse_resume`, fill the schema from `get_resume_schema` using `raw_text` (keep the user's wording),
   `validate_resume`, then `career_import(resume=...)`. Save this structure as `before.json` (the
   baseline) and `score_resume` it: tell the user the score and the 3-5 most important problems.
3. **Resolve conflicts.** Show each import `conflict` as a choice (vault value / incoming value / "both
   partly"). Never pick one yourself. Save the choice with `career_add_fact` on that entry and field.
4. **Ask only the gaps.** Call `career_gaps` and ask its suggested questions, at most 4 per round, with
   ranges or options. Most recent roles first: metrics and stories, then dates and employment type.
   Don't ask anything the vault already answers.
5. **Save every answer** right away with `career_add_fact`, always with `entry` and `field` (`metrics`,
   `story`, `highlights`, `start`/`end`, `employment_type`, or `entry="skills"`). Call `career_gaps`
   again before the next round.
6. **Rewrite.** Turn the answers into bullets, run `check_bullets`, and save the good ones as
   `highlights` with tags. Then the headline and summary (`entry="profile"`).
7. **Export.** `career_export_resume(target_role=...)` builds the resume. Fix anything missing in the
   vault and export again, rather than editing the JSON by hand.
8. **Compare.** `compare_resumes(before.json, exported)`: show the score and category deltas. Put back
   every real number listed in `lost_numbers`, or confirm with the user that it was wrong. A higher
   internal score with lost numbers is not an improvement: external ATS scanners drop.
9. **Render.** `render_resume` without `output_path` publishes to `output/<name>/`. If it returns a
   page-fit warning, cut older roles and repeated bullets and render again.
10. **Sync.** If answers were saved and the vault is a git repo, finish with `career_sync` so they reach
   the user's private vault remote. The vault is never committed to the resume-kit repo.
