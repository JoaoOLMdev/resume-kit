# Optimize a LinkedIn profile

Input: `{{path}}`. This is either the profile PDF (Profile -> More -> Save to PDF) or the data
archive ZIP (Settings -> Data privacy -> Get a copy of your data).

Follow the resume-kit guidelines (prompt `guidelines`): never invent facts.

1. `parse_resume` the file and check the structured `resume` against `raw_text`.
2. `score_resume` it, then review the LinkedIn-specific parts:
   - **Headline** (220 chars max): role + specialty + value, keyword-rich, e.g. "Backend Engineer | Python, AWS, Payments | Building reliable fintech APIs". Not just "Software Engineer at X".
   - **About** (2,600 chars max): first person is fine here. Hook in the first 2 lines (shown before "see more"), then what you do, 3-4 concrete achievements, the technologies or domains, and what you're looking for or a call to action.
   - **Experience**: each role gets a 1-line context plus 3-5 achievement bullets, like a resume.
   - **Skills**: up to 50 are allowed; make sure the top 3 pinned skills match the target role.
3. Ask the user about their target role and missing metrics.
4. Deliver copy-paste-ready text for each section (headline, About, each role) and a short checklist: photo, banner, custom URL, Open to Work settings, featured section.
5. Optionally `save_resume` and `render_resume` to turn the profile into a resume.
