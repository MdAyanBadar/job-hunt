#!/usr/bin/env bash
# Open each "Ready" job's application form, auto-filled, one at a time (highest fit first).
# For each one: review every field, fill in the "YOU FILL" items, click Submit yourself, then close the window.
# The script then asks whether you submitted it, and only marks the job Applied if you answer y.
#
#   tools/apply_ready.sh                      # all Ready jobs whose form can be auto-filled
#   tools/apply_ready.sh resume/BJAK ...      # just these folders
#   tools/apply_ready.sh --list               # show what would open, then exit
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python

list_only=0
folders=()
for a in "$@"; do
  if [[ $a == --list ]]; then list_only=1; else folders+=("$a"); fi
done

if [[ ${#folders[@]} -eq 0 ]]; then
  mapfile -t folders < <($PY - <<'EOF'
import csv, pathlib, yaml
AUTO = {"ashby", "greenhouse", "lever", "workable", "smartrecruiters"}
for r in csv.DictReader(open("jobs/job-tracker.csv", encoding="utf-8")):
    f = r.get("folder")
    if r.get("status") != "Ready" or not f or not (pathlib.Path(f) / "job.yaml").exists():
        continue
    job = yaml.safe_load(open(pathlib.Path(f) / "job.yaml")) or {}
    if job.get("ats") in AUTO:
        print(f)
EOF
)
fi

if [[ ${#folders[@]} -eq 0 ]]; then echo "No Ready jobs with an auto-fillable form."; exit 0; fi

for f in "${folders[@]}"; do
  echo
  echo "================ $f"
  if [[ -f $f/application_answers.md ]]; then
    echo "Things only you can answer:"
    grep -E 'YOU (FILL|tick)' "$f/application_answers.md" | sed 's/^/   /' || true
  fi
  [[ $list_only -eq 1 ]] && continue
  $PY tools/prefill.py "$f" || echo "(prefill exited with an error; you can still apply manually)"
  read -r -p "Did you SUBMIT the application for $f? [y/N] " ans
  if [[ ${ans:-} =~ ^[Yy] ]]; then
    $PY tools/jobctl.py track "$f" --status Applied
  else
    echo "Left as Ready."
  fi
done
