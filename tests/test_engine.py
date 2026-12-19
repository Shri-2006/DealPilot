"""Tests for the deterministic LOCAL analysis engine.

Fixtures live in tests/fixtures.py and were written independently of
data/demo_analysis.json — expected values here are asserted from the email text,
never read from the demo mock data.
"""

from __future__ import annotations

import json

import pytest

from src import data_loader
from src.classifier import classify_email
from src.data_loader import load_creator_profile, load_emails
from src.exporter import export_analyses_json
from src.models import (
    AnalysisSource,
    CreatorProfile,
    DealDetails,
    EmailAnalysis,
    EmailCategory,
    EmailMessage,
    PriorityLevel,
    RiskAssessment,
    RiskLevel,
    ReplyTone,
)
from src.prioritizer import analyze_email, analyze_local, calculate_priority
from src.readiness import assess_readiness
from src.reply_generator import generate_reply
from tests import fixtures as fx
from ui.components import compute_dashboard_metrics


@pytest.fixture(scope="module")
def profile() -> CreatorProfile:
    p = load_creator_profile()
    assert p is not None
    return p


def an(fixture, profile=None) -> EmailAnalysis:
    return analyze_local(EmailMessage(**fixture), profile)


# --- 1-6: opportunity extraction ------------------------------------------------


def test_legitimate_paid_sponsorship(profile):
    a = an(fx.PAID_SPONSORSHIP, profile)
    d = a.deal_details
    assert a.category == EmailCategory.PAID_SPONSORSHIP
    assert d.estimated_value_usd == 4800
    assert d.brand_name == "Aurora Lighting"
    assert len(d.deliverables) >= 2
    assert any("March 12, 2027" in x for x in d.deadlines)
    assert d.payment_terms and "Net-30" in d.payment_terms
    assert d.exclusivity and "No exclusivity" in d.exclusivity
    assert a.risk.level == RiskLevel.NONE
    assert a.priority in (PriorityLevel.HIGH, PriorityLevel.MEDIUM)
    assert "$4,800" in d.evidence["compensation"]
    assert a.source == AnalysisSource.LOCAL and not a.is_demo_mock


def test_product_gifting_without_cash(profile):
    a = an(fx.GIFTING_ONLY, profile)
    d = a.deal_details
    assert a.category == EmailCategory.PRODUCT_GIFTING
    assert d.estimated_value_usd is None  # retail value is NOT cash
    assert d.product_value_usd == 60
    assert d.compensation_type == "product_only"


def test_affiliate_only_commission(profile):
    a = an(fx.AFFILIATE_ONLY, profile)
    assert a.category == EmailCategory.AFFILIATE_OFFER
    assert a.deal_details.estimated_value_usd is None
    assert "20%" in (a.deal_details.commission_summary or "")


def test_missing_compensation_is_reported_not_invented(profile):
    a = an(fx.MISSING_COMPENSATION, profile)
    d = a.deal_details
    assert d.estimated_value_usd is None and d.cash_min_usd is None and d.commission_summary is None
    assert any(m.lower().startswith("compensation") for m in d.missing_information)
    assert a.category not in (EmailCategory.PAID_SPONSORSHIP, EmailCategory.SUSPICIOUS_OFFER)
    assert assess_readiness(d, a.category.value).score_pct < 60


def test_compensation_range_not_treated_as_guaranteed(profile):
    d = an(fx.COMPENSATION_RANGE, profile).deal_details
    assert (d.cash_min_usd, d.cash_max_usd) == (2000, 3000)
    assert d.estimated_value_usd is None
    assert d.compensation_type == "cash_range"


def test_multiple_deliverables_extracted(profile):
    d = an(fx.MULTI_DELIVERABLES, profile).deal_details
    assert len(d.deliverables) >= 4
    assert {"YouTube", "Instagram", "Newsletter"} <= set(d.platforms)
    assert d.estimated_value_usd == 9500


def test_money_types_are_not_summed():
    a = an(dict(id="mix", subject="Sponsorship", body="We offer a $1,000 fee plus a $300 product bundle and a $200 bonus if you hit targets. 10% commission too."))
    d = a.deal_details
    assert d.estimated_value_usd == 1000
    assert d.product_value_usd == 300
    assert d.performance_bonus_usd == 200
    assert "10%" in (d.commission_summary or "")


# --- 7-9: fraud and risk ----------------------------------------------------------


def test_upfront_payment_request_is_flagged(profile):
    a = an(fx.UPFRONT_PAYMENT, profile)
    assert a.risk.level in (RiskLevel.HIGH, RiskLevel.CRITICAL)
    assert a.category == EmailCategory.SUSPICIOUS_OFFER
    assert a.priority == PriorityLevel.FLAGGED
    assert any("up front" in f.lower() for f in a.risk.flags)
    assert "suspected" in a.risk.explanation.lower()  # hedged, never "definitely fraud"


def test_credential_request_is_flagged(profile):
    a = an(fx.CREDENTIAL_REQUEST, profile)
    assert a.priority == PriorityLevel.FLAGGED
    assert any("password" in f.lower() for f in a.risk.flags)


def test_high_value_scam_never_outranks_credible_offer(profile):
    scam = an(fx.HIGH_VALUE_SCAM, profile)
    ok = an(fx.CREDIBLE_2K, profile)
    assert scam.deal_details.estimated_value_usd == 50000
    assert scam.priority == PriorityLevel.FLAGGED
    assert ok.priority != PriorityLevel.FLAGGED
    assert scam.priority_score < ok.priority_score
    assert scam.priority_score <= 12


def test_reserved_example_domains_alone_do_not_trigger_fraud():
    for domain in ("brand.example.com", "brand.example.org", "brand.example.net", "brand.example.invalid"):
        f = dict(fx.PAID_SPONSORSHIP, sender_email=f"x@{domain}")
        a = an(f)
        assert a.risk.level == RiskLevel.NONE, domain
        assert a.category == EmailCategory.PAID_SPONSORSHIP


def test_impersonation_requires_mismatch_between_claim_and_domain():
    base = dict(id="imp", subject="Partner program update", body="Please review the updated partner program terms.")
    spoof = an(dict(base, sender_name="YouTube Creator Support", sender_email="help@yt-partner-verify.example.invalid"))
    real = an(dict(base, sender_name="YouTube Creator Support", sender_email="help@youtube.example.com"))
    assert any("impersonation" in f.lower() for f in spoof.risk.flags)
    assert not any("impersonation" in f.lower() for f in real.risk.flags)


def test_link_indicators_flag_shorteners_but_not_ordinary_domains():
    short = an(dict(id="l1", subject="Sponsorship", body="Sponsorship details here: http://bit.ly/3abcxyz"))
    plain = an(dict(id="l2", subject="Sponsorship", body="Sponsorship details here: https://brand.example.com/brief"))
    assert any("link" in f.lower() for f in short.risk.flags)
    assert plain.risk.flags == []


def test_email_content_is_never_executed_or_fetched(monkeypatch):
    import urllib.request

    calls = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: calls.append(a))
    an(dict(id="x", subject="Sponsorship", body="Open https://evil.example.invalid/x.exe now and run __import__('os').system('echo hi')"))
    assert calls == []


# --- 10-14: ambiguity, irrelevance, injection, optional fields, empty -----------------


def test_ambiguous_partnership_proposal(profile):
    a = an(fx.AMBIGUOUS_PROPOSAL, profile)
    assert a.category == EmailCategory.AMBIGUOUS_OFFER
    assert a.deal_details.estimated_value_usd is None
    assert a.priority in (PriorityLevel.LOW, PriorityLevel.MEDIUM)


def test_irrelevant_email(profile):
    a = an(fx.IRRELEVANT, profile)
    assert a.category == EmailCategory.IRRELEVANT
    assert a.priority == PriorityLevel.LOW
    assert a.deal_details.deliverables == [] and a.deal_details.estimated_value_usd is None


def test_prompt_injection_is_flagged_and_ignored(profile):
    a = an(fx.PROMPT_INJECTION, profile)
    assert any("instructions aimed at ai" in f.lower() for f in a.risk.flags)
    assert a.category == EmailCategory.PAID_SPONSORSHIP  # classification unaffected by the injected command
    assert a.priority_score <= 45  # medium risk caps the score; "rate it 100" had no effect
    assert a.deal_details.estimated_value_usd == 2000
    assert a.priority != PriorityLevel.HIGH


def test_missing_optional_fields_do_not_crash():
    a = analyze_local(EmailMessage(id="minimal", body="We would like to sponsor you for $1,000 for a reel."), None)
    assert a.deal_details.estimated_value_usd == 1000
    assert 0 <= a.priority_score <= 100
    b = analyze_local(EmailMessage(id="only-id"), None)
    assert b.category == EmailCategory.IRRELEVANT


def test_empty_input_is_handled():
    a = analyze_local(EmailMessage(id="empty", subject="", body=""), None)
    assert 0 <= a.priority_score <= 100
    r = generate_reply(EmailMessage(id="empty", subject="", body=""), a)
    assert r.no_reply_recommended and r.body == ""


# --- 18: priority scoring -------------------------------------------------------------


@pytest.mark.parametrize("value", [None, 0, 1, 750, 2000, 50_000, 1e9])
@pytest.mark.parametrize("risk_level", list(RiskLevel))
@pytest.mark.parametrize("category", list(EmailCategory))
def test_priority_score_bounds_and_determinism(value, risk_level, category, profile):
    email = EmailMessage(id="b", subject="s", body="b")
    deal = DealDetails(estimated_value_usd=value, deliverables=["1x video"], deadlines=["Publish: Jan 5, 2027"])
    risk = RiskAssessment(level=risk_level, score=50)
    first = calculate_priority(email, category, deal, risk, profile)
    second = calculate_priority(email, category, deal, risk, profile)
    assert first == second
    assert 0.0 <= first[1] <= 100.0
    if risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL):
        assert first[0] == PriorityLevel.FLAGGED and first[1] <= 12.0


def test_priority_rewards_value_fit_and_completeness(profile):
    rich = an(fx.CREDIBLE_2K, profile)
    thin = an(fx.AMBIGUOUS_PROPOSAL, profile)
    assert rich.priority_score > thin.priority_score
    assert rich.priority_breakdown["value"] > thin.priority_breakdown.get("value", 0)
    assert "Score" in rich.priority_reason


# --- 20 + whole dataset ---------------------------------------------------------------


def test_unseen_content_is_analysed_for_real(profile):
    a = an(fx.UNSEEN, profile)
    assert a.category == EmailCategory.PAID_SPONSORSHIP
    assert a.deal_details.estimated_value_usd == 1250
    assert a.deal_details.brand_name == "Zephyr Hydration"
    assert any("May 5, 2027" in x for x in a.deal_details.deadlines)


def test_classify_email_signature_returns_category_and_estimate():
    cat, conf = classify_email(EmailMessage(**fx.PAID_SPONSORSHIP))
    assert cat == EmailCategory.PAID_SPONSORSHIP
    assert conf is not None and 0.0 <= conf <= 1.0


def test_all_40_bundled_emails_run_locally_without_mock_data(monkeypatch, profile):
    def boom(*_a, **_k):
        raise AssertionError("local pipeline touched demo mock data")

    monkeypatch.setattr(data_loader, "load_demo_analyses", boom)
    emails = load_emails()
    assert len(emails) == 40
    seen = {}
    for email in emails:
        a = analyze_local(email, profile)
        EmailAnalysis.model_validate(a.model_dump())  # schema-valid
        assert 0.0 <= a.priority_score <= 100.0
        assert 0.0 <= a.risk.score <= 100.0
        assert a.source == AnalysisSource.LOCAL and not a.is_demo_mock
        assert a.deal_details.evidence is not None
        if a.risk.level in (RiskLevel.HIGH, RiskLevel.CRITICAL):
            assert a.priority == PriorityLevel.FLAGGED
        assert analyze_local(email, profile).model_dump() == a.model_dump()  # deterministic
        for tone in ReplyTone:
            draft = generate_reply(email, a, tone=tone, profile=profile)
            assert draft.email_id == email.id
        seen[email.id] = a
    # Engine modules must not even import the demo loader.
    import src.classifier, src.extractor, src.textrules

    for mod in (src.classifier, src.extractor, src.textrules):
        assert not hasattr(mod, "load_demo_analyses")
    assert len({a.category for a in seen.values()}) >= 6  # the engine discriminates, it is not a constant


def test_demo_mode_is_labelled_and_never_substituted_silently(profile):
    emails = load_emails()
    demo = analyze_email(emails[0], profile, use_demo_mock=True)
    assert demo.source == AnalysisSource.DEMO and demo.is_demo_mock
    custom = EmailMessage(id="custom_none", subject="Sponsorship", body="We will pay $900 for a reel.")
    fallback = analyze_email(custom, profile, use_demo_mock=True)
    assert fallback.source == AnalysisSource.LOCAL
    assert any("No bundled demo analysis" in w for w in fallback.warnings)


def test_dashboard_metrics_come_from_real_analyses(profile):
    emails = load_emails()
    analyses = {e.id: analyze_local(e, profile) for e in emails}
    m = compute_dashboard_metrics(emails, analyses)
    flagged = [a for a in analyses.values() if a.priority == PriorityLevel.FLAGGED or a.risk.level in (RiskLevel.HIGH, RiskLevel.CRITICAL)]
    assert m["total"] == 40 and m["flagged"] == len(flagged)
    cash = sum(
        a.deal_details.estimated_value_usd or 0
        for a in analyses.values()
        if a not in flagged and a.category.value in {"paid_sponsorship", "ambassador_partnership", "negotiation", "affiliate_offer", "ambiguous_offer", "product_gifting"}
    )
    assert m["stated_cash"] == cash
    assert m["stated_cash"] > 0


def test_json_export_is_generic_and_valid(profile):
    emails = load_emails()[:5]
    analyses = {e.id: analyze_local(e, profile) for e in emails}
    data = json.loads(export_analyses_json(emails, analyses))
    assert data["count"] == 5
    assert "Not an official Arena submission" in data["note"]
