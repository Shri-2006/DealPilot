"""Unseen offers and provider regressions from the independent review."""

import pytest

from src.data_loader import load_creator_profile
from src.live_analysis import LiveAnalysisPayload, merge_live_with_guardrails
from src.models import EmailCategory, EmailMessage, PriorityLevel
from src.prioritizer import analyze_local
from src.reply_generator import generate_reply
from ui.components import compute_dashboard_metrics


def inspect_offer(text):
    message = EmailMessage(id="new", sender_name="Lana", subject="Collaboration", body=text)
    return message, analyze_local(message, load_creator_profile())


@pytest.mark.parametrize("amount,code", [
    ("€2,500", "EUR"), ("£2,500", "GBP"), ("$2,500 CAD", "CAD"),
    ("CA$2,500", "CAD"), ("AUD $2,500", "AUD"),
])
def test_foreign_fee_keeps_currency(amount, code):
    msg, a = inspect_offer(f"We offer {amount} for one Instagram Reel.")
    d = a.deal_details
    assert d.currency == code and d.estimated_value_usd is None
    assert code in d.compensation_summary
    assert compute_dashboard_metrics([msg], {msg.id: a})["stated_cash"] == 0
    assert "$2,500" not in generate_reply(msg, a).body


@pytest.mark.parametrize("offer", [
    "Earn up to $10,000 in commission through our affiliate program. We pay 10% per sale.",
    "We can offer up to $5,000 for one sponsored video depending on performance.",
    "We will pay $1,200–$1,800 total for a sponsored video.",
])
def test_conditional_compensation_is_not_fixed(offer):
    msg, a = inspect_offer(offer)
    assert a.deal_details.estimated_value_usd is None
    assert compute_dashboard_metrics([msg], {msg.id: a})["stated_cash"] == 0
    if "affiliate" in offer:
        assert a.category == EmailCategory.AFFILIATE_OFFER
        assert "10%" in a.deal_details.commission_summary
    if "1,200" in offer:
        assert (a.deal_details.cash_min_usd, a.deal_details.cash_max_usd) == (1200, 1800)


@pytest.mark.parametrize("body", [
    "We will pay a $2,000 base fee plus a $500 bonus for 100,000 views on the sponsored video.",
    "We'd like to sponsor a YouTube video for $2,000 plus a performance bonus of $500.",
])
def test_brand_paying_creator_is_not_advance_fee_fraud(body):
    _, a = inspect_offer(body)
    assert a.category == EmailCategory.PAID_SPONSORSHIP
    assert a.deal_details.estimated_value_usd == 2000
    assert a.deal_details.performance_bonus_usd == 500


def test_gift_card_demand_blocks_normal_reply():
    msg, a = inspect_offer("We can pay $12,000 for one sponsored video. You need to buy a $100 gift card first to activate your payout.")
    assert a.priority == PriorityLevel.FLAGGED and a.priority_score <= 12
    assert generate_reply(msg, a).no_reply_recommended


def test_prose_deliverables():
    _, a = inspect_offer("Please share pricing for two TikToks and one Instagram Reel next month.")
    assert a.deal_details.deliverables == ["2x TikToks", "1x Instagram Reel"]


def test_total_overrides_components():
    _, a = inspect_offer("We offer $2000 for 2 TikToks and $500 for a story. Our total budget is $2500.")
    assert a.deal_details.estimated_value_usd == 2500


@pytest.mark.parametrize("source,amount", [
    ("Can you publish a sponsored video in January 2027?", 2027),
    ("We offer up to $5,000 for a sponsored video depending on views.", 5000),
    ("We'd like to pay €500 for a sponsored video.", 500),
    ("We offer $1,000 for a sponsored video plus a $200 bonus.", 200),
])
def test_ai_cannot_turn_any_number_into_guaranteed_usd(source, amount):
    msg, local = inspect_offer(source)
    payload = LiveAnalysisPayload(category="paid_sponsorship", deal={"guaranteed_cash_usd": amount})
    a = merge_live_with_guardrails(msg, payload, local, None, "mock")
    assert a.deal_details.estimated_value_usd is None
    assert a.warnings
