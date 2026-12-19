"""Pydantic data models for DealPilot.

Defines validated schemas for raw emails, creator profiles, extracted deal
details, risk assessments, analysis outputs, and reply drafts. Raw email
schemas intentionally exclude classification or evaluation labels.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EmailCategory(str, Enum):
    """Supported inbox triage categories."""

    PAID_SPONSORSHIP = "paid_sponsorship"
    PRODUCT_GIFTING = "product_gifting"
    AFFILIATE_OFFER = "affiliate_offer"
    AMBASSADOR_PARTNERSHIP = "ambassador_partnership"
    NEGOTIATION = "negotiation"
    MARKETING_SPAM = "marketing_spam"
    SUSPICIOUS_OFFER = "suspicious_offer"
    IMPERSONATION = "impersonation"
    IRRELEVANT = "irrelevant"
    AMBIGUOUS_OFFER = "ambiguous_offer"
    UNKNOWN = "unknown"


class AnalysisSource(str, Enum):
    """Where an analysis came from. Never mix these up in the UI."""

    LOCAL = "local"  # deterministic rule-based engine (no external calls)
    LIVE = "live"  # Adaption AI inference, validated + guard-railed
    DEMO = "demo"  # bundled mock data (data/demo_analysis.json)


class PriorityLevel(str, Enum):
    """Priority tier assigned to an email."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    FLAGGED = "flagged"


class RiskLevel(str, Enum):
    """Risk severity level for suspicious or unsafe messages."""

    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ReplyTone(str, Enum):
    """Supported tones for generated reply drafts."""

    PROFESSIONAL = "professional"
    WARM_ENTHUSIASTIC = "warm_enthusiastic"
    FIRM_NEGOTIATION = "firm_negotiation"
    POLITE_DECLINE = "polite_decline"
    CLARIFYING_QUESTIONS = "clarifying_questions"


class EmailMessage(BaseModel):
    """Raw incoming brand email message.

    This model intentionally contains no classification, risk, or priority
    labels so that raw inputs remain cleanly separated from analysis outputs.
    """

    model_config = ConfigDict(extra="ignore")

    id: str = Field(..., min_length=1, description="Unique message identifier.")
    sender_name: str = Field(default="Unknown Sender")
    sender_email: str = Field(default="")
    brand_name: Optional[str] = Field(default=None)
    subject: str = Field(default="(No subject)")
    received_at: Optional[datetime] = Field(default=None)
    body: str = Field(default="")


class PlatformProfile(BaseModel):
    """Creator presence metrics on a single platform."""

    model_config = ConfigDict(extra="ignore")

    platform: str
    handle: str = ""
    followers: int = Field(default=0, ge=0)
    avg_views: Optional[int] = Field(default=None, ge=0)
    engagement_rate: float = Field(default=0.0, ge=0.0, le=1.0)


class RateRange(BaseModel):
    """Indicative minimum and maximum rate in USD."""

    model_config = ConfigDict(extra="ignore")

    min: float = Field(default=0.0, ge=0.0)
    max: float = Field(default=0.0, ge=0.0)


class CreatorProfile(BaseModel):
    """Fictional or user-supplied creator profile used for deal evaluation."""

    model_config = ConfigDict(extra="ignore")

    creator_name: str = "Creator"
    handle: str = ""
    email: str = ""
    niche: str = ""
    bio: str = ""
    location: str = ""
    audience_demographics: Dict[str, Any] = Field(default_factory=dict)
    platforms: List[PlatformProfile] = Field(default_factory=list)
    preferred_categories: List[str] = Field(default_factory=list)
    excluded_categories: List[str] = Field(default_factory=list)
    indicative_rates_usd: Dict[str, RateRange] = Field(default_factory=dict)
    communication_preferences: Dict[str, Any] = Field(default_factory=dict)


class DealDetails(BaseModel):
    """Structured commercial terms extracted from an email.

    Money fields are kept separate on purpose and must not be summed blindly:

    * ``estimated_value_usd`` - guaranteed, explicitly stated cash only
      (kept under its Phase 1 name for compatibility).
    * ``cash_min_usd`` / ``cash_max_usd`` - a stated range or alternative options.
    * ``product_value_usd`` - retail value of gifted product (not cash).
    * ``commission_summary`` - affiliate / revenue-share terms (not guaranteed).
    * ``performance_bonus_usd`` - conditional bonus (not guaranteed).
    """

    model_config = ConfigDict(extra="ignore")

    brand_name: Optional[str] = None
    contact_name: Optional[str] = None
    compensation_summary: Optional[str] = None
    compensation_type: str = "unknown"
    estimated_value_usd: Optional[float] = Field(default=None, ge=0.0)
    cash_min_usd: Optional[float] = Field(default=None, ge=0.0)
    cash_max_usd: Optional[float] = Field(default=None, ge=0.0)
    product_value_usd: Optional[float] = Field(default=None, ge=0.0)
    commission_summary: Optional[str] = None
    performance_bonus_usd: Optional[float] = Field(default=None, ge=0.0)
    currency: str = "USD"
    deliverables: List[str] = Field(default_factory=list)
    platforms: List[str] = Field(default_factory=list)
    deadlines: List[str] = Field(default_factory=list)
    campaign_requirements: List[str] = Field(default_factory=list)
    usage_rights: Optional[str] = None
    exclusivity: Optional[str] = None
    payment_terms: Optional[str] = None
    missing_information: List[str] = Field(default_factory=list)
    ambiguities: List[str] = Field(default_factory=list)
    evidence: Dict[str, str] = Field(
        default_factory=dict,
        description="Field name -> source text from the email supporting it.",
    )


class ReadinessItem(BaseModel):
    """One row of the Deal Readiness checklist."""

    key: str
    label: str
    status: str  # "specified" | "partial" | "missing" | "n/a"
    detail: str = ""


class DealReadiness(BaseModel):
    """Completeness of a deal's key terms (see ``src/readiness.py``)."""

    score_pct: int = Field(default=0, ge=0, le=100)
    items: List[ReadinessItem] = Field(default_factory=list)

    @property
    def missing(self) -> List[ReadinessItem]:
        return [i for i in self.items if i.status in ("missing", "partial")]


class RiskAssessment(BaseModel):
    """Security and legitimacy risk assessment for an email."""

    model_config = ConfigDict(extra="ignore")

    level: RiskLevel = RiskLevel.NONE
    score: float = Field(default=0.0, ge=0.0, le=100.0)
    flags: List[str] = Field(default_factory=list)
    explanation: str = ""


class EmailAnalysis(BaseModel):
    """Combined analysis output for a single email.

    ``source`` states where the result came from (local rules, live AI, or demo
    mock data). ``category_confidence`` is a heuristic estimate, not a
    calibrated probability.
    """

    model_config = ConfigDict(extra="ignore")

    email_id: str
    category: EmailCategory = EmailCategory.UNKNOWN
    category_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    category_explanation: str = ""
    subtype: Optional[str] = None
    priority: PriorityLevel = PriorityLevel.LOW
    priority_score: float = Field(default=0.0, ge=0.0, le=100.0)
    priority_reason: str = ""
    priority_breakdown: Dict[str, float] = Field(default_factory=dict)
    summary: str = ""
    recommended_action: str = ""
    deal_details: DealDetails = Field(default_factory=DealDetails)
    risk: RiskAssessment = Field(default_factory=RiskAssessment)
    source: AnalysisSource = AnalysisSource.LOCAL
    engine: str = ""
    warnings: List[str] = Field(default_factory=list)
    is_demo_mock: bool = Field(
        default=False,
        description="True only for bundled mock data from data/demo_analysis.json.",
    )

    @model_validator(mode="after")
    def _sync_source(self) -> "EmailAnalysis":
        if self.is_demo_mock:
            self.source = AnalysisSource.DEMO
        elif self.source == AnalysisSource.DEMO:
            self.is_demo_mock = True
        return self


class ReplyDraft(BaseModel):
    """Generated or edited response draft for an email."""

    model_config = ConfigDict(extra="ignore")

    email_id: str
    tone: ReplyTone = ReplyTone.PROFESSIONAL
    subject: str = ""
    body: str = ""
    notes: List[str] = Field(default_factory=list)
    no_reply_recommended: bool = False
    source: str = "template"  # "template" (local) or "live" (Adaption AI)
    is_demo_mock: bool = False


class AIProviderResponse(BaseModel):
    """Provider-independent response envelope for Phase 2 AI integrations."""

    model_config = ConfigDict(extra="ignore")

    text: str = ""
    structured_data: Optional[Dict[str, Any]] = None
    provider_name: str = "unconfigured"
    model_name: Optional[str] = None
    raw_metadata: Dict[str, Any] = Field(default_factory=dict)
