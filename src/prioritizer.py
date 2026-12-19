"""Explainable priority scoring and the analysis orchestrator.

Scoring methodology (documented in README.md)
---------------------------------------------
For opportunity categories the score (0-100) is the sum of five bounded parts::

    value        0-30  guaranteed cash (or the low end of a stated range);
                       commission-only / product-only offers score far lower
    fit          0-20  overlap with the creator's preferred categories,
                       interests and platforms (excluded categories zero it)
    completeness 0-20  Deal Readiness percentage x 0.2
    urgency      0-10  nearest stated date relative to when the email arrived
    category     0-15  paid / ambassador / negotiation > affiliate > gifting

Risk then overrides value: LOW -3, MEDIUM caps at 45 (and -10), HIGH/CRITICAL
forces the FLAGGED tier with a score capped at 12. Spam and irrelevant mail
get fixed tiny scores. The same input always yields the same score.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Dict, List, Optional, Set, Tuple

from src.ai_provider import AIProvider, AIProviderError
from src.classifier import classify_email_detailed
from src.extractor import detect_risks, extract_deal_details
from src.models import (
    CreatorProfile,
    DealDetails,
    EmailAnalysis,
    EmailCategory,
    EmailMessage,
    PriorityLevel,
    RiskAssessment,
    RiskLevel,
)
from src.readiness import assess_readiness

OPPORTUNITY_CATEGORIES = {
    EmailCategory.PAID_SPONSORSHIP,
    EmailCategory.AMBASSADOR_PARTNERSHIP,
    EmailCategory.NEGOTIATION,
    EmailCategory.AFFILIATE_OFFER,
    EmailCategory.AMBIGUOUS_OFFER,
    EmailCategory.PRODUCT_GIFTING,
}

CATEGORY_POINTS: Dict[EmailCategory, float] = {
    EmailCategory.PAID_SPONSORSHIP: 15,
    EmailCategory.AMBASSADOR_PARTNERSHIP: 15,
    EmailCategory.NEGOTIATION: 14,
    EmailCategory.AFFILIATE_OFFER: 6,
    EmailCategory.PRODUCT_GIFTING: 5,
    EmailCategory.AMBIGUOUS_OFFER: 4,
}

HIGH_THRESHOLD = 62.0
MEDIUM_THRESHOLD = 38.0
DEFAULT_MIN_PAID_DEAL = 750.0

_STOP_TOKENS = {"everyday", "other", "with", "that", "this", "from", "your", "apps", "platforms", "tools", "setups", "accessories", "books"}
_EXCL_GENERIC = {"unregulated", "unverified", "claims", "schemes", "hauls", "dietary", "other", "finance", "high", "risk"}
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_DATE_IN_DEADLINE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:\s?[–-]\s?\d{1,2})?(?:,?\s*(\d{4}))?", re.IGNORECASE)
_WITHIN = re.compile(r"within (\d{1,3}|one|two|three|four|five|seven|twelve) (day|week|hour)", re.IGNORECASE)
_WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "twelve": 12}


def _tokens(texts: List[str]) -> Set[str]:
    out: Set[str] = set()
    for t in texts:
        out.update(w for w in re.findall(r"[a-z]{4,}", t.lower()) if w not in _STOP_TOKENS)
    return out


def _profile_terms(profile: Optional[CreatorProfile]) -> Tuple[Set[str], Set[str], Set[str], float]:
    if profile is None:
        return set(), set(), set(), DEFAULT_MIN_PAID_DEAL
    interests = profile.audience_demographics.get("interests", []) if isinstance(profile.audience_demographics, dict) else []
    positive = _tokens(list(profile.preferred_categories) + [str(i) for i in interests] + [profile.niche])
    excluded = _tokens(list(profile.excluded_categories)) - positive - _EXCL_GENERIC
    platforms = {p.platform.lower() for p in profile.platforms}
    try:
        min_deal = float(profile.communication_preferences.get("minimum_paid_deal_usd", DEFAULT_MIN_PAID_DEAL))
    except (TypeError, ValueError):
        min_deal = DEFAULT_MIN_PAID_DEAL
    return positive, excluded, platforms, min_deal


def _days_until_deadline(deal: DealDetails, ref: Optional[date]) -> Optional[int]:
    """Days from the email's arrival to its nearest stated date (None if unknown)."""
    if ref is None:
        return None
    best: Optional[int] = None
    for text in deal.deadlines:
        m = _DATE_IN_DEADLINE.search(text)
        if m:
            month = _MONTHS[m.group(1).lower()[:3]]
            day = int(m.group(2))
            explicit = m.group(3)
            year = int(explicit) if explicit else ref.year
            try:
                d = date(year, month, day)
            except ValueError:
                continue
            if d < ref and not explicit:
                try:
                    d = date(year + 1, month, day)
                except ValueError:
                    continue
            delta = (d - ref).days
        else:
            w = _WITHIN.search(text)
            if not w:
                continue
            n = _WORD_NUM.get(w.group(1).lower()) or int(w.group(1))
            unit = w.group(2).lower()
            delta = n * (7 if unit == "week" else 1 if unit == "day" else 0)
        if delta >= 0 and (best is None or delta < best):
            best = delta
    return best


def score_breakdown(
    email: EmailMessage,
    category: EmailCategory,
    deal: DealDetails,
    risk: RiskAssessment,
    profile: Optional[CreatorProfile] = None,
) -> Tuple[Dict[str, float], List[str], PriorityLevel]:
    """Compute the explainable score. Returns ``(parts, notes, level)``."""
    notes: List[str] = []
    parts: Dict[str, float] = {}
    positive, excluded, creator_platforms, min_deal = _profile_terms(profile)
    risky = risk.level in (RiskLevel.HIGH, RiskLevel.CRITICAL)

    if category in (EmailCategory.SUSPICIOUS_OFFER, EmailCategory.IMPERSONATION):
        parts["category"] = 5.0
        raw = 5.0
    elif category == EmailCategory.MARKETING_SPAM:
        parts["category"] = 4.0
        raw = 4.0
    elif category in (EmailCategory.IRRELEVANT, EmailCategory.UNKNOWN):
        parts["category"] = 2.0
        raw = 2.0
    else:
        # value (0-30)
        basis = deal.estimated_value_usd if deal.estimated_value_usd is not None else deal.cash_min_usd
        if basis is not None and basis > 0:
            tiers = [(7500, 30), (4000, 26), (2500, 22), (1500, 18), (min_deal, 12)]
            value = next((pts for floor, pts in tiers if basis >= floor), 3.0)
            if basis < min_deal:
                notes.append(f"cash ${basis:,.0f} is below your ${min_deal:,.0f} minimum")
            cash_note = f"cash ${basis:,.0f}" + (" (low end of range)" if deal.estimated_value_usd is None else "")
        elif deal.compensation_type == "currency_review":
            value, cash_note = 2.0, "currency needs confirmation"
        elif deal.commission_summary:
            value, cash_note = (11.0 if deal.performance_bonus_usd else 8.0), "commission only (not guaranteed)"
        elif deal.product_value_usd is not None or category == EmailCategory.PRODUCT_GIFTING:
            value, cash_note = 4.0, "product only"
        else:
            value, cash_note = 2.0, "no compensation stated"
        parts["value"] = float(value)
        notes.insert(0, cash_note)

        # fit (0-20)
        text = f"{email.subject} {email.body}".lower()
        hits = sorted({t for t in positive if t in text})
        excl_hits = sorted({t for t in excluded if t in text})
        if profile is None:
            fit = 10.0
        else:
            fit = min(14.0, 2.0 * len(hits))
            plat = {p.lower() for p in deal.platforms}
            if plat & creator_platforms:
                fit += 6.0
        if excl_hits:
            fit = 0.0
            notes.append("touches a category you exclude (" + ", ".join(excl_hits[:2]) + ")")
        parts["fit"] = min(20.0, fit)

        # completeness (0-20)
        readiness = assess_readiness(deal, category.value)
        parts["completeness"] = round(readiness.score_pct * 0.2, 1)

        # urgency (0-10)
        days = _days_until_deadline(deal, email.received_at.date() if email.received_at else None)
        if days is None:
            urgency = 4.0 if category == EmailCategory.NEGOTIATION else 0.0
        else:
            urgency = 10.0 if days <= 14 else 8.0 if days <= 30 else 5.0 if days <= 60 else 3.0
        parts["urgency"] = urgency

        parts["category"] = CATEGORY_POINTS.get(category, 4.0)
        raw = sum(parts.values())
        if excl_hits:
            raw *= 0.4

    # Risk overrides value.
    adj = 0.0
    score = raw
    if risky:
        score = min(score, 12.0)
        adj = score - raw
        notes.append(f"{risk.level.value} fraud risk overrides any advertised value")
    elif risk.level == RiskLevel.MEDIUM:
        score = min(score - 10.0, 45.0)
        adj = score - raw
        notes.append("medium risk caps the score")
    elif risk.level == RiskLevel.LOW:
        score -= 3.0
        adj = -3.0
    if adj:
        parts["risk_adjustment"] = round(adj, 1)

    score = round(max(0.0, min(100.0, score)), 1)
    parts["total"] = score
    if risky or category in (EmailCategory.SUSPICIOUS_OFFER, EmailCategory.IMPERSONATION):
        level = PriorityLevel.FLAGGED
    elif score >= HIGH_THRESHOLD:
        level = PriorityLevel.HIGH
    elif score >= MEDIUM_THRESHOLD:
        level = PriorityLevel.MEDIUM
    else:
        level = PriorityLevel.LOW
    return parts, notes, level


def calculate_priority(
    email: EmailMessage,
    category: EmailCategory,
    deal_details: DealDetails,
    risk: RiskAssessment,
    profile: Optional[CreatorProfile] = None,
) -> Tuple[PriorityLevel, float, str]:
    """Return ``(tier, score 0-100, one-line explanation)``. Deterministic."""
    parts, notes, level = score_breakdown(email, category, deal_details, risk, profile)
    labels = {"value": "value", "fit": "fit", "completeness": "completeness", "urgency": "urgency", "category": "type"}
    pieces = [f"{name} {parts[key]:.0f}" for key, name in labels.items() if parts.get(key)]
    if parts.get("risk_adjustment"):
        pieces.append(f"risk {parts['risk_adjustment']:+.0f}")
    reason = f"Score {parts['total']:.0f}/100 ({', '.join(pieces)})" if pieces else f"Score {parts['total']:.0f}/100"
    if notes:
        reason += ". " + "; ".join(n[0].upper() + n[1:] for n in notes[:3]) + "."
    return level, parts["total"], reason


# --------------------------------------------------------------------------
# Recommended action / summary
# --------------------------------------------------------------------------


def recommend_action(category: EmailCategory, risk: RiskAssessment, deal: DealDetails) -> str:
    verify = "Verify the sender through an independent channel first. " if risk.level == RiskLevel.MEDIUM else ""
    if category == EmailCategory.IMPERSONATION:
        return "Do not reply, click links or share anything. Report the message as phishing to the platform it claims to be from, then delete it."
    if category == EmailCategory.SUSPICIOUS_OFFER or risk.level in (RiskLevel.HIGH, RiskLevel.CRITICAL):
        return "Do not click links, open attachments, send money or share credentials. Treat as suspected fraud: report/delete, or verify only via the brand's official website."
    if category == EmailCategory.MARKETING_SPAM:
        return verify + "Ignore or archive — unsolicited marketing, no reply needed."
    if category in (EmailCategory.IRRELEVANT, EmailCategory.UNKNOWN):
        return "Not a partnership offer — no deal action needed (reply only as a courtesy if it is a personal message)."
    readiness = assess_readiness(deal, category.value)
    missing = [i.label.lower() for i in readiness.items if i.status == "missing"]
    gaps = f" Ask about: {', '.join(missing[:4])}." if missing else ""
    if category == EmailCategory.NEGOTIATION:
        return verify + "Compare the revised terms with your rate card and earlier agreement, then accept or counter in writing (loop in your manager)." + gaps
    if category == EmailCategory.AFFILIATE_OFFER:
        return verify + "Commission income is not guaranteed — only opt in if the product fits your audience. Ask about cookie window, payout threshold and any fixed-fee option." + gaps
    if category == EmailCategory.PRODUCT_GIFTING:
        return verify + "Accept only if you want the product. Free product should not obligate you to post; push back on any posting or paid-ad usage demands without payment."
    if category == EmailCategory.AMBIGUOUS_OFFER:
        return verify + "Reply asking for budget, deliverables, timeline and usage rights before investing any time." + gaps
    if not missing:
        return verify + "Terms look complete — check your calendar before confirming dates and request the brief and contract draft."
    return verify + "Promising — reply with clarifying questions before committing." + gaps


def build_summary(category: EmailCategory, deal: DealDetails, email: EmailMessage) -> str:
    brand = deal.brand_name or email.brand_name or email.sender_name or "Sender"
    label = category.value.replace("_", " ")
    bits = [f"{brand}: {label}"]
    if deal.compensation_summary:
        bits.append(deal.compensation_summary)
    if deal.deliverables:
        bits.append("deliverables " + ", ".join(deal.deliverables[:2]))
    return " — ".join(bits) + "."


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------


def analyze_local(email: EmailMessage, profile: Optional[CreatorProfile] = None) -> EmailAnalysis:
    """Real deterministic analysis of ``email`` — no external calls, no mock data."""
    category, confidence, explanation, subtype = classify_email_detailed(email)
    deal = extract_deal_details(email, profile=profile)
    risk = detect_risks(email, profile=profile)
    parts, _notes, _level = score_breakdown(email, category, deal, risk, profile)
    priority, score, reason = calculate_priority(email, category, deal, risk, profile)
    return EmailAnalysis(
        email_id=email.id,
        category=category,
        category_confidence=confidence,
        category_explanation=explanation,
        subtype=subtype,
        priority=priority,
        priority_score=score,
        priority_reason=reason,
        priority_breakdown=parts,
        summary=build_summary(category, deal, email),
        recommended_action=recommend_action(category, risk, deal),
        deal_details=deal,
        risk=risk,
        source="local",
        engine="DealPilot local rules engine (deterministic)",
    )


def analyze_email(
    email: EmailMessage,
    profile: Optional[CreatorProfile] = None,
    ai_provider: Optional[AIProvider] = None,
    *,
    use_demo_mock: bool = False,
) -> EmailAnalysis:
    """Run the analysis pipeline for one email.

    * default: LOCAL deterministic analysis.
    * ``ai_provider`` given and configured: one structured Adaption request;
      on any provider failure the LOCAL result is returned with a visible warning.
    * ``use_demo_mock=True``: the bundled mock analysis for bundled emails only
      (``source == "demo"``). Emails without a bundled entry get LOCAL analysis
      plus a warning — a mock is never silently substituted.
    """
    if use_demo_mock:
        from src.data_loader import load_demo_analyses  # only the demo path touches mock data

        demo = load_demo_analyses().get(email.id)
        if demo is not None:
            return demo
        result = analyze_local(email, profile)
        result.warnings.append("No bundled demo analysis exists for this email — showing real LOCAL analysis instead.")
        return result

    if ai_provider is not None:
        if not ai_provider.is_configured():
            result = analyze_local(email, profile)
            reason = getattr(ai_provider, "reason", "AI provider is not configured.")
            result.warnings.append(f"Live AI unavailable: {reason} Showing local analysis.")
            return result
        from src.live_analysis import analyze_email_live

        try:
            return analyze_email_live(email, profile, ai_provider)
        except AIProviderError as exc:
            result = analyze_local(email, profile)
            result.warnings.append(f"Live AI failed: {exc} Showing local deterministic analysis instead.")
            return result
    return analyze_local(email, profile)
