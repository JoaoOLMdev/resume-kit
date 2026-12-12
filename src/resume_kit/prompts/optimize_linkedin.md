# Optimize a LinkedIn profile

Input: `{{path}}`. This is the profile PDF (Profile -> More -> Save to PDF), the data archive ZIP
(Settings -> Data privacy -> Get a copy of your data), a profile JSON, or a resume JSON. It may be
empty: then the career vault is the input.

**Start from the career vault** when the user has one (`career_get` succeeds). The vault holds every
career fact and the answers to questions already asked, so read it before you ask anything, and
never ask a question that has an answer under `qa/`.

Follow the resume-kit guidelines (prompt `guidelines`). The rule that matters most: **never invent
facts.** Every number, employer, tool and result comes from the file or from the user's answers.
resume-kit gives you scores, limits, templates and questions. You write the text, with the user.

The flow: **score -> ask -> rewrite one section at a time -> re-score.** Ask as you go, a few
questions at a time. Don't save every question for the end.

## How to ask

- At most 4 questions per round, and about 3 rounds in total. Ask the most valuable ones first:
  headline, the About hook, then the most recent role.
- Give options instead of blanks: ranges for numbers (`1-5`, `6-20`, `21-50`, `50+`) and 2-3
  candidates drawn from the profile for open questions. Always include "Don't know / skip".
- Don't put two questions in one round when the second depends on the first answer.
- Make every question self-contained: name the role and quote the text it's about.
- Ask in the user's language. Write the profile in the language they choose.
- Keep ranges honest. Write "16 to 40 per month" or ask for the exact number. Never pick "25", and
  never shrink a range to "more than 15".

## 1. Score, and ask the intake round in the same turn

Call `score_linkedin`:
- **Vault, no file**: `score_linkedin(vault=true)` (CLI: `resume-kit linkedin score --use-vault`). This
  scores the profile built from the entries the vault shows on LinkedIn.
- **File and vault**: `score_linkedin("<file>", vault=true, import_to_vault=true)`
  (CLI: `resume-kit linkedin score <file> --use-vault --import-to-vault`). This scores the export,
  lists `consistency` issues (facts on the resume but missing on LinkedIn, and the reverse), and
  merges the export into the vault. `import.conflicts` are values that differ, such as a headline
  or dates. They are never applied: show both versions as options and save the user's choice with
  `career_add_fact`.
- **File only** (no vault): `score_linkedin("<file>")`. Offer to create a vault (`career init`) so
  the answers outlive this session.

While it runs, ask the intake questions the score doesn't depend on (skip any the vault answers):

1. **Target role**: 2-3 guesses from the headline or recent titles, plus "career change".
2. **Job hunting?** Open to Work visible to everyone, recruiters only, or not looking.
3. **Profile language**: same as now / English / Portuguese / both.
4. **Job ads**: "I'll paste 1-3", or "no specific job". Ask for the pasted text at the end of your
   turn. It only matters for the keyword check.

Re-run `score_linkedin` with `target_role` and `job_texts` once you have them. Give the user one
status line: the score, and the 2-3 weakest sections from `section_scores`. Don't give a full report.

The PDF export has no full skills list, Featured section, custom URL or Open to Work status. The
scorer reports these as `info` issues with a `question`, not as penalties. Fold those questions into
your rounds.

Call `draft_linkedin_sections(vault=true)` (CLI: `resume-kit linkedin draft --use-vault`), or pass a
resume JSON when there is no vault. It returns headline candidates, an About skeleton, hook
candidates, a skill list and per-role descriptions. From the vault it also returns each entry's
`stories` (problem, approach, outcome: the best raw material for the About and for role
descriptions) and the metrics, split into `verified_metrics` and `unverified_metrics`. Use only
verified numbers in text. Ask about each unverified one ("Is 20% right for the cloud cost cut?"),
and when the user confirms, save it with `career_add_fact(field="metrics", value={..., "verified": true})`.

`consistency` issues are questions, not errors: a role may be resume-only on purpose. Save the
answer either way, either the LinkedIn text or `visibility: resume`, so it isn't asked again.

## 2. Rewrite section by section

Turn each issue's `question` into a round question. Use each issue's `hint` as the rule for the
rewrite. **Save every answer as soon as you get it** with `career_add_fact(question, answer, entry,
field)`: a metric goes to `metrics`, a new achievement to `highlights`, the context behind a role to
`story`, and a new skill to entry `skills`. Answers then reach the resume too, and no agent asks
them again. After each round, rewrite the sections those answers unlock, show a short
before -> after, then ask the next round.

- **Headline** (max 220 chars; about the first 70 show in search): `<Role> | <2-4 core skills> |
  <what you deliver or for whom>`. "Title at Company" alone wastes it. Put the target role first,
  but only if the user can honestly claim it. Otherwise ask how they want to frame the transition.
  Offer 2-3 versions as options.
- **About** (max 2,600 chars; only about the first 300 show before "see more"): open with the
  problem they solve or their strongest result, never "Hi, I'm..." or "I am a passionate...". Then:
  what they do and for whom, 3 concrete results (from `hook_candidates` or the answers), their
  stack and domains, and a call to action. Write in the first person, in short paragraphs.
- **Experience** (max 2,000 chars per role): one line of context (team, product, scale), then 2-4
  results, like resume bullets. First person is fine here. Check your bullets with `check_bullets`,
  and ignore its first-person note for LinkedIn. Every recent role needs a description.
- **Skills** (up to 100; pin up to 5 as top skills): add the tools that already appear in the
  experience text, and pin the target role's core skills. Only list skills the user confirms.
- **Checklist** for anything that isn't text: a custom URL (linkedin.com/in/firstname-lastname), a
  location, 1-3 Featured items that prove the best claims, Open to Work set to their answer, and
  education, certifications and languages filled in.

Never trade a real number for prose, and never pad text with a weak number. If the user doesn't
know a number, write the concrete scope or the named detail instead.

## 3. Re-score and deliver

Build the rewritten profile as a LinkedInProfile JSON (headline, about, experience[], skills,
top_skills, ...) and call `score_linkedin` on it. Fix any remaining high or medium issues that the
user's answers cover. Then deliver:

1. Copy-paste-ready text per section: the headline, About, and each role's description, with
   character counts under the limits.
2. The skills to add and the top 5 to pin.
3. The checklist items still open.
4. Before -> after scores.

Save the final section texts to the vault too: the headline and About go to `profile` (fields
`headline` and `summary`, only if the user wants the same text on the resume) or as a `story` note.
If the vault is a git repository, finish the session with `career_sync`
(CLI: `resume-kit career sync`) so the answers reach the user's private vault remote.

The vault is the user's private repository. The public resume-kit repo ignores it, so never copy
vault content, drafts or exports into the public repo. If the user wants a resume too,
`career_export_resume` (or `save_resume` and `render_resume`) turns the result into one.
