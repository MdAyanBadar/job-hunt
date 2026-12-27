# job-hunt

**An AI job-application assistant that tailors your resume to every job without making anything up.**

You add your resume once. It finds jobs that match, writes a tailored resume and application answers for each one,
fills in the application form for you, and tracks everything in a spreadsheet. You review and click **Submit**.

It runs inside [Claude Code](https://claude.com/claude-code) as three slash commands, backed by small Python tools
that check every resume against your real experience before it is built.

<p align="center">
  <img src="docs/sample-resume.png" alt="A sample resume built by job-hunt" width="520">
  <br><sub>A resume built from the example profile (<a href="docs/sample-resume.pdf">PDF</a>).</sub>
</p>

---

## Why this exists

AI resume tools are fast, but they invent things: a skill you never used, a metric you never hit, a title you never
held. One false line can cost you the interview.

job-hunt splits the work in two:

- **Your facts** live in one file, `profile.yaml`: every achievement you have, with its real numbers. It can hold
  far more than fits on one page.
- **The AI only selects, reorders and rewords** those facts for each job. Every bullet must cite the fact it came
  from, and the build **refuses** any resume with a number that isn't in that fact, a skill you didn't list, or a word
  you banned.

```
$ jobctl.py build resume/Acme
ERROR: bullet 1: number(s) ['90'] not found in cited bank text ['ea_latency'].
Build refused: 1 error(s). Nothing written.
```

## What it does

| Step | Command | What happens |
|---|---|---|
| 1. Import your resume | `/setup my_resume.pdf` | Turns your resume into `profile.yaml` (your fact bank) and a base resume. Asks for preferences and standard answers (notice period, salary) once. |
| 2. Find jobs | `/find-jobs` | Searches company job boards (Greenhouse, Lever, Ashby…), startup boards and Naukri. Skips jobs you already track, drops closed postings, reads the real requirements, and scores fit honestly. |
| 3. Tailor and prepare | `/apply <job url>` or `/apply batch <urls>` | Picks keywords from the job description, writes a tailored resume (PDF), checks keyword coverage, writes screening answers, a cover note and interview prep, and adds the job to the tracker. |
| 4. Apply | `tools/apply_ready.sh` | Opens each ready application form **already filled in**, with your tailored resume attached. You check it and click Submit. It asks "did you submit?" before marking a job Applied. |
| 5. Follow up | `/apply due`, `/apply sync` | Drafts follow-up messages and (with an email connector) reads replies to update statuses. |

```mermaid
flowchart LR
    R[Your resume] -->|/setup| P[(profile.yaml<br/>fact bank)]
    P --> F["/find-jobs"]
    F -->|verified, scored jobs| A["/apply"]
    P --> A
    A --> T[Tailored resume PDF<br/>+ answers + cover note]
    T -->|build checks every fact| B{Valid?}
    B -- no --> A
    B -- yes --> S[Pre-filled form]
    S -->|you click Submit| C[(job-tracker.csv)]
```

### Does it submit applications by itself?

**No, on purpose.** It fills the form and stops. Reasons:

- LinkedIn and Naukri ban bots, and accounts get restricted.
- Most job-board forms sit behind CAPTCHAs; getting around them is against their terms.
- Forms ask questions only you can answer (salary, visa, consent). A bot that guesses, or leaves a required field
  blank, sends a bad application in your name.

Clicking Submit yourself takes seconds once the form is filled, and you see exactly what goes out.

## Quick start

**Requirements:** Python 3.10+, a LaTeX install (`pdflatex`), and [Claude Code](https://claude.com/claude-code).

```bash
git clone https://github.com/MdAyanBadar/job-hunt.git
cd job-hunt
tools/install.sh          # creates .venv, installs packages + Chromium, runs a health check
```

If `pdflatex` is missing:

```bash
sudo apt install texlive-latex-extra texlive-fonts-recommended   # Debian / Ubuntu
brew install --cask mactex-no-gui                                # macOS
```

Then open Claude Code in the folder:

```bash
claude
> /setup ~/Downloads/my_resume.pdf
> /find-jobs
> /apply https://jobs.ashbyhq.com/acme/1234
```

**Want to see it work first?** Build the example profile without Claude:

```bash
.venv/bin/python tools/jobctl.py init                  # copies the example profile (Alex Morgan)
.venv/bin/python tools/jobctl.py build resume/_base    # -> resume/_base/Alex_Morgan_Resume.pdf
```

## Your fact bank: `profile.yaml`

`/setup` writes it for you, but it is plain YAML you can edit. A bullet looks like this:

```yaml
experience:
  - id: example_analytics
    title: Software Engineer (AI)
    org: Example Analytics Pvt.\ Ltd., Bengaluru
    dates: Jan 2025 -- Present
    bullets:
      - id: ea_latency
        tags: [performance, backend]
        text: >-
          Cut p95 API latency from 2.4s to 600ms by adding Redis caching and batching embedding calls.
```

A tailored resume then cites it, optionally reworded for the job:

```yaml
- from: ea_latency
  text: Reduced p95 latency from 2.4s to 600ms with Redis caching and batched embedding calls.
```

Other sections:
- **`skills_pool`:** every skill you can honestly claim.
- **`never_include`:** words that must never appear, such as an old employer or side work.
- **`preferences`:** roles, locations, remote or on-site, years of experience.
- **`application_defaults`:** notice period and salary. Leave any of these as `null` and you'll be asked each time.

See [`starter/profile.example.yaml`](starter/profile.example.yaml) for a complete, commented example.

**Tip:** put *more* in the bank than fits on one resume, such as extra projects, metrics and tools. The more true
material there is, the better each tailored resume gets.

## What you get for each job

```
resume/Acme/
├── jd.md                    # the job description as fetched
├── job.yaml                 # fit %, keywords, why it fits, real gaps, form answers
├── resume.yaml              # the tailored resume spec (cites your facts)
├── Alex_Morgan_Resume.pdf   # the tailored resume
├── ats.json                 # keyword coverage: matched, missing-but-true, real gaps
└── application_answers.md   # screening answers, cover note, recruiter message, interview prep
```

Every job is also a row in `jobs/job-tracker.csv`, ranked by fit, with status, applied date and a follow-up date.

## Tools reference

All tools run with the project venv (`.venv/bin/python`).

| Command | Purpose |
|---|---|
| `tools/jobctl.py doctor` | Check packages, Chromium, pdflatex and your profile |
| `tools/jobctl.py init` | Create `profile.yaml`, base resume and tracker from the starter files |
| `tools/jobctl.py fetch <url>` | Render a job page (JavaScript too), extract structured job data, warn if closed |
| `tools/jobctl.py new --company C --role R --url U` | Create a job folder |
| `tools/jobctl.py build <folder>` | Validate against your profile, build the PDF, score keywords |
| `tools/jobctl.py track <folder> [--status S]` | Add or update the tracker row |
| `tools/jobctl.py list [--due] [--status S]` | Show the tracker / follow-ups due |
| `tools/prefill.py <folder>` | Open the application form, fill known fields, attach the resume, wait for you |
| `tools/apply_ready.sh` | Go through every Ready job's form, one at a time |
| `tools/naukri.py search` / `apply` | Naukri: slow, visible-window search; you click Apply |

Form auto-fill works best on **Greenhouse, Lever, Ashby, Workable and SmartRecruiters**. For Workday, LinkedIn and
other login portals you get step-by-step instructions and copy-ready answers instead.

## Privacy

Everything runs on your machine. The `.gitignore` is an **allow-list**: only the tool's own files can be committed.
Your `profile.yaml`, `resume/`, `jobs/` and any PDFs stay out of git even if you fork this repo and push.

Job descriptions are sent to Claude (through Claude Code) so it can tailor your resume. Nothing is sent anywhere else.

## Customising

- **Resume design:** edit [`templates/resume.tex.j2`](templates/resume.tex.j2), a single-column, ATS-friendly LaTeX
  template with a real text layer.
- **File name:** set `header.resume_filename` in `profile.yaml`.
- **Rules and behaviour:** the skills are plain Markdown in [`.claude/skills/`](.claude/skills/).

## Project structure

```
.claude/skills/   setup, find-jobs, apply (the Claude Code slash commands)
tools/            jobctl.py, prefill.py, naukri.py, browser.py, apply_ready.sh, install.sh
templates/        resume.tex.j2 (LaTeX resume design)
starter/          example profile + base resume for new users
docs/             sample output
CLAUDE.md         rules Claude follows in this repo
```

## Contributing

Issues and pull requests are welcome. Useful contributions include more ATS form handlers, more resume templates,
more job sources, and better keyword matching. Please keep the core promises: **no invented facts, and the user
always clicks Submit.**

## License

[MIT](LICENSE)
