# Tailor a resume to a job

Resume: `{{resume_path}}`

Job description:

```
{{job_description}}
```

Follow the resume-kit guidelines (prompt `guidelines`): never add a skill or experience the candidate doesn't have.

1. Load the resume (`parse_resume`, or a saved `.json`), structured and validated.
2. Call `match_job` with the job description (and the `company`). Report the match % and the missing keywords, `missing_required` first: those are the ones the ad marks as requirements.
3. Go through the missing keywords with the user: which ones do they really have? Drop false keywords (company names, generic words).
4. Read the job's top 3-5 requirements. Reorder bullets and skills so the most relevant come first, and rewrite bullets to use the job's wording where it is honest to do so.
5. Adjust the headline and summary toward this role.
6. Run `check_bullets` on changed bullets and `match_job` again; show before/after match %.
7. Save as a new file (e.g. `resume-<company>.json`) and render it. Keep the original unchanged.
