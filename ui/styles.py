"""Custom CSS styling for DealPilot's SaaS-inspired Streamlit interface."""

from __future__ import annotations

CUSTOM_CSS = """
<style>
    /* Global layout and typography */
    .stApp {
        background-color: #F8FAFC;
        color: #0F172A;
    }

    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2.2rem;
        max-width: 1420px;
    }

    /* Hide default Streamlit chrome that makes apps look generic */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header[data-testid="stHeader"] {
        background: transparent;
        height: 0.5rem;
    }

    /* Header bar */
    .dp-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1rem 1.35rem;
        margin-bottom: 1rem;
    }

    .dp-brand-row {
        display: flex;
        align-items: center;
        gap: 0.7rem;
    }

    .dp-logo-mark {
        width: 34px;
        height: 34px;
        border-radius: 8px;
        background-color: #0F766E;
        color: #FFFFFF;
        font-weight: 700;
        font-size: 0.95rem;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        letter-spacing: 0.02em;
    }

    .dp-title {
        font-size: 1.35rem;
        font-weight: 700;
        color: #0F172A;
        margin: 0;
        padding: 0 !important;
        line-height: 1.2;
    }

    .dp-tagline {
        font-size: 0.88rem;
        color: #475569;
        margin: 0.15rem 0 0 0;
    }

    .dp-demo-badge {
        display: inline-flex;
        align-items: center;
        gap: 0.4rem;
        background-color: #FFFBEB;
        color: #92400E;
        border: 1px solid #FDE68A;
        border-radius: 999px;
        padding: 0.35rem 0.8rem;
        font-size: 0.76rem;
        font-weight: 600;
        letter-spacing: 0.02em;
        white-space: nowrap;
    }

    /* KPI Summary Cards */
    .dp-kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 0.9rem 1.05rem;
        min-height: 7.25rem;
    }

    .dp-kpi-label {
        font-size: 0.74rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #64748B;
        margin-bottom: 0.25rem;
    }

    .dp-kpi-value {
        font-size: 1.55rem;
        font-weight: 700;
        color: #0F172A;
        line-height: 1.2;
    }

    .dp-kpi-sub {
        font-size: 0.76rem;
        color: #64748B;
        margin-top: 0.2rem;
    }

    /* Surface cards */
    .dp-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 1.15rem 1.25rem;
        margin-bottom: 0.85rem;
    }

    .dp-card-header {
        font-size: 0.92rem;
        font-weight: 700;
        color: #0F172A;
        margin-bottom: 0.65rem;
        padding-bottom: 0.45rem;
        border-bottom: 1px solid #F1F5F9;
    }

    /* Badges */
    .dp-badge {
        display: inline-block;
        padding: 0.18rem 0.52rem;
        border-radius: 999px;
        font-size: 0.70rem;
        font-weight: 600;
        line-height: 1.3;
        margin-right: 0.35rem;
        border: 1px solid transparent;
    }

    .dp-priority-high {
        background-color: #ECFDF5;
        color: #065F46;
        border-color: #A7F3D0;
    }

    .dp-priority-medium {
        background-color: #EFF6FF;
        color: #1E40AF;
        border-color: #BFDBFE;
    }

    .dp-priority-low {
        background-color: #F1F5F9;
        color: #475569;
        border-color: #CBD5E1;
    }

    .dp-priority-flagged {
        background-color: #FEF2F2;
        color: #991B1B;
        border-color: #FECACA;
    }

    .dp-cat-pill {
        background-color: #F8FAFC;
        color: #334155;
        border-color: #CBD5E1;
    }

    /* Email body display */
    .dp-email-meta {
        font-size: 0.84rem;
        color: #475569;
        margin-bottom: 0.75rem;
        line-height: 1.5;
    }

    .dp-email-body {
        background-color: #F8FAFC;
        border: 1px solid #E2E8F0;
        border-radius: 8px;
        padding: 0.9rem 1rem;
        font-size: 0.88rem;
        color: #1E293B;
        line-height: 1.6;
        white-space: pre-wrap;
    }

    /* Callout boxes */
    .dp-action-box {
        background-color: #F0FDFA;
        border: 1px solid #99F6E4;
        border-radius: 8px;
        padding: 0.7rem 0.9rem;
        font-size: 0.86rem;
        color: #115E59;
        margin-top: 0.5rem;
    }

    .dp-risk-box {
        background-color: #FEF2F2;
        border: 1px solid #FECACA;
        border-radius: 8px;
        padding: 0.7rem 0.9rem;
        font-size: 0.84rem;
        color: #991B1B;
        margin-top: 0.5rem;
    }

    .dp-muted-note {
        font-size: 0.76rem;
        color: #64748B;
    }

    /* Detail grid items */
    .dp-field-label {
        font-size: 0.72rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: #64748B;
        margin-top: 0.55rem;
        margin-bottom: 0.15rem;
    }

    .dp-field-value {
        font-size: 0.86rem;
        color: #0F172A;
        line-height: 1.45;
    }

    /* Tabs refinement */
    button[data-baseweb="tab"] {
        font-weight: 600 !important;
        font-size: 0.88rem !important;
        color: #475569 !important;
    }

    button[data-baseweb="tab"][aria-selected="true"] {
        color: #0F766E !important;
    }

    /* Compact buttons inside inbox list */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 10px;
    }
    /* Mode badges (LOCAL / LIVE / DEMO) */
    .dp-mode-local { background:#ECFDF5; color:#065F46; border-color:#A7F3D0; }
    .dp-mode-live { background:#EFF6FF; color:#1E40AF; border-color:#BFDBFE; }

    /* Result-source chip */
    .dp-source {
        display:inline-block; font-size:0.72rem; font-weight:600; border-radius:6px;
        padding:0.12rem 0.5rem; margin-left:0.4rem; border:1px solid #CBD5E1; color:#334155; background:#F8FAFC;
    }
    .dp-source-demo { background:#FFFBEB; color:#92400E; border-color:#FDE68A; }
    .dp-source-live { background:#EFF6FF; color:#1E40AF; border-color:#BFDBFE; }
    .dp-source-local { background:#ECFDF5; color:#065F46; border-color:#A7F3D0; }

    /* Deal readiness */
    .dp-ready-row { display:flex; gap:0.5rem; font-size:0.84rem; padding:0.18rem 0; color:#0F172A; }
    .dp-ready-ok { color:#047857; font-weight:700; width:1.1rem; }
    .dp-ready-partial { color:#B45309; font-weight:700; width:1.1rem; }
    .dp-ready-missing { color:#B91C1C; font-weight:700; width:1.1rem; }
    .dp-ready-na { color:#94A3B8; font-weight:700; width:1.1rem; }
    .dp-evidence { font-size:0.8rem; color:#334155; border-left:3px solid #99F6E4; padding:0.1rem 0 0.1rem 0.6rem; margin:0.25rem 0; }
</style>
"""
