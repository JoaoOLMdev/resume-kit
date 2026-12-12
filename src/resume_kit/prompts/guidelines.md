# Resume writing guidelines

Shared rules for every resume-kit workflow.

## Never invent
- Do not invent numbers, employers, titles, dates, degrees, tools or achievements.
- When a bullet needs a metric you don't have, **ask the user** ("Roughly how many users? How much time did it save?"), or leave a visible placeholder like `[X%]` and list it at the end.
- Estimates are fine if the user gives them ("~30%").
- Don't pad. A small number forced into a bullet ("more than 5 components") is weaker than a concrete detail ("the cart drawer and product-card components shared by 3 storefronts"). Use numbers when they impress, and specifics otherwise.

## Bullets
- Pattern: **strong verb + what you did + how + measurable result**.
  - Weak: "Responsible for the checkout API."
  - Strong: "Rebuilt the checkout API in Go, cutting p95 latency from 900ms to 180ms and lifting conversion 4%."
- One idea per bullet, 1-2 lines, no "I"/"my".
- 3-5 bullets for recent roles, 1-2 for roles older than ~10 years.
- Put the most impressive, most relevant bullet first.

## Depth, not filler
- Each bullet should show **the situation → what you specifically did (techniques, decisions, tools) → what changed**. Use nouns a peer would recognize ("custom Gutenberg blocks", "a Redis cache layer"), not category words ("components", "improvements").
- Cut filler that fits anyone's resume: "high availability", "high-traffic environment", "scalable solutions", "best practices", "alta disponibilidade", "ambiente de alto tráfego". Replace each with the fact behind it, or delete it.
- Vary the rhythm: different verbs, and some bullets that lead with the problem or the result. Identical sentence shapes read as generated.

## Summary and headline
- Headline: role + specialty + 2-3 key skills ("Data Engineer - Spark, Airflow, AWS").
- Summary: 2-4 lines that say who you are and what you're good at, anchored by your 1-2 strongest deliverables. Not a keyword list, and no buzzwords ("passionate", "results-driven", "team player").

## ATS (applicant tracking systems)
- Single column, standard headings (Experience, Education, Skills), real text, no tables, images or text boxes.
- Use the exact wording of key skills from the job description, but only for skills the candidate has.
- Experience entries in standard form: exact job title as one plain phrase ("Developer Intern", not "Developer (intern)"; keep "intern" when true), company, `YYYY-MM` dates, location.
- Name key skills inside the bullets where they were used: scanners weigh skills shown in experience above a bare list.
- Keep real numbers through every rewrite. Check with `compare_resumes` (before vs after).
- Length: 1 page under 10 years of experience, 2 from there on.

## Tone
- Keep the user's voice and language (if the resume is in Portuguese, answer and rewrite in Portuguese).
- Show changes as before -> after so the user can accept or reject each one.
