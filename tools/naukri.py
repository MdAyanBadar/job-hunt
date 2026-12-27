#!/usr/bin/env python3
"""Naukri helper for the /apply pipeline.

naukri.com blocks headless browsers, and its terms forbid bots. So this tool keeps volume small and human-paced, and
it NEVER clicks Apply:

  search   Read a few pages of Naukri search results in a visible, NOT-logged-in window (randomized pauses), skip jobs
           already in the tracker, and save the list to jobs/naukri/search-<date>.md and .json.
  apply    For each chosen job folder (ats: naukri), in the browser profile where YOU are logged in: upload the folder's
           tailored resume PDF to your Naukri profile (Naukri's Apply sends the profile resume), open the job,
           and wait while YOU click Apply and answer the recruiter questions. Only a 'y' marks it Applied. At the end
           the general resume (resume/_base) is put back on your profile. --no-upload / --keep-resume change that.

Job descriptions are fetched with:  jobctl.py fetch <naukri job url>  (it uses a visible window for Naukri).

Examples:
  .venv/bin/python tools/naukri.py search -k "agentic ai" -k "llm engineer" --remote --exp 1 --age 7 --pages 2
  .venv/bin/python tools/naukri.py apply resume/Acme resume/Foo
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).parent))
from browser import launch, launch_persistent  # noqa: E402
from jobctl import OUT_BASENAME, find_dup, read_csv  # noqa: E402

PROFILE_DIR = Path(os.path.expanduser("~/.cache/job-hunt-browser"))
OUT_DIR = ROOT / "jobs" / "naukri"
PY = str(ROOT / ".venv" / "bin" / "python")

CARDS_JS = r"""
() => Array.from(document.querySelectorAll('div.srp-jobtuple-wrapper')).map(w => {
  const q = s => w.querySelector(s);
  const txt = s => (q(s)?.getAttribute('title') || q(s)?.innerText || '').trim();
  return {
    id: w.getAttribute('data-job-id'),
    title: txt('a.title'), link: q('a.title')?.href || '',
    company: txt('a.comp-name'), rating: txt('a.rating .main-2'),
    exp: txt('.expwdth'), salary: txt('.sal-wrap span[title], .sal span[title]'), location: txt('.locWdth'),
    snippet: txt('.job-desc'), tags: Array.from(w.querySelectorAll('ul.tags-gt li')).map(l => l.innerText.trim()),
    posted: txt('.job-post-day'),
  };
})
"""


def pause(lo=3.0, hi=7.0):
    return int(random.uniform(lo, hi) * 1000)


def search_url(kw: str, exp: int | None, remote: bool, age: int | None, page: int, location: str | None = None) -> str:
    slugkw = "-".join(kw.lower().split())
    loc = "-".join(location.lower().split()) if location else ""
    path = f"https://www.naukri.com/{slugkw}-jobs" + (f"-in-{loc}" if loc else "") + (f"-{page}" if page > 1 else "")
    params = [f"k={quote(kw)}"] + ([f"l={quote(location.lower())}"] if location else [])
    if exp is not None:
        params.append(f"experience={exp}")
    if remote:
        params.append("wfhType=2")
    if age:
        params.append(f"jobAge={age}")
    return path + "?" + "&".join(params)


def cmd_search(a) -> int:
    from playwright.sync_api import sync_playwright
    rows = read_csv()
    found: dict[str, dict] = {}
    with sync_playwright() as p:
        b = launch(p, headless=False)  # fresh, not logged in: searching is never tied to the user's account
        pg = b.new_page()
        for kw, loc in [(k, l) for k in a.keyword for l in (a.location or [None])]:
            for page in range(1, a.pages + 1):
                url = search_url(kw, a.exp, a.remote, a.age, page, loc)
                try:
                    resp = pg.goto(url, wait_until="domcontentloaded", timeout=45000)
                    pg.wait_for_timeout(pause())
                except Exception as e:  # noqa: BLE001
                    print(f"WARN: {url}: {e}", file=sys.stderr)
                    break
                if resp and resp.status >= 400:
                    print(f"WARN: HTTP {resp.status} on {url} - Naukri refused; stopping the search.", file=sys.stderr)
                    b.close()
                    return 2
                cards = pg.evaluate(CARDS_JS)
                print(f"{kw!r}{' in ' + loc if loc else ''} page {page}: {len(cards)} jobs")
                for c in cards:
                    if c["id"] and c["id"] not in found:
                        c["keyword"] = kw + (f" @ {loc}" if loc else "")
                        found[c["id"]] = c
                if len(cards) < 20:
                    break
        b.close()

    jobs = []
    for c in found.values():
        dup = find_dup(rows, c["link"])
        c["tracked"] = f"{dup['company']} [{dup['status']}]" if dup else ""
        jobs.append(c)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    (OUT_DIR / f"search-{stamp}.json").write_text(json.dumps(jobs, indent=1, ensure_ascii=False), encoding="utf-8")
    md = [f"# Naukri search {stamp}", "",
          f"Keywords: {', '.join(a.keyword)} | locations={a.location or 'any'} | experience={a.exp} | remote={a.remote} | freshness={a.age} days", "",
          "| # | Title | Company | Exp | Location | Posted | Tracked | Link |", "|---|---|---|---|---|---|---|---|"]
    for i, c in enumerate(jobs, 1):
        md.append(f"| {i} | {c['title']} | {c['company']} | {c['exp']} | {c['location']} | {c['posted']} | "
                  f"{c['tracked'] or '-'} | {c['link']} |")
    (OUT_DIR / f"search-{stamp}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    new = sum(1 for c in jobs if not c["tracked"])
    print(f"\n{len(jobs)} unique jobs ({new} not tracked yet) -> {(OUT_DIR / f'search-{stamp}.md').relative_to(ROOT)}")
    return 0


PROFILE_URL = "https://www.naukri.com/mnjuser/profile"
BASE_PDF = ROOT / "resume" / "_base" / f"{OUT_BASENAME}.pdf"
UPLOAD_OK_RE = r"(successfully|uploaded|updated)"


def upload_profile_resume(pg, pdf: Path) -> bool:
    """Replace the resume on the user's Naukri profile with `pdf`. Returns True if Naukri confirmed it."""
    pg.goto(PROFILE_URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(pause(3.0, 5.0))
    if "login" in pg.url.lower():
        print("  ! not logged in to Naukri - log in in this window, then rerun.")
        return False
    inp = pg.locator("input#attachCV")
    if inp.count() == 0:  # fall back to any resume file input on the profile page
        inp = pg.locator('input[type="file"][accept*="pdf" i], input[type="file"][accept*="doc" i]')
    if inp.count() == 0:
        print("  ! could not find the resume upload field on your profile page - upload it by hand this time.")
        return False
    inp.first.set_input_files(str(pdf))
    try:
        pg.get_by_text(re.compile(UPLOAD_OK_RE, re.I)).first.wait_for(timeout=20000)
        print(f"  resume on your profile is now: {pdf.parent.name}/{pdf.name}")
        return True
    except Exception:  # noqa: BLE001
        print("  ? upload sent, but Naukri showed no confirmation - check the resume on your profile page.")
        return False


def cmd_apply(a) -> int:
    from playwright.sync_api import sync_playwright
    jobs = []
    # Status per folder from the tracker, so a job already applied to is never opened again by mistake.
    status_of = {}
    for r in read_csv():
        if r.get("folder"):
            status_of[str((ROOT / r["folder"]).resolve())] = r.get("status", "")
    for f in (Path(x) for x in a.folder):
        st = status_of.get(str(f.resolve()), "")
        if st and st not in ("Ready", "To apply") and not a.force:
            print(f"skip {f}: tracker status is {st!r} (use --force to open it anyway)")
            continue
        job = yaml.safe_load((f / "job.yaml").read_text(encoding="utf-8"))
        if job.get("ats") != "naukri":
            print(f"skip {f}: ats is {job.get('ats')!r}, not naukri (use tools/apply_ready.sh)")
            continue
        if not (f / f"{OUT_BASENAME}.pdf").exists():
            print(f"skip {f}: no {OUT_BASENAME}.pdf - build it first")
            continue
        jobs.append((f, job))
    if not jobs:
        return 1
    print("One job at a time: " + ("upload its tailored resume to your Naukri profile, then " if a.upload else "")
          + "open the job. You click Apply\nand answer the recruiter questions (from the folder's application_answers.md).\n")
    with sync_playwright() as p:
        state = {"ctx": None}

        def live_page():
            """A usable tab: you may close tabs (or the whole window) between jobs, or Naukri may open new ones."""
            ctx = state["ctx"]
            try:
                if ctx is not None:
                    open_pages = [x for x in ctx.pages if not x.is_closed()]
                    return open_pages[-1] if open_pages else ctx.new_page()
            except Exception:  # noqa: BLE001  (browser was closed)
                pass
            state["ctx"] = launch_persistent(p, str(PROFILE_DIR), headless=False)
            ctx = state["ctx"]
            return ctx.pages[0] if ctx.pages else ctx.new_page()

        def with_retry(step):
            """Run step(page); if the tab or browser got closed under us, get a fresh one and try once more."""
            try:
                return step(live_page())
            except Exception as e:  # noqa: BLE001
                if "closed" not in str(e).lower():
                    raise
                return step(live_page())

        try:
            for n, (f, job) in enumerate(jobs, 1):
                print(f"[{n}/{len(jobs)}] {job['company']} - {job['role']}")
                if a.upload:
                    with_retry(lambda pg: upload_profile_resume(pg, f / f"{OUT_BASENAME}.pdf"))

                def open_job(pg):
                    pg.goto(job["link"], wait_until="domcontentloaded", timeout=45000)
                    pg.wait_for_timeout(pause(1.5, 3.0))
                with_retry(open_job)
                input("  -> Click Apply in the browser (answer any questions), then press Enter here... ")
                ans = input(f"  Did you APPLY to {job['company']}? [y/N] ").strip().lower()
                if ans == "y":
                    subprocess.run([PY, str(ROOT / "tools" / "jobctl.py"), "track", str(f), "--status", "Applied"], check=False)
                else:
                    print("  left as Ready")
            if a.upload and not a.keep_resume and BASE_PDF.exists():
                print("\nPutting your general resume back on your profile (recruiters search profiles)...")
                with_retry(lambda pg: upload_profile_resume(pg, BASE_PDF))
        finally:
            try:
                if state["ctx"] is not None:
                    state["ctx"].close()
            except Exception:  # noqa: BLE001
                pass
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="read Naukri search results (visible window, not logged in)")
    s.add_argument("-k", "--keyword", action="append", required=True, help="search keywords; repeat for several")
    s.add_argument("--exp", type=int, default=1, help="years of experience filter (default 1)")
    s.add_argument("--remote", action="store_true", help="Work mode: Remote only")
    s.add_argument("-l", "--location", action="append", help="city filter, e.g. Bengaluru; repeat for several")
    s.add_argument("--age", type=int, default=7, help="posted in the last N days (default 7)")
    s.add_argument("--pages", type=int, default=2, help="result pages per keyword (max 3)")
    ap_ = sub.add_parser("apply", help="open job folders in your logged-in browser; you click Apply")
    ap_.add_argument("folder", nargs="+")
    ap_.add_argument("--no-upload", dest="upload", action="store_false",
                     help="don't upload each job's tailored resume to your Naukri profile first")
    ap_.add_argument("--keep-resume", action="store_true",
                     help="leave the last tailored resume on your profile instead of restoring resume/_base")
    ap_.add_argument("--force", action="store_true",
                     help="open folders even if the tracker says Applied/Skip/Closed etc.")
    a = ap.parse_args()
    if a.cmd == "search":
        a.pages = max(1, min(a.pages, 3))
        return cmd_search(a)
    return cmd_apply(a)


if __name__ == "__main__":
    sys.exit(main())
