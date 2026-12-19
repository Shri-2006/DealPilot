"""Streamlit AppTest checks for the real frontend wiring (no network, mocked HTTP)."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.data_loader import load_creator_profile, load_emails
from src.models import AnalysisSource, EmailCategory
from src.prioritizer import analyze_local
from tests import fixtures as fx

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def run_app(monkeypatch=None, mode: str = "") -> AppTest:
    if monkeypatch is not None:
        monkeypatch.setenv("DEALPILOT_MODE", mode)
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def md(at: AppTest) -> str:
    return "\n".join(m.value for m in at.markdown)


def click(at: AppTest, label: str = "", key: str = "") -> AppTest:
    btn = at.button(key=key) if key else next(b for b in at.button if b.label == label)
    btn.click().run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def captions(at: AppTest) -> str:
    return "\n".join(c.value for c in at.caption)


def test_app_boots_in_local_mode_with_all_40_emails(monkeypatch):
    at = run_app(monkeypatch)
    assert "LOCAL MODE" in md(at)
    assert len(at.session_state["emails"]) == 40
    assert "Showing 40 of 40 messages" in captions(at)
    assert all(a.source == AnalysisSource.LOCAL for a in at.session_state["local_analyses"].values())


def test_dashboard_numbers_reflect_real_analysis(monkeypatch):
    at = run_app(monkeypatch)
    emails = load_emails()
    profile = load_creator_profile()
    analyses = [analyze_local(e, profile) for e in emails]
    flagged = sum(1 for a in analyses if a.priority.value == "flagged" or a.risk.level.value in ("high", "critical"))
    text = md(at)
    assert "Total Emails" in text and "Flagged Messages" in text
    assert f'<div class="dp-kpi-value">{flagged}</div>' in text
    assert "Guaranteed fees only" in text  # money types are not blended


def test_search_and_filters(monkeypatch):
    at = run_app(monkeypatch)
    at.text_input(key="search_query").set_value("kestrel").run()
    assert "Showing 2 of 40 messages" in captions(at)
    at.text_input(key="search_query").set_value("zzz-no-such-text").run()
    assert any("No messages match" in i.value for i in at.info)
    at.text_input(key="search_query").set_value("").run()
    expected = sum(
        1 for e in load_emails() if analyze_local(e, load_creator_profile()).category == EmailCategory.SUSPICIOUS_OFFER
    )
    at.selectbox(key="category_filter").set_value("suspicious_offer").run()
    assert f"Showing {expected} of 40 messages" in captions(at)
    assert not at.exception


def test_selecting_an_email_updates_analysis_and_reply(monkeypatch):
    at = run_app(monkeypatch)
    click(at, key="select_email_001")
    click(at, key="select_email_003")
    assert at.session_state["selected_email_id"] == "email_003"
    assert "Luma PodMic Mini" in md(at)
    luma_draft = at.text_area(key="draft_body_email_003__local").value
    assert luma_draft.startswith("Hi Nadia,") and "Luma Audio" in luma_draft
    click(at, key="select_email_001")
    kestrel_draft = at.text_area(key="draft_body_email_001__local").value
    assert kestrel_draft.startswith("Hi Claire,") and "Kestrel Note" in kestrel_draft
    assert "Luma" not in kestrel_draft  # drafts never leak between emails
    click(at, key="select_email_003")  # and the first draft is still there
    assert at.text_area(key="draft_body_email_003__local").value == luma_draft


def test_user_edits_survive_switching_emails(monkeypatch):
    at = run_app(monkeypatch)
    assert at.session_state["selected_email_id"] == "email_003"
    at.text_area(key="draft_body_email_003__local").set_value("MY EDITED DRAFT").run()
    click(at, key="select_email_001")
    click(at, key="select_email_003")
    assert at.text_area(key="draft_body_email_003__local").value == "MY EDITED DRAFT"


def test_suspicious_email_gets_warning_not_enthusiastic_draft(monkeypatch):
    at = run_app(monkeypatch)
    click(at, key="select_email_031")
    assert at.text_area(key="draft_body_email_031__local").value == ""
    assert any("do not reply" in w.value.lower() for w in at.warning)


def test_custom_email_gets_real_analysis(monkeypatch):
    at = run_app(monkeypatch)
    at.text_input(key="custom_sender_name").set_value(fx.UPFRONT_PAYMENT["sender_name"])
    at.text_input(key="custom_sender_email").set_value(fx.UPFRONT_PAYMENT["sender_email"])
    at.text_input(key="custom_subject").set_value(fx.UPFRONT_PAYMENT["subject"])
    at.text_area(key="custom_body").set_value(fx.UPFRONT_PAYMENT["body"])
    # Submit all pending form changes together, as the browser does.
    click(at, label="Analyze Email")
    result = at.session_state["custom_analysis"]
    assert result.category == EmailCategory.SUSPICIOUS_OFFER and result.source == AnalysisSource.LOCAL
    assert at.session_state["custom_email"].id.startswith("custom_")


def test_custom_email_legit_offer_and_unseen_content(monkeypatch):
    at = run_app(monkeypatch)
    at.text_input(key="custom_subject").set_value(fx.UNSEEN["subject"])
    at.text_area(key="custom_body").set_value(fx.UNSEEN["body"])
    # Submit all pending form changes together, as the browser does.
    click(at, label="Analyze Email")
    result = at.session_state["custom_analysis"]
    assert result.category == EmailCategory.PAID_SPONSORSHIP
    assert result.deal_details.estimated_value_usd == 1250


def test_empty_custom_input_is_handled(monkeypatch):
    at = run_app(monkeypatch)
    click(at, label="Analyze Email")
    assert any("at least a subject" in w.value for w in at.warning)
    assert at.session_state["custom_analysis"] is None


def test_demo_mode_is_clearly_labelled(monkeypatch):
    at = run_app(monkeypatch)
    at.radio(key="mode").set_value("demo").run()
    assert not at.exception
    assert "DEMO MODE" in md(at) and "mock data" in md(at).lower()
    assert "DEMO · mock data, not a real analysis" in md(at)
    # custom emails are not "analysed" with mock data in demo mode
    assert any("Demo mode only contains" in i.value for i in at.info)


def test_live_mode_without_credentials_degrades_cleanly(monkeypatch):
    at = run_app(monkeypatch, mode="live")
    assert "LIVE MODE" in md(at)
    assert any("Live AI unavailable" in i.value for i in at.info)
    assert at.session_state["live_calls"] == 0
    assert all(a.source == AnalysisSource.LOCAL for a in at.session_state["local_analyses"].values())


def _fake_live_urlopen(counter: list):
    def fake(req, timeout=None):
        counter.append(req.full_url)
        content = json.dumps(
            {
                "category": "ambiguous_offer",
                "category_explanation": "Vague interest, no terms.",
                "summary": "Vague interest.",
                "deal": {},
                "risk_level": "none",
                "risk_flags": [],
                "evidence": {},
            }
        )
        body = json.dumps({"model": "m", "choices": [{"message": {"role": "assistant", "content": content}}]}).encode()

        class R:
            def read(self, n=-1):
                return body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        return R()

    return fake


def test_live_mode_makes_no_calls_until_explicit_click_and_caches(monkeypatch):
    monkeypatch.setenv("ADAPTION_API_KEY", "sk-test-not-real")
    monkeypatch.setenv("ADAPTION_MODEL", "test-model")
    calls: list = []
    monkeypatch.setattr(urllib.request, "urlopen", _fake_live_urlopen(calls))
    at = run_app(monkeypatch, mode="live")
    # startup, search, selection, tone change: all local
    at.text_input(key="search_query").set_value("a").run()
    at.text_input(key="search_query").set_value("").run()
    click(at, key="select_email_005")
    assert calls == []
    selected = at.session_state["selected_email_id"]
    click(at, key=f"live_btn_{selected}")
    assert len(calls) == 1 and calls[0].endswith("/chat/completions")
    assert at.session_state["live_calls"] == 1 and len(at.session_state["live_cache"]) == 1
    assert "LIVE · " in md(at)  # result labelled as live
    # further reruns / navigation do not trigger more inference
    click(at, key="select_email_001")
    click(at, key="select_email_005")
    assert len(calls) == 1
    assert "sk-test-not-real" not in md(at)  # key never rendered
