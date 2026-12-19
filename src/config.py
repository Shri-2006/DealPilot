"""Runtime configuration helpers (environment-driven, no secrets returned)."""

from __future__ import annotations

import os
from enum import Enum


class AppMode(str, Enum):
    """Application mode. The three modes are never blended in the UI."""

    LOCAL = "local"  # deterministic local analysis (default, no external calls)
    LIVE = "live"  # Adaption AI on explicit request, local fallback on failure
    DEMO = "demo"  # bundled mock analyses for the bundled dataset only


MODE_DESCRIPTIONS = {
    AppMode.LOCAL: "Real rule-based analysis of the email text. No external API calls.",
    AppMode.LIVE: "Adaption AI analysis on request (guard-railed); local engine is the fallback.",
    AppMode.DEMO: "Pre-written mock analyses for the 40 bundled emails only — not real analysis.",
}


def parse_mode(value: str | None) -> AppMode:
    """Parse ``DEALPILOT_MODE``; unknown or empty values fall back to LOCAL."""
    try:
        return AppMode((value or "local").strip().lower())
    except ValueError:
        return AppMode.LOCAL


def get_mode() -> AppMode:
    return parse_mode(os.getenv("DEALPILOT_MODE"))


def max_live_calls() -> int:
    """Per-session cap on live (billable) inference calls."""
    try:
        return max(0, min(200, int(os.getenv("DEALPILOT_MAX_LIVE_CALLS", "25"))))
    except ValueError:
        return 25
