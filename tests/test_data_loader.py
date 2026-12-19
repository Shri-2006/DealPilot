"""Unit tests for DealPilot JSON data loading and validation."""

from __future__ import annotations

import json
from pathlib import Path

from src.data_loader import (
    DEFAULT_EMAILS_PATH,
    load_creator_profile,
    load_demo_analyses,
    load_emails,
)
from src.models import EmailMessage

FORBIDDEN_LABEL_KEYS = {
    "category",
    "expected_category",
    "label",
    "priority",
    "risk_level",
    "risk_score",
    "is_scam",
    "is_spam",
}


def test_load_all_40_synthetic_emails() -> None:
    emails = load_emails()
    assert len(emails) == 40
    assert all(isinstance(e, EmailMessage) for e in emails)
    ids = [e.id for e in emails]
    assert len(ids) == len(set(ids)), "Email IDs must be unique"


def test_raw_emails_contain_no_expected_labels() -> None:
    raw = json.loads(DEFAULT_EMAILS_PATH.read_text(encoding="utf-8"))
    for entry in raw:
        overlap = FORBIDDEN_LABEL_KEYS.intersection(entry.keys())
        assert not overlap, f"Email {entry.get('id')} leaks labels: {overlap}"


def test_synthetic_emails_use_reserved_example_domains() -> None:
    emails = load_emails()
    allowed_suffixes = (".example.com", ".example.org", ".example.net", ".example.invalid")
    for email in emails:
        assert email.sender_email.lower().endswith(allowed_suffixes), (
            f"Unexpected non-example domain in {email.id}: {email.sender_email}"
        )


def test_load_creator_profile() -> None:
    profile = load_creator_profile()
    assert profile is not None
    assert profile.creator_name == "Maya Lin"
    assert len(profile.platforms) >= 3
    assert profile.indicative_rates_usd


def test_load_demo_analyses_matches_emails() -> None:
    emails = load_emails()
    analyses = load_demo_analyses()
    assert len(analyses) == 40
    for email in emails:
        assert email.id in analyses
        assert analyses[email.id].is_demo_mock is True


def test_missing_file_returns_empty_gracefully(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.json"
    assert load_emails(missing) == []
    assert load_creator_profile(missing) is None
    assert load_demo_analyses(missing) == {}


def test_missing_optional_fields_do_not_crash(tmp_path: Path) -> None:
    sample_file = tmp_path / "partial_emails.json"
    payload = [
        {"id": "partial_1"},
        {"id": "partial_2", "subject": "Hello only"},
        {"subject": "Missing id should be skipped"},
    ]
    sample_file.write_text(json.dumps(payload), encoding="utf-8")

    emails = load_emails(sample_file)
    assert len(emails) == 2
    assert emails[0].sender_name == "Unknown Sender"
    assert emails[1].body == ""
