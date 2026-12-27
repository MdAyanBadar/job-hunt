"""Shared paths and settings for the job-hunt tools."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "profile.yaml"
STARTER = ROOT / "starter"


def load_profile_dict() -> dict:
    if not PROFILE.exists():
        raise SystemExit("ERROR: profile.yaml not found. Run `/setup` in Claude Code, or "
                         "`.venv/bin/python tools/jobctl.py init` and edit profile.yaml.")
    with open(PROFILE, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def out_basename(profile: dict | None = None) -> str:
    """File name (without extension) for every built resume.

    Set `header.resume_filename` in profile.yaml to choose it; otherwise it is <First>_<Last>_Resume.
    """
    try:
        h = (profile if profile is not None else load_profile_dict()).get("header") or {}
    except SystemExit:
        return "Resume"
    name = h.get("resume_filename")
    if not name:
        name = re.sub(r"[^A-Za-z0-9]+", "_", str(h.get("name") or "")).strip("_")
        name = f"{name}_Resume" if name else "Resume"
    return name
