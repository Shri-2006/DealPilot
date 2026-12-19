"""Reusable UI rendering components for DealPilot."""

from __future__ import annotations

import html
from typing import Dict, List, Optional

import streamlit as st

from src.ai_provider import AIProvider
from src.config import MODE_DESCRIPTIONS, AppMode
from src.models import (
    AnalysisSource,
    CreatorProfile,
    EmailAnalysis,
    EmailCategory,
    EmailMessage,
    PriorityLevel,
    ReplyTone,
    RiskLevel,
)
from src.prioritizer import OPPORTUNITY_CATEGORIES
from src.readiness import assess_readiness
from src.reply_generator import generate_reply

CATEGORY_LABELS: Dict[EmailCategory, str] = {
    EmailCategory.PAID_SPONSORSHIP: "Paid Sponsorship",
    EmailCategory.PRODUCT_GIFTING: "Product Gifting",
    EmailCategory.AFFILIATE_OFFER: "Affiliate Offer",
    EmailCategory.AMBASSADOR_PARTNERSHIP: "Ambassador",
    EmailCategory.NEGOTIATION: "Negotiation",
    EmailCategory.MARKETING_SPAM: "Marketing Spam",
    EmailCategory.SUSPICIOUS_OFFER: "Suspicious",
    EmailCategory.IMPERSONATION: "Impersonation",
    EmailCategory.IRRELEVANT: "Irrelevant",
    EmailCategory.AMBIGUOUS_OFFER: "Ambiguous",
    EmailCategory.UNKNOWN: "Unclassified",
}

PRIORITY_LABELS: Dict[PriorityLevel, str] = {
    PriorityLevel.HIGH: "High",
    PriorityLevel.MEDIUM: "Medium",
    PriorityLevel.LOW: "Low",
    PriorityLevel.FLAGGED: "Flagged",
}

TONE_LABELS: Dict[ReplyTone, str] = {
    ReplyTone.PROFESSIONAL: "Professional",
    ReplyTone.WARM_ENTHUSIASTIC: "Warm & Enthusiastic",
    ReplyTone.FIRM_NEGOTIATION: "Firm Negotiation",
    ReplyTone.POLITE_DECLINE: "Polite Decline",
    ReplyTone.CLARIFYING_QUESTIONS: "Clarifying Questions",
}

def format_date(email: EmailMessage) -> str:
    """Format an email timestamp concisely for list rows and headers."""
    if not email.received_at:
        return "Date unavailable"
    return email.received_at.strftime("%b %d, %Y")


def format_currency(amount: Optional[float]) -> str:
    """Format a USD numeric value cleanly."""
    if amount is None:
        return "Not specified"
    if amount == 0:
        return "$0"
    return f"${amount:,.0f}"


def escape(text: Optional[str]) -> str:
    """HTML-escape text safely for custom card markup."""
    return html.escape(text or "")


MODE_BADGES = {
    AppMode.LOCAL: ("dp-demo-badge dp-mode-local", "LOCAL MODE &middot; RULES ENGINE"),
    AppMode.LIVE: ("dp-demo-badge dp-mode-live", "LIVE MODE &middot; ADAPTION AI (ON REQUEST)"),
    AppMode.DEMO: ("dp-demo-badge", "DEMO MODE &middot; MOCK DATA"),
}


def render_header(mode: AppMode = AppMode.LOCAL) -> None:
    """Render the top DealPilot branding header with the active-mode badge."""
    css, label = MODE_BADGES[mode]
    st.markdown(
        f"""
        <div class="dp-header">
            <div>
                <div class="dp-brand-row">
                    <span class="dp-logo-mark">DP</span>
                    <h1 class="dp-title">DealPilot</h1>
                </div>
                <p class="dp-tagline">
                    AI-assisted brand partnership inbox for creators and talent managers
                </p>
            </div>
            <div><span class="{css}">{label}</span></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption(MODE_DESCRIPTIONS[mode])


def is_flagged(analysis: EmailAnalysis) -> bool:
    return analysis.priority == PriorityLevel.FLAGGED or analysis.risk.level in (
        RiskLevel.HIGH,
        RiskLevel.CRITICAL,
    )


def compute_dashboard_metrics(
    emails: List[EmailMessage],
    analyses: Dict[str, EmailAnalysis],
) -> Dict[str, float]:
    """Aggregate KPIs from the actual analyses (guaranteed cash only is summed)."""
    total = len(emails)
    partnerships = flagged = excluded_offers = live = 0
    stated_cash = 0.0
    for email in emails:
        a = analyses.get(email.id)
        if not a:
            continue
        if a.source == AnalysisSource.LIVE:
            live += 1
        if is_flagged(a):
            flagged += 1
            continue
        if a.category in OPPORTUNITY_CATEGORIES:
            partnerships += 1
            d = a.deal_details
            if d.estimated_value_usd:
                stated_cash += d.estimated_value_usd
            elif d.cash_min_usd or d.commission_summary:
                excluded_offers += 1
    return {
        "total": total,
        "partnerships": partnerships,
        "flagged": flagged,
        "stated_cash": stated_cash,
        "excluded_offers": excluded_offers,
        "live": live,
    }


def render_dashboard_summary(
    emails: List[EmailMessage],
    analyses: Dict[str, EmailAnalysis],
    mode: AppMode = AppMode.LOCAL,
) -> None:
    """Render top-level KPI summary cards across the loaded inbox."""
    m = compute_dashboard_metrics(emails, analyses)
    source_sub = {
        AppMode.LOCAL: "Analysed by local rules engine",
        AppMode.LIVE: f"Local rules + {int(m['live'])} live-analysed",
        AppMode.DEMO: "Bundled mock analyses",
    }[mode]
    cols = st.columns(4, gap="medium")
    kpis = [
        ("Total Emails", f"{int(m['total'])}", source_sub),
        ("Potential Partnerships", f"{int(m['partnerships'])}", "Genuine offers, excluding flagged"),
        ("Flagged Messages", f"{int(m['flagged'])}", "High-risk: suspected scam / phishing"),
        (
            "Stated Cash Offers",
            f"${m['stated_cash']:,.0f}",
            f"Guaranteed fees only · {int(m['excluded_offers'])} range/commission offers not counted",
        ),
    ]
    for col, (label, value, sub) in zip(cols, kpis):
        with col:
            st.markdown(
                f"""
                <div class="dp-kpi-card">
                    <div class="dp-kpi-label">{escape(label)}</div>
                    <div class="dp-kpi-value">{escape(value)}</div>
                    <div class="dp-kpi-sub">{escape(sub)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)


def render_badges(analysis: Optional[EmailAnalysis]) -> str:
    """Build HTML badge spans for category and priority."""
    if not analysis:
        return '<span class="dp-badge dp-priority-low">Unclassified</span>'
    p_cls = f"dp-priority-{analysis.priority.value}"
    p_label = PRIORITY_LABELS.get(analysis.priority, analysis.priority.value.title())
    c_label = CATEGORY_LABELS.get(analysis.category, analysis.category.value.title())
    return (
        f'<span class="dp-badge {p_cls}">{escape(p_label)}</span>'
        f'<span class="dp-badge dp-cat-pill">{escape(c_label)}</span>'
    )


SOURCE_CHIPS = {
    AnalysisSource.LOCAL: ("dp-source-local", "LOCAL · deterministic rules engine"),
    AnalysisSource.LIVE: ("dp-source-live", "LIVE · "),
    AnalysisSource.DEMO: ("dp-source-demo", "DEMO · mock data, not a real analysis"),
}


def source_chip(analysis: EmailAnalysis) -> str:
    css, label = SOURCE_CHIPS[analysis.source]
    if analysis.source == AnalysisSource.LIVE:
        label += analysis.engine or "Adaption AI"
    return f'<span class="dp-source {css}">{escape(label)}</span>'


def _join(items: List[str], empty: str = "Not specified") -> str:
    return "; ".join(items) if items else empty


def _non_cash_value_text(deal) -> str:
    parts = []
    if deal.cash_min_usd is not None and deal.cash_max_usd is not None and deal.estimated_value_usd is None:
        parts.append(f"Range/options ${deal.cash_min_usd:,.0f}–${deal.cash_max_usd:,.0f} (not guaranteed)")
    if deal.product_value_usd is not None:
        parts.append(f"Product retail value ${deal.product_value_usd:,.0f} (not cash)")
    if deal.commission_summary:
        parts.append(f"Commission: {deal.commission_summary}")
    if deal.performance_bonus_usd is not None:
        parts.append(f"Bonus ${deal.performance_bonus_usd:,.0f} (conditional)")
    return "; ".join(parts) if parts else "None"


def render_readiness(analysis: EmailAnalysis) -> None:
    """Compact Deal Readiness checklist for genuine opportunities."""
    if analysis.category not in OPPORTUNITY_CATEGORIES or is_flagged(analysis):
        return
    readiness = assess_readiness(analysis.deal_details, analysis.category.value)
    symbols = {"specified": ("✓", "ok"), "partial": ("◐", "partial"), "missing": ("✗", "missing"), "n/a": ("–", "na")}
    rows = ""
    for item in readiness.items:
        sym, cls = symbols[item.status]
        detail = f' <span class="dp-muted-note">— {escape(item.detail)}</span>' if item.detail and item.status != "specified" else ""
        status_txt = {"specified": "Specified", "partial": "Partly specified", "missing": "Missing", "n/a": "Not applicable"}[item.status]
        rows += (
            f'<div class="dp-ready-row"><span class="dp-ready-{cls}">{sym}</span>'
            f"<span><strong>{escape(item.label)}</strong>: {status_txt}{detail}</span></div>"
        )
    pct = readiness.score_pct
    missing = [i.label.lower() for i in readiness.items if i.status in ("missing", "partial")]
    foot = (
        f'<div class="dp-muted-note" style="margin-top:0.4rem;">The reply draft will ask about: {escape(", ".join(missing[:4]))}.</div>'
        if missing
        else '<div class="dp-muted-note" style="margin-top:0.4rem;">All key terms are present.</div>'
    )
    st.markdown(
        f"""
        <div class="dp-card">
            <div class="dp-card-header">Deal Readiness &middot; {pct}% complete</div>
            <div style="background:#E2E8F0;border-radius:999px;height:8px;margin:0.1rem 0 0.6rem;">
                <div style="width:{pct}%;background:#0F766E;height:8px;border-radius:999px;"></div>
            </div>
            {rows}{foot}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_email_detail(
    email: EmailMessage,
    analysis: Optional[EmailAnalysis],
) -> None:
    """Render full email view plus extracted partnership, readiness and risk details.

    All email-derived text goes through ``escape()`` — untrusted content is never
    rendered as markdown/HTML (no remote images, links or scripts).
    """
    badge_html = render_badges(analysis)
    chip = source_chip(analysis) if analysis else ""
    sender_display = f"{escape(email.sender_name)} &lt;{escape(email.sender_email)}&gt;"
    received_display = format_date(email)

    st.markdown(
        f"""
        <div class="dp-card">
            <div style="margin-bottom:0.45rem;">{badge_html} {chip}</div>
            <div style="font-size:1.12rem;font-weight:700;color:#0F172A;margin-bottom:0.3rem;">
                {escape(email.subject)}
            </div>
            <div class="dp-email-meta">
                <strong>From:</strong> {sender_display}<br/>
                <strong>Received:</strong> {escape(received_display)}
                {f" &middot; <strong>Brand:</strong> {escape(email.brand_name)}" if email.brand_name else ""}
            </div>
            <div class="dp-email-body">{escape(email.body or "(Empty message body)")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not analysis:
        st.info("No analysis is available for this message yet.")
        return

    for warning in analysis.warnings:
        st.warning(warning)

    deal = analysis.deal_details
    risk = analysis.risk

    conf = (
        f" &middot; confidence estimate {analysis.category_confidence:.2f} (heuristic, not calibrated)"
        if analysis.category_confidence is not None
        else ""
    )
    st.markdown(
        f"""
        <div class="dp-card">
            <div class="dp-card-header">Classification &amp; Priority</div>
            <div class="dp-field-value"><strong>{escape(CATEGORY_LABELS.get(analysis.category, analysis.category.value))}</strong>{conf}</div>
            <div class="dp-muted-note" style="margin:0.15rem 0 0.5rem;">{escape(analysis.category_explanation or "")}</div>
            <div class="dp-field-value"><strong>Priority {analysis.priority_score:.0f}/100</strong> &mdash; {escape(analysis.priority_reason or "")}</div>
            <div class="dp-muted-note" style="margin-top:0.3rem;">{escape(analysis.summary or "")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
        <div class="dp-card">
            <div class="dp-card-header">Extracted Partnership Details</div>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.4rem 1.25rem;">
                <div>
                    <div class="dp-field-label">Proposed Compensation</div>
                    <div class="dp-field-value">{escape(deal.compensation_summary or "Not specified")}</div>
                </div>
                <div>
                    <div class="dp-field-label">Guaranteed Cash (stated)</div>
                    <div class="dp-field-value">{escape(format_currency(deal.estimated_value_usd) if deal.estimated_value_usd is not None else "None stated")}</div>
                </div>
                <div>
                    <div class="dp-field-label">Other Value (not guaranteed cash)</div>
                    <div class="dp-field-value">{escape(_non_cash_value_text(deal))}</div>
                </div>
                <div>
                    <div class="dp-field-label">Contact &middot; Brand</div>
                    <div class="dp-field-value">{escape(deal.contact_name or "Not given")} &middot; {escape(deal.brand_name or "Unknown")}</div>
                </div>
                <div>
                    <div class="dp-field-label">Deliverables</div>
                    <div class="dp-field-value">{escape(_join(deal.deliverables))}</div>
                </div>
                <div>
                    <div class="dp-field-label">Platforms</div>
                    <div class="dp-field-value">{escape(_join(deal.platforms))}</div>
                </div>
                <div>
                    <div class="dp-field-label">Deadlines &amp; Dates</div>
                    <div class="dp-field-value">{escape(_join(deal.deadlines))}</div>
                </div>
                <div>
                    <div class="dp-field-label">Campaign Requirements</div>
                    <div class="dp-field-value">{escape(_join(deal.campaign_requirements))}</div>
                </div>
                <div>
                    <div class="dp-field-label">Usage Rights</div>
                    <div class="dp-field-value">{escape(deal.usage_rights or "Not specified")}</div>
                </div>
                <div>
                    <div class="dp-field-label">Exclusivity</div>
                    <div class="dp-field-value">{escape(deal.exclusivity or "Not specified")}</div>
                </div>
                <div>
                    <div class="dp-field-label">Payment Terms</div>
                    <div class="dp-field-value">{escape(deal.payment_terms or "Not specified")}</div>
                </div>
                <div>
                    <div class="dp-field-label">Ambiguities to Clarify</div>
                    <div class="dp-field-value">{escape(_join(deal.ambiguities, "None noted"))}</div>
                </div>
            </div>
            <div class="dp-action-box">
                <strong>Recommended Next Action:</strong> {escape(analysis.recommended_action or "Review manually.")}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if deal.evidence:
        with st.expander("Source text supporting the extracted fields"):
            rows = "".join(
                f'<div class="dp-evidence"><strong>{escape(k.replace("_", " ").title())}:</strong> “{escape(v)}”</div>'
                for k, v in deal.evidence.items()
            )
            st.markdown(rows, unsafe_allow_html=True)

    render_readiness(analysis)

    # Risk assessment card
    level_txt = escape(risk.level.value.upper())
    if risk.level in (RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL) or risk.flags:
        flags_html = (
            "<ul style='margin:0.35rem 0 0 1.1rem;padding:0;'>"
            + "".join(f"<li>{escape(flag)}</li>" for flag in risk.flags)
            + "</ul>"
            if risk.flags
            else ""
        )
        box_cls = "dp-risk-box" if risk.level != RiskLevel.LOW else "dp-muted-note"
        st.markdown(
            f"""
            <div class="dp-card">
                <div class="dp-card-header">Risk Assessment ({level_txt} &middot; Score {risk.score:.0f}/100)</div>
                <div class="{box_cls}">
                    <strong>{escape(risk.explanation or "Potential risks detected.")}</strong>
                    {flags_html}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"""
            <div class="dp-card">
                <div class="dp-card-header">Risk Assessment ({level_txt} &middot; Score {risk.score:.0f}/100)</div>
                <div class="dp-muted-note">{escape(risk.explanation or "No risk indicators found.")}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def _draft_keys(email: EmailMessage, analysis: EmailAnalysis) -> Dict[str, str]:
    base = f"{email.id}__{analysis.source.value}"
    return {
        "body": f"draft_body_{base}",
        "subject": f"draft_subject_{base}",
        "meta": f"draft_meta_{base}",
        "notes": f"draft_notes_{base}",
        "tone": f"tone_select_{base}",
    }


def render_reply_assistant(
    email: EmailMessage,
    analysis: Optional[EmailAnalysis],
    profile: Optional[CreatorProfile],
    provider: Optional[AIProvider] = None,
    mode: AppMode = AppMode.LOCAL,
    live_allowed: bool = False,
    on_live_call=None,
) -> None:
    """Editable reply drafts, keyed per email *and* analysis source.

    Drafts never cross emails. A tone change regenerates only drafts the user has
    not edited. Live AI drafting happens only on an explicit button click.
    """
    st.markdown(
        '<div class="dp-card-header" style="margin-top:0.2rem;">Reply Assistant</div>',
        unsafe_allow_html=True,
    )
    if analysis is None:
        st.info("Analyze this email first to draft a reply.")
        return

    keys = _draft_keys(email, analysis)
    # Streamlit discards widget state for widgets not rendered on a run (e.g. when the
    # user opens another email). Restore edits from a persistent per-draft store.
    store = st.session_state.setdefault("draft_store", {})
    saved = store.get(keys["body"])
    if saved and keys["body"] not in st.session_state:
        st.session_state[keys["body"]] = saved["body"]
        st.session_state[keys["subject"]] = saved["subject"]
        st.session_state[keys["tone"]] = saved["tone"]
    live_button = mode == AppMode.LIVE and provider is not None and provider.is_configured()

    ctrl_col1, ctrl_col2, ctrl_col3 = st.columns([2, 1, 1.3] if live_button else [2, 1, 0.01], vertical_alignment="bottom")
    with ctrl_col1:
        selected_tone = st.selectbox(
            "Reply tone",
            options=list(ReplyTone),
            format_func=lambda t: TONE_LABELS.get(t, t.value),
            key=keys["tone"],
        )
    with ctrl_col2:
        generate_clicked = st.button("Generate Reply", key=f"gen_{keys['body']}", type="primary", use_container_width=True)
    live_clicked = False
    if live_button:
        with ctrl_col3:
            live_clicked = st.button(
                "Draft with AI",
                key=f"gen_live_{keys['body']}",
                use_container_width=True,
                disabled=not live_allowed,
                help="Makes one Adaption AI request." if live_allowed else "Live call limit reached for this session.",
            )

    def _store(draft) -> None:
        st.session_state[keys["body"]] = draft.body
        st.session_state[keys["subject"]] = draft.subject
        st.session_state[keys["notes"]] = draft
        st.session_state[keys["meta"]] = {"tone": selected_tone, "text": draft.body}

    if live_clicked:
        if on_live_call:
            on_live_call()
        with st.spinner("Drafting with Adaption AI…"):
            _store(generate_reply(email, analysis, tone=selected_tone, profile=profile, ai_provider=provider, use_ai=True))
    elif generate_clicked or keys["body"] not in st.session_state:
        _store(generate_reply(email, analysis, tone=selected_tone, profile=profile))
    else:
        meta = st.session_state.get(keys["meta"], {})
        if meta.get("tone") != selected_tone:
            if st.session_state.get(keys["body"]) == meta.get("text"):
                _store(generate_reply(email, analysis, tone=selected_tone, profile=profile))  # unedited -> follow tone
            else:
                st.caption("Tone changed — click Generate Reply to apply it (your edits are kept until then).")

    draft = st.session_state.get(keys["notes"])
    if draft is not None:
        if draft.no_reply_recommended:
            st.warning(" ".join(draft.notes) or "No reply recommended for this message.")
        else:
            for note in draft.notes:
                if note.startswith(("Suspected", "Medium risk", "Live AI")):
                    st.warning(note)
            st.caption(" · ".join(n for n in draft.notes if not n.startswith(("Suspected", "Medium risk", "Live AI"))))

    st.text_input("Subject", key=keys["subject"])
    edited_body = st.text_area(
        "Draft reply (editable)",
        key=keys["body"],
        height=190,
        placeholder="No draft recommended for this message." if draft is not None and draft.no_reply_recommended else "",
    )

    store[keys["body"]] = {
        "body": edited_body,
        "subject": st.session_state.get(keys["subject"], ""),
        "tone": selected_tone,
    }

    action_col1, action_col2, action_col3 = st.columns([1, 1, 2])
    with action_col1:
        download_payload = (
            f"To: {email.sender_email}\n"
            f"Subject: {st.session_state.get(keys['subject'], '')}\n\n"
            f"{edited_body}\n"
        )
        st.download_button(
            label="Download .txt",
            data=download_payload,
            file_name=f"reply_{email.id}.txt",
            mime="text/plain",
            use_container_width=True,
            key=f"dl_{keys['body']}",
        )
    with action_col2:
        show_copy = st.button("Copy View", key=f"copy_{keys['body']}", use_container_width=True)
    with action_col3:
        st.caption("Drafts are never sent automatically.")

    if show_copy:
        st.code(edited_body, language=None)


def render_creator_profile(profile: Optional[CreatorProfile]) -> None:
    """Render a clean summary of the fictional creator profile."""
    if not profile:
        st.warning("Creator profile could not be loaded from data/creator_profile.json.")
        return

    st.markdown(
        f"""
        <div class="dp-card">
            <div class="dp-card-header">Creator Profile</div>
            <div style="font-size:1.1rem;font-weight:700;color:#0F172A;">
                {escape(profile.creator_name)} <span style="font-weight:400;color:#64748B;">({escape(profile.handle)})</span>
            </div>
            <div class="dp-email-meta" style="margin-top:0.25rem;">
                <strong>Niche:</strong> {escape(profile.niche)}<br/>
                <strong>Location:</strong> {escape(profile.location)} &middot;
                <strong>Contact:</strong> {escape(profile.email)}
            </div>
            <div class="dp-field-value">{escape(profile.bio)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col1, col2 = st.columns(2, gap="medium")
    with col1:
        st.markdown('<div class="dp-card"><div class="dp-card-header">Platforms &amp; Engagement</div>', unsafe_allow_html=True)
        if profile.platforms:
            rows = [
                {
                    "Platform": p.platform,
                    "Handle": p.handle,
                    "Followers": f"{p.followers:,}",
                    "Avg Views": f"{p.avg_views:,}" if p.avg_views is not None else "—",
                    "Engagement": f"{p.engagement_rate * 100:.1f}%",
                }
                for p in profile.platforms
            ]
            st.dataframe(rows, use_container_width=True, hide_index=True)
        st.markdown("</div>", unsafe_allow_html=True)

        st.markdown(
            f"""
            <div class="dp-card">
                <div class="dp-card-header">Partnership Fit &amp; Preferences</div>
                <div class="dp-field-label">Preferred Categories</div>
                <div class="dp-field-value">{escape(", ".join(profile.preferred_categories) or "Not listed")}</div>
                <div class="dp-field-label">Excluded Categories</div>
                <div class="dp-field-value">{escape(", ".join(profile.excluded_categories) or "None")}</div>
                <div class="dp-field-label">Preferred Tone</div>
                <div class="dp-field-value">{escape(str(profile.communication_preferences.get("preferred_tone", "Not specified")))}</div>
                <div class="dp-field-label">Standard Payment Terms</div>
                <div class="dp-field-value">{escape(str(profile.communication_preferences.get("payment_terms", "Not specified")))}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col2:
        st.markdown('<div class="dp-card"><div class="dp-card-header">Indicative Sponsorship Rates (USD)</div>', unsafe_allow_html=True)
        if profile.indicative_rates_usd:
            rate_rows = [
                {
                    "Format": key.replace("_", " ").title(),
                    "Min (USD)": f"${val.min:,.0f}",
                    "Max (USD)": f"${val.max:,.0f}",
                }
                for key, val in profile.indicative_rates_usd.items()
            ]
            st.dataframe(rate_rows, use_container_width=True, hide_index=True)
        st.markdown("</div>", unsafe_allow_html=True)

        demographics = profile.audience_demographics
        regions = demographics.get("top_regions", [])
        region_str = ", ".join(
            f"{r.get('region', '')} ({r.get('share', 0) * 100:.0f}%)" for r in regions
        )
        interests_str = ", ".join(demographics.get("interests", []))
        st.markdown(
            f"""
            <div class="dp-card">
                <div class="dp-card-header">Audience Demographics</div>
                <div class="dp-field-label">Primary Age Range</div>
                <div class="dp-field-value">{escape(str(demographics.get("primary_age_range", "Not specified")))}</div>
                <div class="dp-field-label">Top Regions</div>
                <div class="dp-field-value">{escape(region_str or "Not specified")}</div>
                <div class="dp-field-label">Core Interests</div>
                <div class="dp-field-value">{escape(interests_str or "Not specified")}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
