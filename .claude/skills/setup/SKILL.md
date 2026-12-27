---
name: setup
description: First-time setup. Turn the user's existing resume (PDF, DOCX, LaTeX, Markdown or pasted text) into profile.yaml (the bullet bank) and resume/_base/resume.yaml (their general resume), check the toolchain, and build the first PDF. Use for "/setup", "/setup <path to resume>", "import my resume", "start over with my resume".
argument-hint: <path to your resume file, or paste it>
---

# /setup: import your resume

Arguments: `$ARGUMENTS`

Work from the repository root. `PY=.venv/bin/python`.

## 0. Toolchain
Run `$PY tools/jobctl.py doctor`. If `.venv` is missing or anything is MISSING, tell the user to run
`tools/install.sh` (and install TeX Live if pdflatex is missing), then continue once it passes.

## 1. Read the resume
- A path in the arguments → read it (PDF/DOCX/TeX/MD). Pasted text → use that. Nothing → ask for the file path.
- If `profile.yaml` already exists and does not hold the example person (Alex Morgan), it is the user's real bank:
  ask before overwriting. Offer to merge new facts in instead.

## 2. Write `profile.yaml`
Use `starter/profile.example.yaml` as the format reference (copy its comments too). Fill it ONLY with what the resume
says. Never improve numbers, add skills, or invent metrics.
- `header`: name, first/last name, location, phone, email, current company/title, links, and
  `resume_filename` (ask the user; default `<First>_<Last>_Resume`).
- `experience`: one entry per job, with `id` (short snake_case), title, org, dates (use `--` for ranges), and one
  bullet per achievement with a unique `id`, a few `tags`, and `text` converted to LaTeX (escape `& % $ # _`;
  `\textbf{}` for emphasis; `$\times$` for x). Keep every number exactly as written.
- `projects`: same pattern, with `links` and `stack`.
- `skills_pool`: every skill that appears in the resume, grouped. `skills_default`: the resume's own skill lines.
- `education`, `certifications`.
- `confirmed_facts`: at least `fact_experience_years` (total professional years, computed from the dates; confirm
  with the user).
- `summary_examples`: the resume's current summary, if it has one.
- `never_include`: ask the user if there is anything (old employers, side work) that must never appear.
- `preferences`: ask the user (one short round of questions): target roles, locations, remote/hybrid/on-site,
  roles to avoid, minimum fit %. Save `experience_years`.
- `application_defaults`: ask for notice period, current and expected salary, relocation, nationality and work
  authorization. Anything they skip stays `null` (it will be asked per job, never guessed).

Then validate: `$PY -c "import yaml; yaml.safe_load(open('profile.yaml'))"`.

## 3. Write `resume/_base/resume.yaml`
Use `starter/resume.example.yaml` as the format. Reproduce the user's current resume: same order, same bullets
(`from: <id>`), their summary, `max_pages` matching the original (1 or 2). Group headings are optional.

## 4. Build and check
`$PY tools/jobctl.py build resume/_base`. Fix every ERROR. Read the PDF and compare it with the original resume:
nothing missing, nothing added, layout clean. Show the user the PDF path.

## 5. Ask for more true facts (optional, but this is what makes tailoring good)
Tell the user the bank can hold MORE than fits on one resume: extra achievements, metrics, tools, side projects.
Ask 3–5 targeted questions based on gaps you noticed (e.g. "Your RAG bullet has no scale; how many documents or users?").
Add each confirmed answer as a new bullet or confirmed fact. Never add anything they did not confirm.

## 6. Next steps to tell the user
- `/find-jobs`: search for roles that match `preferences`.
- `/apply <job url>`: tailor a resume for one job and prepare the application.
- Their personal files (`profile.yaml`, `resume/`, `jobs/`) are git-ignored and stay on their machine.
