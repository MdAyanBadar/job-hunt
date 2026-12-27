---
name: find-jobs
description: Search for live job postings that match the user's profile.yaml preferences, skip ones already in the tracker, verify each is still open, score fit honestly, and offer to run /apply on the best. Use for "/find-jobs", "find jobs", "find more jobs", "search remote AI roles", "/find-jobs <extra keywords or location>".
argument-hint: [optional: keywords, location, "remote", "naukri"]
---

# /find-jobs: find roles worth applying to

Arguments: `$ARGUMENTS`

Work from the repository root. `PY=.venv/bin/python`. Requires `profile.yaml` (else tell the user to run `/setup`).

## 1. Know what to look for
Read `profile.yaml`: `preferences` (roles, experience_years, locations, remote, work_modes, avoid, min_fit_pct),
`skills_pool`, and the strongest bullets. Arguments override or narrow preferences for this run.
Run `$PY tools/jobctl.py list` first: never re-suggest anything already in the tracker (any status).

## 2. Search (run independent searches in parallel)
Pick the sources that fit the preferences:
- **Company job boards (best quality)**: web search restricted to ATS domains, e.g. `jobs.ashbyhq.com`,
  `job-boards.greenhouse.io`, `boards.greenhouse.io`, `jobs.lever.co`, `apply.workable.com`, `jobs.smartrecruiters.com`,
  with the role titles, key skills, location/remote and seniority words ("junior", "associate", "1-3 years").
- **Startup boards**: wellfound.com, workatastartup.com, cutshort.io, instahyre.com.
- **Curated GitHub job lists**: search GitHub for "<role> jobs" README lists; parse links that resolve to employer ATS pages.
- **Naukri (India)**: `$PY tools/naukri.py search -k "<kw>" [-k ...] --exp <years> --age 7 --pages 2 [--remote] [-l <city>]`.
  It opens a visible, not-logged-in window, is deliberately slow, and saves `jobs/naukri/search-<date>.md`.
  Results are noisy: keep only real matches by title.
- Do not scrape LinkedIn. If the user pastes LinkedIn posts or jobs, evaluate those.

## 3. Verify every candidate before showing it
- `$PY tools/jobctl.py dup "<url>"`: skip tracked ones.
- `$PY tools/jobctl.py fetch "<url>" --out <scratch>/<n>.md`. Drop 404s, "closed"/"no longer accepting" pages, and
  past `validThrough`. Fetch Naukri pages one at a time with a pause of 8+ seconds between them.
- Read the real requirements in the body (the header "1–3 yrs" often hides "4+ years" in the text). Note the posting age.
- Prefer the employer's own posting over aggregators; flag employers you cannot verify.

## 4. Score honestly
For each surviving job: rough fit % (must-have coverage from profile.yaml ~60%, years asked vs `experience_years` ~20%,
location/mode/level vs `preferences` ~20%), and one line each for why it fits and the real gaps.
Drop roles that hit `preferences.avoid`. Put roles under `min_fit_pct` in a separate "weak fits" list with the reason.

## 5. Present
One table, best first: #, company / role (linked), experience asked, location / mode, fit %, why, watch-outs
(old posting, low pay signal, mandatory items the profile lacks). Then the weak fits in one short list.
End with sources and ask which numbers to tailor ("all" is fine).

## 6. Hand off
For the chosen jobs, follow the `/apply` skill (batch mode). Never submit anything; the user clicks Submit.
