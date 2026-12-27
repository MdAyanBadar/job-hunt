"""Shared Playwright launcher: bundled Chromium if installed, else the system Chrome/Chromium."""
from __future__ import annotations

import shutil

SYSTEM_BROWSERS = ["chromium", "google-chrome", "chromium-browser", "google-chrome-stable"]


def launch(p, headless: bool = True):
    try:
        return p.chromium.launch(headless=headless)
    except Exception:  # bundled browser missing or mismatched
        pass
    for name in SYSTEM_BROWSERS:
        exe = shutil.which(name)
        if exe:
            return p.chromium.launch(headless=headless, executable_path=exe)
    raise RuntimeError("No Chromium found. Run: .venv/bin/playwright install chromium")


def launch_persistent(p, user_data_dir: str, headless: bool = False):
    kw = dict(headless=headless, viewport=None, accept_downloads=False)
    try:
        return p.chromium.launch_persistent_context(user_data_dir, **kw)
    except Exception:
        pass
    for name in SYSTEM_BROWSERS:
        exe = shutil.which(name)
        if exe:
            return p.chromium.launch_persistent_context(user_data_dir, executable_path=exe, **kw)
    raise RuntimeError("No Chromium found. Run: .venv/bin/playwright install chromium")
