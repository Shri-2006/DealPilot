"""Test isolation: no real network, no credentials, no .env leakage."""

from __future__ import annotations

import os
import urllib.request

import pytest

# Set before any test imports app.py: python-dotenv never overrides variables that
# already exist (even empty ones), so a developer's real .env cannot leak a key
# into the test run.
for _name in ("ADAPTION_API_KEY", "ADAPTION_MODEL", "ADAPTION_BASE_URL", "DEALPILOT_MODE"):
    os.environ[_name] = ""


@pytest.fixture(autouse=True)
def _isolate_environment(monkeypatch):
    for name in ("ADAPTION_API_KEY", "ADAPTION_MODEL", "ADAPTION_BASE_URL", "DEALPILOT_MODE", "DEALPILOT_MAX_LIVE_CALLS"):
        monkeypatch.setenv(name, "")

    def _blocked(*args, **kwargs):  # pragma: no cover - only fires on a test bug
        raise AssertionError("A test attempted real network access (urlopen).")

    monkeypatch.setattr(urllib.request, "urlopen", _blocked)
    yield
