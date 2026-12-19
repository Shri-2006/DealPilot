"""Reply generation: personalisation, targeted questions, scam safety."""

from __future__ import annotations

import pytest

from src.data_loader import load_creator_profile
from src.models import EmailMessage, ReplyTone
from src.prioritizer import analyze_local
from src.reply_generator import generate_reply
from tests import fixtures as fx


@pytest.fixture(scope="module")
def profile():
    return load_creator_profile()


def draft(fixture, tone=ReplyTone.PROFESSIONAL, profile=None):
    email = EmailMessage(**fixture)
    return generate_reply(email, analyze_local(email, profile), tone, profile)


def test_reply_uses_creator_profile_and_email_details(profile):
    d = draft(fx.PAID_SPONSORSHIP, profile=profile)
    assert d.body.startswith("Hi Priya,")
    assert d.body.rstrip().endswith("Maya Lin")  # signature from the profile
    assert "Aurora Lighting" in d.body and "$4,800" in d.body
    assert d.subject == "Re: Sponsored YouTube video for the Aurora desk lamp"
    assert not d.no_reply_recommended and d.source == "template"
    assert any("not AI-written" in n for n in d.notes)


def test_missing_compensation_prompts_a_budget_question(profile):
    d = draft(fx.MISSING_COMPENSATION, profile=profile)
    assert d.body.startswith("Hi Sam,")
    assert "budget" in d.body.lower()
    assert "usage rights" in d.body.lower()


def test_perpetual_usage_rights_prompt_licensing_clarification(profile):
    d = draft(fx.PERPETUAL_USAGE, profile=profile)
    assert "perpetual" in d.body.lower()
    assert "can't agree" in d.body.lower()


def test_creator_payment_terms_are_quoted_when_missing(profile):
    d = draft(fx.COMPENSATION_RANGE, ReplyTone.CLARIFYING_QUESTIONS, profile)
    assert "50% upfront upon contract signing, 50% Net-30 after publish" in d.body
    assert "exact fee" in d.body.lower()  # a range triggers a request to confirm the fee


def test_firm_tone_cites_rate_card_when_offer_is_low(profile):
    low = dict(fx.PAID_SPONSORSHIP, id="low", body=fx.PAID_SPONSORSHIP["body"].replace("$4,800", "$900"))
    d = draft(low, ReplyTone.FIRM_NEGOTIATION, profile)
    assert "$6,500–$9,500" in d.body  # dedicated YouTube video rate from the profile


def test_tones_produce_distinct_drafts(profile):
    bodies = {t: draft(fx.MISSING_COMPENSATION, t, profile).body for t in ReplyTone}
    assert len(set(bodies.values())) == len(ReplyTone)
    assert "pass" in bodies[ReplyTone.POLITE_DECLINE].lower()


def test_gifting_reply_does_not_commit_to_posting(profile):
    d = draft(fx.GIFTING_ONLY, profile=profile)
    assert "doesn't commit me to posting" in d.body
    assert "shipping details" in d.body  # does not volunteer an address


def test_affiliate_reply_asks_about_terms(profile):
    d = draft(fx.AFFILIATE_ONLY, profile=profile)
    assert "cookie window" in d.body and "20%" in d.body


def test_critical_scam_gets_no_reply_recommendation(profile):
    for f in (fx.HIGH_VALUE_SCAM,):
        d = draft(f, ReplyTone.WARM_ENTHUSIASTIC, profile)
        assert d.no_reply_recommended and d.body == ""
        assert "do not reply" in " ".join(d.notes).lower()


def test_high_risk_offer_gets_verification_only_reply_never_enthusiasm(profile):
    d = draft(fx.UPFRONT_PAYMENT, ReplyTone.WARM_ENTHUSIASTIC, profile)
    assert not d.no_reply_recommended
    assert "verify" in d.body.lower() and "official email domain" in d.body
    assert "love to" not in d.body.lower() and "excited" not in d.body.lower()
    assert "$200" not in d.body  # does not engage with the fee request
    assert any("Suspected fraud" in n for n in d.notes)


def test_spam_and_irrelevant_get_no_draft(profile):
    assert draft(fx.IRRELEVANT, profile=profile).no_reply_recommended


def test_no_binding_commitments(profile):
    for f in (fx.PAID_SPONSORSHIP, fx.MISSING_COMPENSATION, fx.COMPENSATION_RANGE):
        body = draft(f, ReplyTone.WARM_ENTHUSIASTIC, profile).body.lower()
        assert "i accept" not in body and "we have a deal" not in body and "count me in" not in body


def test_subject_is_sanitised_and_not_double_prefixed():
    email = EmailMessage(id="s", subject="Re: hello\r\nBcc: evil@example.com", body="We will sponsor you for $500 for a reel.")
    d = generate_reply(email, analyze_local(email, None))
    assert "\n" not in d.subject and "\r" not in d.subject and not d.subject.lower().startswith("re: re:")


def test_drafts_are_specific_to_each_email(profile):
    a = draft(fx.PAID_SPONSORSHIP, profile=profile)
    b = draft(fx.UNSEEN, profile=profile)
    assert a.email_id != b.email_id and a.body != b.body
    assert "Zephyr Hydration" in b.body and "Aurora" not in b.body


def test_decline_does_not_fabricate_calendar_review(profile):
    d = draft(fx.PAID_SPONSORSHIP, ReplyTone.POLITE_DECLINE, profile)
    assert "pass" in d.body and "calendar" not in d.body.lower()
