"""Deal Readiness: which key terms are actually specified in an offer."""

from __future__ import annotations

from src.models import DealDetails, DealReadiness, ReadinessItem

_OPPORTUNITY = {
    "paid_sponsorship",
    "ambassador_partnership",
    "negotiation",
    "affiliate_offer",
    "ambiguous_offer",
    "product_gifting",
}


def assess_readiness(deal: DealDetails, category: str) -> DealReadiness:
    """Return a six-point completeness checklist for ``deal``.

    ``specified`` counts 1, ``partial`` 0.5, ``missing`` 0; ``n/a`` items are
    excluded from the denominator (e.g. payment terms for free product).
    """
    gifting = category == "product_gifting"
    affiliate = category == "affiliate_offer"

    # Compensation
    if deal.estimated_value_usd is not None:
        comp = ("specified", "")
    elif deal.compensation_type == "currency_review":
        comp = ("partial", "confirm the amount and settlement currency")
    elif deal.cash_min_usd is not None or deal.commission_summary or deal.product_value_usd is not None:
        comp = ("partial" if not (gifting or affiliate) else "specified", "range / commission / product only — no fixed cash fee")
    elif gifting:
        comp = ("specified", "free product")
    else:
        comp = ("missing", "no budget or fee stated")

    def has(val) -> bool:
        return bool(val)

    items = [
        ReadinessItem(key="compensation", label="Compensation", status=comp[0], detail=comp[1]),
        ReadinessItem(
            key="deliverables",
            label="Deliverables",
            status="specified" if has(deal.deliverables) else ("n/a" if gifting and not deal.deliverables else "missing"),
            detail="" if has(deal.deliverables) else "which content, how many, on which platform",
        ),
        ReadinessItem(
            key="deadline",
            label="Deadline",
            status="specified" if has(deal.deadlines) else "missing",
            detail="" if has(deal.deadlines) else "draft / publish dates",
        ),
        ReadinessItem(
            key="usage_rights",
            label="Usage rights",
            status="specified" if has(deal.usage_rights) else ("n/a" if gifting or affiliate else "missing"),
            detail="" if has(deal.usage_rights) else "who may reuse the content, where, for how long",
        ),
        ReadinessItem(
            key="exclusivity",
            label="Exclusivity",
            status="specified" if has(deal.exclusivity) else ("n/a" if gifting else "missing"),
            detail="" if has(deal.exclusivity) else "category lock-out, if any",
        ),
        ReadinessItem(
            key="payment_terms",
            label="Payment terms",
            status="specified" if has(deal.payment_terms) else ("n/a" if gifting else "missing"),
            detail="" if has(deal.payment_terms) else "when and how you get paid",
        ),
    ]
    scored = [i for i in items if i.status != "n/a"]
    pts = sum(1.0 if i.status == "specified" else 0.5 if i.status == "partial" else 0.0 for i in scored)
    pct = int(round(100 * pts / len(scored))) if scored else 0
    return DealReadiness(score_pct=max(0, min(100, pct)), items=items)


def is_opportunity(category: str) -> bool:
    return category in _OPPORTUNITY
