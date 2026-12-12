# output/

Final resume versions go here, one folder per person:

```
output/<name>/
  <name>-cv-<lang>.pdf    # the file to send (also .html / .md)
  resume-<lang>.json      # source of truth: edit it and re-render
  <name>-cv-<lang>-<tech>.pdf / resume-<lang>-<tech>.json   # tailored variant, e.g. -laravel
```

Tailored variants are named after the target technology (`--variant laravel`), not the company.

Create or update them with `resume-kit render <resume.json>` (no output path), or with the MCP
`render_resume` tool without `output_path`. Re-rendering overwrites the previous final version.

Everything in this folder except this README is git-ignored: resumes are personal data.
