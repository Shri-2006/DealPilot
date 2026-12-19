"""DealPilot — Streamlit entry point.

Run locally with:
    streamlit run app.py

Modes (see README): LOCAL (default, deterministic, no network), LIVE (Adaption AI
on explicit button clicks, local fallback) and DEMO (bundled mock data).
"""

from __future__ import annotations

import hashlib
from typing import Dict, List, Optional

import streamlit as st
from dotenv import load_dotenv

from src.ai_provider import AIProvider, get_ai_provider
from src.config import AppMode, get_mode, max_live_calls
from src.data_loader import load_creator_profile, load_demo_analyses, load_emails
from src.exporter import export_analyses_json
from src.models import (
    AnalysisSource,
    CreatorProfile,
    EmailAnalysis,
    EmailCategory,
    EmailMessage,
    PriorityLevel,
)
from src.prioritizer import analyze_email, analyze_local
from ui.components import (
    CATEGORY_LABELS,
    PRIORITY_LABELS,
    format_date,
    render_creator_profile,
    render_dashboard_summary,
    render_email_detail,
    render_header,
    render_reply_assistant,
)
from ui.styles import CUSTOM_CSS

load_dotenv()

st.set_page_config(
    page_title="DealPilot — Brand Partnership Inbox",
    page_icon="✉️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

MODE_LABELS = {
    AppMode.LOCAL.value: "Local (rules engine)",
    AppMode.LIVE.value: "Live (Adaption AI)",
    AppMode.DEMO.value: "Demo (mock data)",
}
MAX_CUSTOM_BODY_CHARS = 20_000


# --------------------------------------------------------------------------
# State helpers
# --------------------------------------------------------------------------


def _safe_local(email: EmailMessage, profile: Optional[CreatorProfile]) -> EmailAnalysis:
    """Local analysis that can never crash the page."""
    try:
        return analyze_local(email, profile)
    except Exception as exc:  # defensive: show a labelled placeholder instead of a stack trace
        return EmailAnalysis(
            email_id=email.id,
            summary="Analysis failed for this message.",
            warnings=[f"Local analysis error ({type(exc).__name__}). The message is shown unanalysed."],
            source=AnalysisSource.LOCAL,
            engine="local (error)",
        )


def _init_session_state() -> None:
    ss = st.session_state
    if "emails" not in ss:
        ss["emails"] = load_emails()
    if "creator_profile" not in ss:
        ss["creator_profile"] = load_creator_profile()
    if "local_analyses" not in ss:
        ss["local_analyses"] = {e.id: _safe_local(e, ss["creator_profile"]) for e in ss["emails"]}
    if "demo_analyses" not in ss:
        ss["demo_analyses"] = load_demo_analyses()
    if "provider" not in ss:
        ss["provider"] = get_ai_provider()
    if "mode" not in ss:
        ss["mode"] = get_mode().value
    ss.setdefault("live_cache", {})
    ss.setdefault("live_msgs", {})
    ss.setdefault("live_calls", 0)
    ss.setdefault("custom_email", None)
    ss.setdefault("custom_analysis", None)
    ss.setdefault("custom_msgs", [])
    if "selected_email_id" not in ss:
        ss["selected_email_id"] = None  # select the first sorted result


def _provider() -> AIProvider:
    return st.session_state["provider"]


def _live_key(email: EmailMessage, profile: Optional[CreatorProfile]) -> str:
    """Cache key from email content + provider model + creator profile."""
    h = hashlib.sha256()
    for part in (
        email.sender_name,
        email.sender_email,
        email.brand_name,
        email.subject,
        email.body,
        getattr(_provider(), "model", ""),
        profile.model_dump_json() if profile else "",
    ):
        h.update((part or "").encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def _live_remaining() -> int:
    return max(0, max_live_calls() - st.session_state["live_calls"])


def _count_live_call() -> None:
    st.session_state["live_calls"] += 1


def _effective_analyses(mode: AppMode) -> Dict[str, EmailAnalysis]:
    """Best available analysis per email for the active mode (never mixes sources silently)."""
    ss = st.session_state
    if mode == AppMode.DEMO:
        return ss["demo_analyses"]
    result = dict(ss["local_analyses"])
    if mode == AppMode.LIVE:
        for email in ss["emails"]:
            cached = ss["live_cache"].get(_live_key(email, ss["creator_profile"]))
            if cached is not None:
                result[email.id] = cached
    return result


def _run_live(email: EmailMessage, profile: Optional[CreatorProfile]) -> EmailAnalysis:
    """One explicit live request. Cached on success; failures surface a warning."""
    _count_live_call()
    with st.spinner("Analyzing with Adaption AI…"):
        result = analyze_email(email, profile=profile, ai_provider=_provider())
    return result


# --------------------------------------------------------------------------
# Inbox
# --------------------------------------------------------------------------


def _filter_emails(
    emails: List[EmailMessage],
    analyses: Dict[str, EmailAnalysis],
    query: str,
    selected_category: str,
    selected_priority: str,
) -> List[EmailMessage]:
    """Filter inbox emails by search query, category, and priority."""
    q = query.strip().lower()
    results: List[EmailMessage] = []
    for email in emails:
        analysis = analyses.get(email.id)
        if selected_category != "All":
            cat_val = analysis.category.value if analysis else EmailCategory.UNKNOWN.value
            if cat_val != selected_category:
                continue
        if selected_priority != "All":
            pri_val = analysis.priority.value if analysis else PriorityLevel.LOW.value
            if pri_val != selected_priority:
                continue
        if q:
            haystack = " ".join(
                [email.sender_name, email.sender_email, email.brand_name or "", email.subject, email.body]
            ).lower()
            if q not in haystack:
                continue
        results.append(email)
    return results


def _render_live_controls(email: EmailMessage, profile: Optional[CreatorProfile]) -> None:
    """Explicit live-analysis action for the selected email (LIVE mode only)."""
    ss = st.session_state
    provider = _provider()
    if not provider.is_configured():
        reason = getattr(provider, "reason", "Adaption AI is not configured.")
        st.info(f"Live AI unavailable: {reason} The local analysis below is shown instead.")
        return
    key = _live_key(email, profile)
    cached = key in ss["live_cache"]
    remaining = _live_remaining()
    col_btn, col_note = st.columns([1, 2.4], vertical_alignment="center")
    with col_btn:
        clicked = st.button(
            "Re-run live analysis" if cached else "Analyze with Adaption AI",
            key=f"live_btn_{email.id}",
            type="secondary" if cached else "primary",
            disabled=remaining <= 0,
            width="stretch",
        )
    with col_note:
        st.caption(
            ("Live result shown below. " if cached else "Showing local analysis. ")
            + f"One request per click · cached · {remaining} live calls left this session."
        )
    if clicked and _live_remaining() > 0:
        result = _run_live(email, profile)
        if result.source == AnalysisSource.LIVE:
            ss["live_cache"][key] = result
            ss["live_msgs"].pop(email.id, None)
        else:
            ss["live_cache"].pop(key, None)
            ss["live_msgs"][email.id] = result.warnings or ["Live analysis did not complete."]
        st.rerun()
    for msg in ss["live_msgs"].get(email.id, []):
        st.warning(msg)


def _render_inbox_tab(
    emails: List[EmailMessage],
    analyses: Dict[str, EmailAnalysis],
    profile: Optional[CreatorProfile],
    mode: AppMode,
) -> None:
    """Render the searchable inbox list and side-by-side detail/reply workspace."""
    if not emails:
        st.warning("No emails found. Verify data/sample_emails.json is present and valid.")
        return

    f_col1, f_col2, f_col3, f_col4 = st.columns([2.0, 1.1, 1.0, 1.0], gap="medium")
    with f_col1:
        search_query = st.text_input(
            "Search inbox",
            key="search_query",
            placeholder="Search by sender, brand, subject, or keyword...",
            label_visibility="collapsed",
        )
    with f_col2:
        cat_choices = ["All"] + [c.value for c in EmailCategory if c != EmailCategory.UNKNOWN]
        category_filter = st.selectbox(
            "Category filter",
            options=cat_choices,
            key="category_filter",
            format_func=lambda v: "All Categories" if v == "All" else CATEGORY_LABELS.get(EmailCategory(v), v.title()),
            label_visibility="collapsed",
        )
    with f_col3:
        pri_choices = ["All"] + [p.value for p in PriorityLevel]
        priority_filter = st.selectbox(
            "Priority filter",
            options=pri_choices,
            key="priority_filter",
            format_func=lambda v: "All Priorities" if v == "All" else PRIORITY_LABELS.get(PriorityLevel(v), v.title()),
            label_visibility="collapsed",
        )
    with f_col4:
        sort_by = st.selectbox(
            "Sort",
            options=["Highest priority", "Newest first"],
            key="sort_by",
            label_visibility="collapsed",
        )

    filtered = _filter_emails(emails, analyses, search_query, category_filter, priority_filter)
    if sort_by == "Highest priority":
        filtered = sorted(
            filtered,
            key=lambda e: (-(analyses[e.id].priority_score if e.id in analyses else 0.0), e.id),
        )

    if not filtered:
        st.info("No messages match the current search and filter criteria.")
        return

    current_id = st.session_state.get("selected_email_id")
    filtered_ids = [e.id for e in filtered]
    if current_id not in filtered_ids:
        current_id = filtered_ids[0]
        st.session_state["selected_email_id"] = current_id

    list_col, detail_col = st.columns([1.05, 1.75], gap="large")

    with list_col:
        st.caption(f"Showing {len(filtered)} of {len(emails)} messages")
        scroll_box = st.container(height=690, border=False)
        with scroll_box:
            for email in filtered:
                analysis = analyses.get(email.id)
                is_selected = email.id == current_id
                if analysis:
                    pri_label = f"{PRIORITY_LABELS.get(analysis.priority, 'Low')} · {analysis.priority_score:.0f}"
                    cat_label = CATEGORY_LABELS.get(analysis.category, "Unknown")
                else:
                    pri_label, cat_label = "Unclassified", "Unknown"
                preview = (email.body or "").replace("\n", " ").strip()
                if len(preview) > 90:
                    preview = preview[:87].rstrip() + "..."

                with st.container(border=True):
                    top_left, top_right = st.columns([3, 1])
                    with top_left:
                        st.text(email.sender_name)  # st.text: untrusted strings are never parsed as markdown
                    with top_right:
                        st.caption(format_date(email))
                    st.text(email.subject)
                    st.caption(f"{pri_label} · {cat_label}")
                    st.text(preview)
                    if st.button(
                        "Selected" if is_selected else "Open",
                        key=f"select_{email.id}",
                        type="primary" if is_selected else "secondary",
                        width="stretch",
                        disabled=is_selected,
                    ):
                        st.session_state["selected_email_id"] = email.id
                        st.rerun()

    with detail_col:
        selected_email = next((e for e in filtered if e.id == current_id), filtered[0])
        if mode == AppMode.LIVE:
            _render_live_controls(selected_email, profile)
            analyses = _effective_analyses(mode)  # pick up a result cached by the click handler
        selected_analysis = analyses.get(selected_email.id)
        render_email_detail(selected_email, selected_analysis)
        with st.container(border=True):
            render_reply_assistant(
                selected_email,
                selected_analysis,
                profile,
                provider=_provider() if mode == AppMode.LIVE else None,
                mode=mode,
                live_allowed=_live_remaining() > 0,
                on_live_call=_count_live_call,
            )


# --------------------------------------------------------------------------
# Custom email
# --------------------------------------------------------------------------


def _custom_email_id(sender_name: str, sender_email: str, subject: str, body: str, brand: str) -> str:
    digest = hashlib.sha256(repr((sender_name, sender_email, subject, body, brand)).encode()).hexdigest()[:24]
    return f"custom_{digest}"


def _render_custom_analysis_tab(profile: Optional[CreatorProfile], mode: AppMode) -> None:
    """Paste any email and get a real analysis (local rules, or live AI on request)."""
    st.markdown(
        """
        <div class="dp-card">
            <div class="dp-card-header">Analyze Any Email</div>
            <p class="dp-muted-note" style="margin-bottom:0;">
                Use a fictional or public email without private details. Local analysis runs here.
                Choosing AI analysis or drafting sends the message to Adaption.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if mode == AppMode.DEMO:
        st.info(
            "Demo mode only contains pre-written mock analyses for the 40 bundled emails, so custom emails "
            "are not analysed here. Switch to **Local** or **Live** mode at the top of the page."
        )
        return

    provider = _provider()
    live_ready = mode == AppMode.LIVE and provider.is_configured()
    with st.form("custom_email_form"):
        c1, c2 = st.columns(2)
        with c1:
            sender_name = st.text_input("Sender name", key="custom_sender_name", placeholder="e.g., Alex Morgan")
            sender_email = st.text_input("Sender email", key="custom_sender_email", placeholder="alex@brand.example.com")
        with c2:
            brand_name = st.text_input("Brand name (optional)", key="custom_brand", placeholder="e.g., StudioCraft Audio")
            subject = st.text_input("Subject", key="custom_subject", placeholder="e.g., Q1 YouTube sponsorship inquiry")
        body = st.text_area("Email body", key="custom_body", height=180, placeholder="Paste the full email message here...")
        b1, b2, _spacer = st.columns([1, 1.4, 3])
        with b1:
            local_submit = st.form_submit_button("Analyze Email", type="primary")
        with b2:
            live_submit = (
                st.form_submit_button(
                    "Analyze with Adaption AI",
                    disabled=_live_remaining() <= 0,
                )
                if live_ready
                else False
            )
    if mode == AppMode.LIVE and not live_ready:
        st.caption(f"Live AI unavailable: {getattr(provider, 'reason', 'not configured')} Local analysis still works.")

    if local_submit or live_submit:
        if not body.strip() and not subject.strip():
            st.warning("Please enter at least a subject or an email body before analyzing.")
        else:
            custom_msg = EmailMessage(
                id=_custom_email_id(sender_name, sender_email, subject, body, brand_name),
                sender_name=sender_name.strip() or "Unknown Sender",
                sender_email=sender_email.strip(),
                brand_name=brand_name.strip() or None,
                subject=subject.strip() or "(No subject)",
                body=body.strip()[:MAX_CUSTOM_BODY_CHARS],
            )
            if live_submit and _live_remaining() > 0:
                result = _run_live(custom_msg, profile)
            else:
                result = _safe_local(custom_msg, profile)
            st.session_state["custom_email"] = custom_msg
            st.session_state["custom_analysis"] = result

    preview_msg = st.session_state.get("custom_email")
    preview_analysis = st.session_state.get("custom_analysis")
    if preview_msg and preview_analysis and mode == AppMode.LOCAL and preview_analysis.source == AnalysisSource.LIVE:
        preview_analysis = _safe_local(preview_msg, profile)
    if preview_msg and preview_analysis:
        st.divider()
        render_email_detail(preview_msg, preview_analysis)
        with st.container(border=True):
            render_reply_assistant(
                preview_msg,
                preview_analysis,
                profile,
                provider=provider if mode == AppMode.LIVE else None,
                mode=mode,
                live_allowed=_live_remaining() > 0,
                on_live_call=_count_live_call,
            )


# --------------------------------------------------------------------------
# Bootstrap
# --------------------------------------------------------------------------


def main() -> None:
    """Application bootstrap."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    _init_session_state()

    mode_col, _ = st.columns([2.2, 3])
    with mode_col:
        st.radio(
            "Mode",
            options=list(MODE_LABELS.keys()),
            format_func=lambda v: MODE_LABELS[v],
            key="mode",
            horizontal=True,
        )
    mode = AppMode(st.session_state["mode"])
    profile = st.session_state["creator_profile"]
    emails = st.session_state["emails"]
    analyses = _effective_analyses(mode)

    render_header(mode)
    render_dashboard_summary(emails, analyses, mode)

    tab_inbox, tab_custom, tab_profile = st.tabs(["Inbox", "Analyze Custom Email", "Creator Profile"])
    with tab_inbox:
        _render_inbox_tab(emails, analyses, profile, mode)
    with tab_custom:
        _render_custom_analysis_tab(profile, mode)
    with tab_profile:
        render_creator_profile(profile)

    with st.expander("Export results (generic JSON — not an official Arena submission)"):
        st.download_button(
            "Download analysis JSON",
            data=export_analyses_json(emails, _effective_analyses(mode)),
            file_name=f"dealpilot_analysis_{mode.value}.json",
            mime="application/json",
        )


if __name__ == "__main__":
    main()
