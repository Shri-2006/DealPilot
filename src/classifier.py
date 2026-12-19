"""Email classification for DealPilot.

Classification is deterministic (``src/textrules.py``). The live AI path in
``src/live_analysis.py`` produces its own category inside a single structured
request and is then checked against this engine's fraud guardrails.
"""

from __future__ import annotations

from typing import Optional, Tuple

from src.ai_provider import AIProvider
from src.models import CreatorProfile, EmailCategory, EmailMessage
from src.textrules import TextAnalysis, analyze_text


def text_analysis_for(email: EmailMessage) -> TextAnalysis:
    """Cached deterministic analysis of an email's text."""
    return analyze_text(
        email.sender_name or "",
        email.sender_email or "",
        email.subject or "",
        email.body or "",
        email.brand_name,
    )


def classify_email_detailed(email: EmailMessage) -> Tuple[EmailCategory, float, str, Optional[str]]:
    """Return ``(category, confidence_estimate, explanation, subtype)``."""
    ta = text_analysis_for(email)
    return EmailCategory(ta.category), ta.confidence, ta.explanation, ta.subtype


def classify_email(
    email: EmailMessage,
    profile: Optional[CreatorProfile] = None,
    ai_provider: Optional[AIProvider] = None,
) -> Tuple[EmailCategory, Optional[float]]:
    """Classify a raw brand email into an :class:`EmailCategory`.

    Args:
        email: Raw email message.
        profile: Accepted for interface compatibility; classification is
            content-based (creator fit is scored later, in prioritisation).
        ai_provider: Unused here. Live AI classification happens as part of the
            single structured request in ``analyze_email_live``.

    Returns:
        ``(category, confidence)``. The confidence is a **heuristic estimate**
        from signal counts — it is not a calibrated probability.
    """
    _ = (profile, ai_provider)
    category, confidence, _expl, _sub = classify_email_detailed(email)
    return category, confidence
