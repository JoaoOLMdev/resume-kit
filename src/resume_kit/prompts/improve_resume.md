# Improve a resume

Resume file: `{{path}}`

Follow the resume-kit guidelines (prompt `guidelines`): never invent facts; ask the user instead.

1. **Parse.** Call `parse_resume` with the file. Read the `warnings`.
2. **Structure.** If `resume` is null, fill the schema from `get_resume_schema` using `raw_text`, keeping the user's wording, then call `validate_resume` until it is valid. If `resume` was returned (LinkedIn exports), check it against `raw_text` and fix parsing mistakes.
3. **Score.** Call `score_resume`. Tell the user the score, the category scores and the 3-5 most important problems, in plain language.
4. **Ask.** Before rewriting, ask what you need: target role, missing metrics for the weakest bullets, anything important that is missing.
5. **Rewrite.** For each weak bullet, propose 1-2 rewrites (before -> after). Run `check_bullets` on your rewrites and revise any that still have issues. Then the headline and summary.
6. **Confirm.** Let the user accept or edit the changes, then `score_resume` again and show the improvement.
7. **Compare.** Save the original structure as `before.json` before rewriting, then run `compare_resumes` (before, after). Put back every real number listed in `lost_numbers`, or confirm with the user that it was wrong. A higher internal score with lost numbers is not an improvement: external ATS scanners drop.
8. **Save.** `save_resume` to a `.json` file (the source of truth), then `render_resume` to `html`, `md` or `pdf`. If it returns a page-fit warning, cut older roles and repeated bullets and render again.
