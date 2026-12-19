"""Deal extraction and fraud/risk detection for DealPilot (deterministic engine)."""

from __future__ import annotations

from typing import Optional

from src.ai_provider import AIProvider
from src.classifier import text_analysis_for
from src.models import CreatorProfile, DealDetails, EmailMessage, RiskAssessment, RiskLevel

_NO_DEAL_CATEGORIES = {"irrelevant"}


def extract_deal_details(
    email: EmailMessage,
    profile: Optional[CreatorProfile] = None,
    ai_provider: Optional[AIProvider] = None,
) -> DealDetails:
    """Extract structured commercial terms from the email text.

    Unknown values stay ``None`` / empty — nothing is invented. Money types are
    kept apart (see :class:`DealDetails`). ``ai_provider`` is unused here; the
    live path extracts inside ``analyze_email_live``.
    """
    _ = (profile, ai_provider)
    from src.readiness import assess_readiness  # local import avoids a cycle

    ta = text_analysis_for(email)
    if ta.category in _NO_DEAL_CATEGORIES:
        return DealDetails(brand_name=ta.brand, contact_name=ta.contact)

    c = ta.comp
    summary = c.summary
    ctype = c.ctype
    if ta.category == "product_gifting" and not summary:
        summary = "Free product only — no cash compensation stated"
        ctype = "product_only"

    evidence = {}
    if c.evidence:
        evidence["compensation"] = c.evidence
    if ta.deliverables:
        evidence["deliverables"] = "; ".join(ta.deliverables[:3])
    if ta.deadlines:
        evidence["deadlines"] = "; ".join(ta.deadlines[:3])
    for key, val in (
        ("usage_rights", ta.usage_rights),
        ("exclusivity", ta.exclusivity),
        ("payment_terms", ta.payment_terms),
    ):
        if val:
            evidence[key] = val

    deal = DealDetails(
        brand_name=ta.brand,
        contact_name=ta.contact,
        compensation_summary=summary,
        compensation_type=ctype,
        estimated_value_usd=c.guaranteed,
        cash_min_usd=c.cash_min,
        cash_max_usd=c.cash_max,
        product_value_usd=c.product_value,
        commission_summary=c.commission,
        performance_bonus_usd=c.bonus,
        currency=c.currency,
        deliverables=ta.deliverables,
        platforms=ta.platforms,
        deadlines=ta.deadlines,
        campaign_requirements=ta.requirements,
        usage_rights=ta.usage_rights,
        exclusivity=ta.exclusivity,
        payment_terms=ta.payment_terms,
        ambiguities=ta.ambiguities,
        evidence=evidence,
    )
    readiness = assess_readiness(deal, ta.category)
    deal.missing_information = [f"{i.label}: {i.detail}" if i.detail else i.label for i in readiness.missing if i.status == "missing"]
    return deal


def detect_risks(
    email: EmailMessage,
    profile: Optional[CreatorProfile] = None,
    ai_provider: Optional[AIProvider] = None,
) -> RiskAssessment:
    """Deterministic fraud / phishing / impersonation indicators.

    Reserved example domains (``*.example.com`` etc.) are **not** suspicious on
    their own. Language is deliberately hedged: indicators support suspicion,
    they do not prove fraud.
    """
    _ = (profile, ai_provider)
    ta = text_analysis_for(email)
    level = RiskLevel(ta.risk_level)
    flags = [i.as_flag() for i in sorted(ta.indicators, key=lambda i: -i.weight)]
    explanations = {
        RiskLevel.NONE: "No fraud indicators found by the deterministic checks. This is not a guarantee of legitimacy — verify the sender before signing anything.",
        RiskLevel.LOW: "Minor pressure or formatting signals only. Probably fine, but double-check details.",
        RiskLevel.MEDIUM: "Some concerning signals. Verify the sender and terms through an independent channel before engaging.",
        RiskLevel.HIGH: "Multiple strong indicators consistent with a scam or phishing attempt (suspected, not proven). Do not click links, download files or share information.",
        RiskLevel.CRITICAL: "Many strong indicators consistent with fraud or phishing (suspected, not proven). Do not click, download, pay or share any information.",
    }
    return RiskAssessment(
        level=level,
        score=round(ta.risk_score, 1),
        flags=flags,
        explanation=explanations[level],
    )
