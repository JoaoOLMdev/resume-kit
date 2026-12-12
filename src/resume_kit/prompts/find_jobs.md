# Find jobs that fit a resume

Resume: `{{resume_path}}`
Search: `{{query}}`  Location: `{{location}}`

resume-kit searches free public job APIs (Remotive, Arbeitnow, and public Greenhouse/Lever company
boards). It does not scrape LinkedIn, Indeed or any site whose terms forbid it.

1. Load the resume (a saved `.json`, or `parse_resume` + structure it). If the search or location
   is empty, ask the user: target role, where they can work (city/country, remote only?), and any
   companies they like (their Greenhouse/Lever board slug is in the careers URL, e.g.
   `boards.greenhouse.io/acmewidgets` -> `acmewidgets`).
2. Call `search_jobs` with a short query (1-2 words such as "python" or "data engineer"; every word
   must appear in the job, so long queries return nothing). Report any `warnings` briefly.
3. Call `rank_jobs` with the resume and the jobs. Show the top 5-10: title, company, location,
   score, one line of reasons, and the job's url. Always name the source (e.g. "via Remotive").
4. Read `missing_required` (then `missing`) of the top jobs with the user. A product name can still slip in.
   A missing skill the user really has is a resume fix; one they don't have is a real gap.
   Never add skills the candidate doesn't have.
5. When the user picks a job, call `save_job_description` (e.g. `job-acmewidgets.txt`) and continue
   with the `tailor_to_job` workflow, rendering with `variant` set to the job's main technology
   (e.g. `laravel`), not the company, so one variant serves every job for that stack and the
   general resume is kept.
