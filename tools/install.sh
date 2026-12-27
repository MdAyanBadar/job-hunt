#!/usr/bin/env bash
# One-time setup: Python venv + packages + Chromium for Playwright, then a health check.
#   tools/install.sh
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON=${PYTHON:-python3}
if [[ ! -d .venv ]]; then
  echo "Creating .venv with $($PYTHON --version)"
  $PYTHON -m venv .venv
fi
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt
.venv/bin/playwright install chromium || echo "(Playwright could not download Chromium; a system Chrome/Chromium will be used if present)"

if ! command -v pdflatex >/dev/null; then
  cat <<'MSG'

pdflatex is not installed. It turns resumes into PDFs. Install TeX Live:
  Debian/Ubuntu:  sudo apt install texlive-latex-extra texlive-fonts-recommended
  Fedora:         sudo dnf install texlive-scheme-medium
  macOS:          brew install --cask mactex-no-gui
MSG
fi

.venv/bin/python tools/jobctl.py doctor || true
echo
echo "Next: open Claude Code in this folder and run  /setup path/to/your_resume.pdf"
