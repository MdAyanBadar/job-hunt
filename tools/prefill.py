#!/usr/bin/env python3
"""prefill: open a job application form, fill what we know, upload the resume, and STOP.

It NEVER clicks submit. You review the form and click Submit yourself.

  .venv/bin/python tools/prefill.py resume/<Folder>            # headed browser, waits until you close it
  .venv/bin/python tools/prefill.py resume/<Folder> --url URL  # override job.yaml apply_url
  .venv/bin/python tools/prefill.py resume/<Folder> --headless --no-wait   # dry run, report only

Values come from profile.yaml (header) and job.yaml `form_answers`:
  form_answers:
    - {match: "notice period", value: "30 days"}          # regex on the field's label
    - {match: "authori[sz]ed to work", value: "Yes"}      # radios / selects pick the option whose text matches
A report of filled fields and still-empty REQUIRED fields is written to <Folder>/prefill_report.json.
The browser profile persists in ~/.cache/job-hunt-browser, so site logins are remembered.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import yaml

sys.path.insert(0, str(Path(__file__).parent))
from browser import launch, launch_persistent  # noqa: E402
from config import ROOT, out_basename  # noqa: E402

OUT_BASENAME = out_basename()
USER_DATA = Path.home() / ".cache" / "job-hunt-browser"

# JS: tag every visible form control with data-jh-idx and describe it.
SCAN_JS = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return (r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none') || el.type === 'file'; };
  const txt = el => (el ? (el.innerText || el.textContent || '') : '').replace(/\s+/g, ' ').trim();
  const labelOf = el => {
    let parts = [];
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l) parts.push(txt(l)); }
    const anc = el.closest('label'); if (anc) parts.push(txt(anc));
    const lb = el.getAttribute('aria-labelledby');
    if (lb) lb.split(/\s+/).forEach(id => { const n = document.getElementById(id); if (n) parts.push(txt(n)); });
    const hasRealLabel = parts.join('').length >= 2 || !!el.getAttribute('aria-label');
    ['aria-label', 'placeholder', 'name', 'id', 'data-qa', 'autocomplete'].forEach(a => { const v = el.getAttribute(a); if (v) parts.push(v); });
    if (!hasRealLabel) {           // no <label>: use the nearest container text (Lever/Ashby custom questions)
      let c = el.parentElement;
      for (let i = 0; i < 3 && c; i++, c = c.parentElement) { const t = txt(c); if (t && t.length < 300) { parts.push(t); break; } }
    }
    return parts.join(' | ').slice(0, 400);
  };
  const groupQuestion = el => {
    const fs = el.closest('fieldset'); if (fs) { const lg = fs.querySelector('legend'); if (lg) return txt(lg); }
    let c = el.parentElement;
    for (let i = 0; i < 4 && c; i++, c = c.parentElement) {
      const t = txt(c); if (c.querySelectorAll('input[type=radio],input[type=checkbox]').length > 1 && t.length < 500) return t;
    }
    return '';
  };
  const out = [];
  document.querySelectorAll('input, textarea, select').forEach((el, i) => {
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset', 'search'].includes(type) || el.disabled || !vis(el)) return;
    if (!el.hasAttribute('data-jh-idx')) { window.__jhNext = (window.__jhNext || 0) + 1; el.setAttribute('data-jh-idx', 'j' + window.__jhNext); }
    const lab = labelOf(el);
    out.push({
      idx: el.getAttribute('data-jh-idx'), tag: el.tagName.toLowerCase(), type, name: el.name || '', label: lab,
      question: (type === 'radio' || type === 'checkbox') ? groupQuestion(el) : '',
      combo: el.getAttribute('role') === 'combobox' || !!el.getAttribute('aria-autocomplete') || el.getAttribute('aria-haspopup') === 'listbox',
      required: el.required || el.getAttribute('aria-required') === 'true' || /[*✱]\s*$|[*✱]\s*\|/.test(lab),
      value: el.type === 'file' ? (el.files.length ? el.files[0].name : '') : (el.type === 'checkbox' || el.type === 'radio') ? (el.checked ? 'checked' : '') : (el.value || ''),
      options: el.tagName === 'SELECT' ? Array.from(el.options).map(o => o.text.trim()) : [],
    });
  });
  return out;
}
"""

SUBMIT_GUARD_JS = r"""
() => { if (window.__jhGuard) return; window.__jhGuard = true;
  const b = document.createElement('div');
  b.textContent = 'Auto-filled by prefill.py. Review every field, then click Submit yourself.';
  b.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:2147483647;background:#1F5E7A;color:#fff;font:14px sans-serif;padding:6px 12px;text-align:center;pointer-events:none';
  document.documentElement.appendChild(b); }
"""


def load_yaml(p: Path):
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}


def build_rules(profile: dict, job: dict) -> list[tuple[re.Pattern, str, str]]:
    h = profile["header"]
    links = {l["label"].lower(): l["url"] for l in h.get("links", [])}
    rules: list[tuple[re.Pattern, str, str]] = []
    # job-specific answers win
    for fa in job.get("form_answers") or []:
        rules.append((re.compile(fa["match"], re.I), str(fa["value"]), f"form_answers:{fa['match']}"))
    R = lambda pat: re.compile(pat, re.I)  # noqa: E731
    rules += [
        (R(r"first[\s_-]*name|given[\s_-]*name|\bfname\b"), h.get("first_name", ""), "first_name"),
        (R(r"last[\s_-]*name|surname|family[\s_-]*name|\blname\b"), h.get("last_name", ""), "last_name"),
        (R(r"e-?mail"), h["email"], "email"),
        (R(r"phone|mobile|contact[\s_-]*number|\btel\b"), h["phone"], "phone"),
        (R(r"linked[\s_-]*in"), links.get("linkedin", ""), "linkedin"),
        (R(r"git[\s_-]*hub"), links.get("github", ""), "github"),
        (R(r"portfolio|personal[\s_-]*(web)?site|website|other[\s_-]*url|urls\[other\]"), links.get("portfolio", ""), "portfolio"),
        (R(r"current[\s_-]*(company|employer)|^org$|\borg\b|organi[sz]ation"), h.get("current_company", ""), "current_company"),
        (R(r"current[\s_-]*(job[\s_-]*)?(title|role|designation)"), h.get("current_title", ""), "current_title"),
        (R(r"^(current[\s_-]*)?(location|city)\b|\blocation\b"), h.get("location", ""), "location"),
        (R(r"(^|\|\s*)(full[\s_-]*)?name\b|your[\s_-]*name|candidate[\s_-]*name|_systemfield_name"), h["name"], "full_name"),
    ]
    # user-confirmed standard answers (profile.yaml application_defaults); null = not given, never guessed
    d = profile.get("application_defaults") or {}
    rules += [
        (R(r"notice[\s_-]*period|how soon can you (join|start)|joining time"), d.get("notice_period") or "", "notice_period"),
        (R(r"nationality|citizenship"), d.get("nationality") or "", "nationality"),
        (R(r"current[\s_-]*(ctc|salary|compensation)"), d.get("current_ctc") or "", "current_ctc"),
        (R(r"expected[\s_-]*(ctc|salary|compensation)|salary[\s_-]*expectation"), d.get("expected_ctc") or "", "expected_ctc"),
    ]
    return rules


EXCLUDE_NAME = re.compile(r"company|employer|referr|school|university|manager|reference|emergency|user[\s_-]*name", re.I)


# A bare Yes/No answer must only select an option that says exactly Yes/No: forms sometimes offer options such as
# "Yes, I have experience on <product>", which would add a claim the user never made.
BARE_ANSWER = {"yes", "no", "true", "false"}


def exact_only(val: str) -> bool:
    return val.strip().lower() in BARE_ANSWER


def same_text(a: str, b: str) -> bool:
    return a.strip().rstrip(".").lower() == b.strip().rstrip(".").lower()


YES_NO_QUESTION = re.compile(r"^\s*(are|do|does|did|will|would|have|has|is|can|could)\s+you\b", re.I)


def choose(field: dict, rules) -> tuple[str, str] | None:
    lab = field["label"]
    yes_no = bool(YES_NO_QUESTION.search(lab))
    for pat, val, src in rules:
        if not val:
            continue
        # yes/no questions ("Are you subject to agreements with your current employer?") must not get
        # profile values like the company name; only explicit job-specific form_answers may fill them
        if yes_no and not src.startswith("form_answers"):
            continue
        if src == "full_name" and (EXCLUDE_NAME.search(lab) or re.search(r"first|last", lab, re.I)):
            continue
        if src == "location" and re.search(r"relocat|willing", lab, re.I):
            continue
        if pat.search(lab):
            return val, src
    return None


def guess_apply_url(url: str) -> str:
    u = urlsplit(url)
    host = u.netloc.lower()
    if host.endswith("lever.co") and not u.path.rstrip("/").endswith("/apply"):
        return url.split("?")[0].rstrip("/") + "/apply"
    if host.endswith("ashbyhq.com") and not u.path.rstrip("/").endswith("/application"):
        return url.split("?")[0].rstrip("/") + "/application"
    return url


def fill_frame(frame, rules, resume: Path, cover: Path | None, report: dict):
    fields = frame.evaluate(SCAN_JS)
    radios_done = set()
    combos_done: set[str] = set()
    i = 0
    while i < len(fields):
        f = fields[i]
        i += 1
        loc = frame.locator(f'[data-jh-idx="{f["idx"]}"]')
        try:
            if f["type"] == "file":
                if f["value"]:
                    continue
                lab = f["label"].lower()
                if re.search(r"autofill|auto-fill|parse your", lab):
                    continue  # ATS resume parsers overwrite fields we fill; upload to the real Resume field only
                if re.search(r"cover", lab):
                    if cover:
                        loc.set_input_files(str(cover))
                        report["filled"].append({"field": f["label"][:80], "source": "cover_letter", "value": cover.name})
                    continue
                files_total = sum(1 for x in fields if x["type"] == "file" and not re.search(r"autofill|auto-fill", x["label"], re.I))
                if re.search(r"resume|cv|curriculum", lab) or files_total == 1:
                    loc.set_input_files(str(resume))
                    report["filled"].append({"field": f["label"][:80], "source": "resume", "value": resume.name})
                continue
            if f["type"] in ("radio", "checkbox"):
                q = f["question"] or f["label"]
                key = (q, f["name"])
                if key in radios_done:
                    continue
                for pat, val, src in rules:
                    if src.startswith("form_answers") and pat.search(q):
                        opts = [x for x in fields if x["type"] == f["type"] and x["name"] == f["name"] and (x["question"] or x["label"]) == q]
                        for o in opts:
                            hit = same_text(o["label"].split(" |")[0], val) if exact_only(val) else \
                                re.search(rf"(^|\W){re.escape(val)}(\W|$)", o["label"], re.I)
                            if hit:
                                frame.locator(f'[data-jh-idx="{o["idx"]}"]').check(force=True)
                                report["filled"].append({"field": q[:80], "source": src, "value": val})
                                radios_done.add(key)
                                break
                        break
                continue
            if f["value"]:
                continue  # never overwrite what is already there
            pick = choose(f, rules)
            if not pick:
                continue
            val, src = pick
            if f["tag"] == "select":
                opt = next((o for o in f["options"] if same_text(o, val)), None)
                if opt is None and not exact_only(val):
                    opt = next((o for o in f["options"] if val.lower() in o.lower()), None)
                if not opt:
                    continue
                loc.select_option(label=opt)
                val = opt
            elif f.get("combo"):
                loc.click()
                loc.fill(val)
                frame.wait_for_timeout(1200)
                opts = frame.locator('[role="option"]')
                texts = [t.strip() for t in opts.all_inner_texts()]
                v = val.lower()
                best = next((i for i, t in enumerate(texts) if same_text(t, v)), None)
                if best is None and not exact_only(val):
                    best = next((i for i, t in enumerate(texts) if re.match(rf"{re.escape(v)}(\W|$)", t.lower())), None)
                if best is None and not exact_only(val):
                    best = next((i for i, t in enumerate(texts) if re.search(rf"(^|\W){re.escape(v)}(\W|$)", t.lower())), None)
                if best is not None:
                    val = texts[best] or val
                    opts.nth(best).click()
                else:
                    loc.press("Escape")
                    report["errors"].append({"field": f["label"][:80], "error": f"no dropdown option matched {val!r}",
                                             "options_seen": texts[:10]})
                    continue
                combos_done.add(f["idx"])
            else:
                loc.fill(val)
            report["filled"].append({"field": f["label"][:80], "source": src, "value": val[:80]})
        except Exception as e:  # noqa: BLE001
            # React forms re-render after a dropdown is used and drop our data-jh-idx tags: rescan once and retry
            if "Timeout" in str(e) and not f.get("_retried"):
                fresh = frame.evaluate(SCAN_JS)
                same = [x for x in fresh if x["label"] == f["label"] and x["type"] == f["type"] and not x["value"]]
                if same:
                    retry = dict(same[0], _retried=True)
                    fields.append(retry)
                    continue
                if any(x["field"].split(" |")[0] == f["label"].split(" |")[0] for x in report["filled"]):
                    continue  # a twin of a field we already filled (e.g. a dropdown's hidden input) vanished: fine
            report["errors"].append({"field": f["label"][:80], "error": str(e)[:200]})

    # read back: what is still empty but required?
    after = frame.evaluate(SCAN_JS)
    seen_groups = set()
    for f in after:
        if not f["required"]:
            continue
        if f["type"] in ("radio", "checkbox"):
            key = (f["question"] or f["label"], f["name"])
            if key in seen_groups:
                continue
            seen_groups.add(key)
            group = [x for x in after if x["name"] == f["name"] and x["type"] == f["type"]]
            if not any(x["value"] for x in group):
                report["required_unfilled"].append({"field": (f["question"] or f["label"])[:300], "type": f["type"],
                                                    "options": [x["label"][:60] for x in group]})
        elif not f["value"] and f["idx"] not in combos_done:
            report["required_unfilled"].append({"field": f["label"][:300], "type": f["type"], "options": f["options"][:30]})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--url")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--no-wait", action="store_true", help="close right after filling (for dry runs)")
    a = ap.parse_args()

    folder = Path(a.folder)
    if not folder.is_absolute():
        folder = ROOT / folder
    profile = load_yaml(ROOT / "profile.yaml")
    job = load_yaml(folder / "job.yaml")
    resume = folder / f"{OUT_BASENAME}.pdf"
    if not resume.exists():
        sys.exit(f"ERROR: {resume} not found. Build the resume first.")
    cover = next((folder / n for n in ("cover_letter.pdf",) if (folder / n).exists()), None)
    url = guess_apply_url(a.url or job.get("apply_url") or job.get("link") or "")
    if not url:
        sys.exit("ERROR: no apply_url/link in job.yaml and no --url given")

    from playwright.sync_api import sync_playwright
    rules = build_rules(profile, job)
    report = {"url": url, "filled": [], "required_unfilled": [], "errors": [], "submitted": False}
    with sync_playwright() as p:
        if a.headless:
            browser = launch(p, headless=True)
            ctx = browser.new_context()
        else:
            USER_DATA.mkdir(parents=True, exist_ok=True)
            ctx = launch_persistent(p, str(USER_DATA), headless=False)
            browser = None
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.set_default_timeout(8000)
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:  # noqa: BLE001
            pass
        for frame in page.frames:
            try:
                fill_frame(frame, rules, resume, cover, report)
            except Exception as e:  # noqa: BLE001
                report["errors"].append({"frame": frame.url[:120], "error": str(e)[:200]})
        try:
            page.evaluate(SUBMIT_GUARD_JS)
        except Exception:  # noqa: BLE001
            pass

        (folder / "prefill_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Opened {url}")
        print(f"Filled {len(report['filled'])} field(s):")
        for f in report["filled"]:
            print(f"  - {f['field'][:60]!r} <- {f['source']}: {f['value']}")
        if report["required_unfilled"]:
            print(f"\nREQUIRED fields still empty ({len(report['required_unfilled'])}):")
            for f in report["required_unfilled"]:
                print(f"  - [{f['type']}] {f['field'][:120]}" + (f"  options={f['options'][:8]}" if f["options"] else ""))
        if report["errors"]:
            print(f"\n{len(report['errors'])} field error(s); see prefill_report.json")
        if not report["filled"]:
            print("\nNothing was filled: this may be a login wall, a multi-step portal (Workday, Naukri, LinkedIn), "
                  "or the form is behind an 'Apply' button. Click through to the form and rerun with --url <form URL>.")
        print(f"\nReport: {folder / 'prefill_report.json'}")
        if a.no_wait:
            ctx.close()
            if browser:
                browser.close()
            return
        print("\n>>> Review every field in the browser, then click SUBMIT YOURSELF. Close the window when done. <<<")
        try:
            page.wait_for_event("close", timeout=0)
        except Exception:  # noqa: BLE001
            pass
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    main()
