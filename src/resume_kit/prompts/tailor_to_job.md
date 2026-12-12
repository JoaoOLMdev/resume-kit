# Tailor a resume to a job

Resume: `{{resume_path}}`

Job description:

```
{{job_description}}
```

Follow the resume-kit guidelines (prompt `guidelines`): never add a skill or experience the candidate doesn't have.
The career vault (prompt `career_vault`) holds every fact; tailored resumes are exported from it.

1. Call `career_get`. If there is no vault, offer `resume-kit career init`; without one, load the resume
   (`parse_resume`, or a saved `.json`), structured and validated, and skip the `career_*` steps.
   If `{{resume_path}}` isn't in the vault yet, `career_import` it and resolve any `conflicts` by asking.
2. Export a first draft with `career_export_resume(target_role=<the job title>)` and call `match_job`
   with the job description (and the `company`). Report the match % and the missing keywords,
   `missing_required` first: those are the ones the ad marks as requirements.
3. Go through the missing keywords with the user: which ones do they really have? Drop false keywords
   (company names, generic words). Check the vault first: a skill or bullet may already be there with
   tags that kept it out of the export. Save each confirmed skill with `career_add_fact(entry="skills",
   value={"name": ..., "evidence": [<entry ids>]})`.
4. Ask only the `career_gaps` that matter for this job (metrics and stories of the relevant roles), at
   most 4 per round, and save each answer with `career_add_fact`.
5. Read the job's top 3-5 requirements. Pick the `tags` that select the matching entries and bullets,
   and save bullets rewritten in the job's wording (where it is honest) as `highlights` with those tags.
6. Adjust the headline and summary toward this role.
7. `career_export_resume(target_role=..., tags=[...])`, `check_bullets` on changed bullets, `match_job`
   again; show before/after match % and run `compare_resumes` against the first draft so no real number
   was lost.
8. Render it with `render_resume(..., variant=<the job's main technology>)` (e.g. `laravel`, `react`),
   never the company: one variant serves every job for that stack, and the general resume is kept.
9. If answers were saved and the vault is a git repo, finish with `career_sync`.
