# Question bank

Templates for AskUserQuestion. Adapt the wording to the bullet and the user's language, and keep
each question self-contained (role + a few words of the bullet). Headers must be at most 12 characters.
"Other" is added automatically, so never include it; always include a skip option.

Contents: 1. Intake - 1b. Biggest deliverable - 2. Metrics by bullet type - 3. Consistency - 4. Job keywords - 5. Example round - 6. Career gaps: question and save call per gap kind

## 1. Intake (round 1, asked while parsing)

| Header | Question | Options |
|---|---|---|
| Goal | What do you want to do with this resume? | Improve in general / Tailor to a specific job / Optimize LinkedIn / CV + LinkedIn |
| Target role | What role are you aiming for? | <guess 1 from file> / <guess 2: more senior> / Career change |
| Language | Which language should the final resume be in? | Same as now / Portuguese / English / Both versions |
| Job post | Do you have a job description to tailor to? | Yes, I'll paste it / No specific job |

## 1b. Biggest deliverable (highlight round)

One question per recent role or project (up to 3 roles in a round). Build the options from what the
resume and LinkedIn already hint at, phrased as concrete *things delivered*, not duties:

| Header | Question | Options |
|---|---|---|
| Top: <Co> | What was your biggest deliverable at <Company> (<role>)? | <candidate 1, e.g. "The checkout redesign"> / <candidate 2, e.g. "Migrating the blog to Drupal 10"> / <candidate 3> / None of these stand out |

How to find candidates:
- Bullets that name a specific system, client, migration, launch or component.
- LinkedIn descriptions (often more detailed than the CV).
- Duties that imply a deliverable ("maintains the multi-site" → "Built/launched a new site on the multi-site?").

When the answer is "None of these stand out", don't push: offer one alternative angle ("the thing you're proudest of", "the problem only you could solve") in the next round, or move on.

**Follow-ups, next round** (pick the 1-2 that the deliverable needs most):

| Header | Question | Options |
|---|---|---|
| Your part | What was your role in <deliverable>? | Built it alone / Led it / Main developer in a team / Contributed part of it |
| Reach | Who used <deliverable>, or how big was it? | Internal team / One client / Thousands of users / Millions of users (or pages/sites ranges) |
| Outcome | What changed because of <deliverable>? | Faster/cheaper / More sales/leads / Fewer bugs or incidents / Enabled something new |
| Timeline | How long did <deliverable> take? | Under 1 month / 1-3 months / 3-6 months / 6+ months |

Write it as the role's **first bullet**: verb + deliverable + your part + reach/outcome.
E.g. "Liderei o redesign do checkout (3 meses), usado por milhares de clientes por dia, reduzindo abandono de carrinho."

## 2. Metrics by bullet type

Pick the **one** metric that would make the bullet most convincing. Don't ask several per bullet.

**Building things** (components, features, pages, integrations, APIs)
- "About how many <components/features/pages> did you build at <company>?"
- Options: `1-5` / `6-20` / `21-50` / `50+` (skip: "Don't know")

**Maintaining or operating systems** (sustentação, support, multi-site, platforms)
- Scale: "How many <sites/apps/users/pages> does the <X> platform you maintain have?" Options: `1-5` / `6-20` / `21-100` / `100+`
- Reliability: "Do you know the uptime or incident numbers?" Options: `99.9%+ uptime` / `Fewer incidents than before` / `No numbers available`

**Performance work**
- "What improved when you optimized <X>?" Options: `Load time / speed` / `Lighthouse / PageSpeed score` / `Server cost` / `Not measured`
- Follow-up only if a metric was chosen: "Roughly how much?" Options: `<20%` / `20-50%` / `50%+` / `Don't know`

**Process / methodology** (SDD, CI/CD, testing, agile, documentation)
- "What changed after you adopted <X>?" Options: `Fewer bugs in production` / `Faster deliveries` / `Less rework` / `Hard to say`
- Follow-up on a choice: magnitude ranges as above.

**Content / marketing operations** (CMS authoring, campaigns, landing pages)
- Volume: "About how many pages/campaigns did you publish per month?" Options: `1-5` / `6-15` / `16-40` / `40+`
- Scale: "Do you know the traffic of those pages?" Options: `Thousands/month` / `Hundreds of thousands/month` / `Millions/month` / `Don't know`

**Leading / coordinating**
- "How big was the team you coordinated?" Options: `2-3 people` / `4-6` / `7-10` / `10+`
- "How many projects ran under you?" Options: `1-2` / `3-5` / `6-10` / `10+`

**Client / international collaboration**
- "Which countries/regions were the clients or teams in?" Options: `USA` / `Europe` / `Latin America` / `Several` (multiSelect: true works well here)

## 3. Consistency (CV vs LinkedIn, dates, hidden roles)

Show the conflicting values as options so it's one click:
- "Your CV says you started as <Title> at <Company> in <date A>, but LinkedIn says <date B> (with <other role> before that). Which is correct?"
  Options: `<CV version>` / `<LinkedIn version>` / `Both partly - I'll explain`
- "LinkedIn lists <Company/Role, dates>, but your CV doesn't. Include it?" Options: `Yes, include it` / `No, leave it out`
- "Your CV lists <certification>, but LinkedIn doesn't. Is it current?" Options: `Yes - I'll add it to LinkedIn` / `It expired - remove it`

## 4. Job keywords (after match_job)

"The job asks for these and your resume doesn't mention them. Which do you actually have experience with?"
Use multiSelect: true with up to 4 keywords as options. Use several questions if there are more than 4, and drop company names and generic words.

## 5. Example round (good)

```
Q1 [Sites]     At Acme Digital, how many sites does the client's WordPress multi-site have?
               1-5 | 6-20 | 21-100 | Don't know
Q2 [Components] At Acme Digital, about how many components/widgets have you built in PHP/JS?
               1-5 | 6-20 | 21-50 | Don't know
Q3 [Speed]     At Acme Digital you mention "performance optimization". What improved?
               Load time | Lighthouse score | Not measured
Q4 [Start date] Your CV says Developer since Mar 2022; LinkedIn says Content Author until Jun 2023,
               then Developer from Jul 2023. Which is correct?
               CV version | LinkedIn version | Both partly - I'll explain
```

Why it works: 4 questions, each self-contained, one click each, most recent role first, and a consistency check mixed in.

## 6. Career gaps: question and save call per gap kind

Ask only what `career_gaps` returns. Start from its `question` text (translate it, name the role, add
options), and save the answer at once with `career_add_fact(question=<what you asked>, answer=<the
user's words>, entry=<gap.entry>, field=..., value=...)`. A "Don't know / skip" is saved too, without
`field`, so the gap isn't asked again. Entry ids below are fictional.

| Gap kind | Options to offer | Save with |
|---|---|---|
| `metrics` | The best-fitting metric for that role from section 2, as ranges | `field="metrics"`, `value={"value": "6-20", "unit": "services", "context": "services moved to Kubernetes", "verified": true}` |
| `unverified_metrics` | `Yes, correct` / `Roughly, but the real number is...` / `Remove it` | `field="metrics"` with `verified: true`, or the corrected value |
| `story` | Section 1b: 2-3 deliverable candidates + "None of these stand out"; follow-ups next round | `field="story"` (the answer is appended to the entry body) |
| `highlights` (no question) | Same as `story`, then write the bullet with the answer | `field="highlights"`, `value={"text": "...", "tags": ["backend"]}` after `check_bullets` |
| `dates` | Section 3: the dates you have from CV/LinkedIn as options, or month/year ranges | `field="start"` / `"end"` as `YYYY-MM`; `field="current"`, `value=true` for the current job |
| `employment_type` | `Full-time` / `Contract / freelance` / `Internship` / `Part-time` | `field="employment_type"`, `value="internship"` |
| `skill_evidence` | The 2-3 roles or projects where the skill plausibly fits (multiSelect) + "Not really used" | `entry="skills"`, `value={"name": "Terraform", "evidence": ["experience/2022-01-example-co-devops"]}` |
| `only_resume` / `only_linkedin` (no question) | "<Role> is on your CV but not on LinkedIn. Add it there too?" `Yes, add it` / `No, keep it off` | `field="visibility"`, `value="both"`, or `"resume"` / `"linkedin"` to keep it on one side |
| `profile` | Headline/summary drafts as options; target roles as guesses (multiSelect) | `entry="profile"`, `field="headline"` / `"summary"` / `"target_roles"` |
| import conflict | Section 3: `<vault value>` / `<incoming value>` / `Both partly - I'll explain` | `field=<the conflicting field>`, `value=<the chosen value>` |

When the user says an answer must stay off their resumes (salary, a client under NDA, a personal
reason for a gap), save it with `visibility: "private"` (`field="visibility"` on the entry, or inside a
`highlights` value). It stays in the vault (a private git repo, never part of resume-kit) and never
reaches an export.

Example round built from gaps (fictional):

```
Q1 [Deploys]   At Northwind Labs (Platform Engineer), what changed because of your work?
               Fewer failed deploys | Faster releases | Lower cloud cost | Don't know
Q2 [Top: NWL]  What was your biggest deliverable at Northwind Labs?
               The Kubernetes migration | The internal deploy CLI | None of these stand out
Q3 [Type]      Was Junior Developer at Pinecrest Media full-time, contract or an internship?
               Full-time | Contract / freelance | Internship | Part-time
Q4 [Terraform] Where did you use Terraform?
               Northwind Labs | Pinecrest Media | Not really used
```
