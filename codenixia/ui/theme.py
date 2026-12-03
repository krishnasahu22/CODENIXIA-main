"""Premium SaaS visual theme, page guide cards, and reusable UI components."""

from __future__ import annotations

import html
from typing import Callable

import streamlit as st

NAVY_DARK = "#0B1E3D"
NAVY_MID = "#0F274D"
BLUE_ACCENT = "#1D4ED8"
BLUE_SOFT = "#EFF6FF"
BORDER_COLOR = "#E2E8F0"
SLATE_TEXT = "#475569"

_STATUS_COLORS: dict[str, tuple[str, str]] = {
    "New": ("#DBEAFE", "#1E40AF"),
    "Contacted": ("#E0F2FE", "#0369A1"),
    "Qualified": ("#EDE9FE", "#5B21B6"),
    "Proposal Sent": ("#FEF3C7", "#92400E"),
    "Converted": ("#DCFCE7", "#166534"),
    "Lost": ("#FEE2E2", "#991B1B"),
    "Active": ("#DCFCE7", "#166534"),
    "Onboarding": ("#DBEAFE", "#1E40AF"),
    "Paused": ("#FEF3C7", "#92400E"),
    "Completed": ("#E2E8F0", "#334155"),
    "Success": ("#DCFCE7", "#166534"),
    "Failed": ("#FEE2E2", "#991B1B"),
    "Error": ("#FEE2E2", "#991B1B"),
    "Warning": ("#FEF3C7", "#92400E"),
    "Skipped": ("#F1F5F9", "#475569"),
    "Info": ("#E0F2FE", "#0369A1"),
}


def inject_saas_theme() -> None:
    """Apply CODENIXIA navy-blue, white, and subtle blue SaaS styling."""
    st.markdown(
        """
        <style>
        :root {
            --cx-navy-dark: #0B1E3D;
            --cx-navy-mid: #0F274D;
            --cx-blue: #1D4ED8;
            --cx-blue-hover: #1E40AF;
            --cx-blue-soft: #EFF6FF;
            --cx-border: #E2E8F0;
            --cx-text: #0F172A;
            --cx-muted: #475569;
        }

        html, body, [class*="css"] {
            font-family: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
            color: var(--cx-text);
            scroll-behavior: smooth;
        }

        .stApp {
            background-color: #F8FAFC;
        }

        @keyframes cxFadeSlideUp {
            from {
                opacity: 0;
                transform: translateY(8px);
            }
            to {
                opacity: 1;
                transform: translateY(0);
            }
        }

        @keyframes cxFadeIn {
            from {
                opacity: 0;
            }
            to {
                opacity: 1;
            }
        }

        @keyframes cxSoftPulse {
            0%, 100% {
                opacity: 0.9;
                transform: scale(1);
            }
            50% {
                opacity: 0.45;
                transform: scale(1.18);
            }
        }

        /* Sidebar styling in deep navy blue */
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0B1E3D 0%, #0F274D 100%);
            border-right: 1px solid rgba(255, 255, 255, 0.08);
            transition: width 0.25s cubic-bezier(0.22, 1, 0.36, 1),
                        transform 0.25s cubic-bezier(0.22, 1, 0.36, 1);
        }

        section[data-testid="stSidebar"] * {
            color: #E2E8F0;
        }

        section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"] {
            border-radius: 8px;
            margin: 2px 6px;
            padding: 6px 10px;
            transition: background-color 0.18s ease,
                        transform 0.18s cubic-bezier(0.22, 1, 0.36, 1),
                        box-shadow 0.18s ease;
        }

        section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:hover {
            background-color: rgba(59, 130, 246, 0.20);
            transform: translateX(3px);
        }

        section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"] {
            background-color: #1D4ED8;
            color: #FFFFFF;
            font-weight: 600;
            box-shadow: 0 2px 10px rgba(29, 78, 216, 0.38);
        }

        section[data-testid="stSidebar"] button {
            background-color: rgba(255, 255, 255, 0.10) !important;
            color: #FFFFFF !important;
            border: 1px solid rgba(255, 255, 255, 0.22) !important;
            transition: background-color 0.18s ease, transform 0.15s ease !important;
        }

        section[data-testid="stSidebar"] button:hover {
            background-color: rgba(255, 255, 255, 0.18) !important;
            transform: translateY(-1px);
        }

        /* Consistent primary and secondary buttons */
        .stButton > button,
        div[data-testid="stFormSubmitButton"] > button,
        div[data-testid="stDownloadButton"] > button {
            border-radius: 8px;
            font-weight: 500;
            transition: background-color 0.18s ease,
                        border-color 0.18s ease,
                        box-shadow 0.18s ease,
                        transform 0.14s cubic-bezier(0.22, 1, 0.36, 1);
        }

        .stButton > button:hover,
        div[data-testid="stFormSubmitButton"] > button:hover,
        div[data-testid="stDownloadButton"] > button:hover {
            transform: translateY(-1px);
            box-shadow: 0 4px 12px rgba(15, 39, 77, 0.10);
        }

        .stButton > button:active,
        div[data-testid="stFormSubmitButton"] > button:active,
        div[data-testid="stDownloadButton"] > button:active {
            transform: translateY(0) scale(0.99);
        }

        .stButton > button[kind="primary"],
        div[data-testid="stFormSubmitButton"] > button,
        div[data-testid="stDownloadButton"] > button[kind="primary"] {
            background-color: #1D4ED8;
            color: #FFFFFF;
            border: 1px solid #1D4ED8;
            font-weight: 600;
        }

        .stButton > button[kind="primary"]:hover,
        div[data-testid="stFormSubmitButton"] > button:hover,
        div[data-testid="stDownloadButton"] > button[kind="primary"]:hover {
            background-color: #1E40AF;
            border-color: #1E40AF;
            box-shadow: 0 6px 16px rgba(29, 78, 216, 0.24);
        }

        /* Smooth Inputs, Expanders, Tabs, Alerts, and Charts */
        div[data-baseweb="input"] > div,
        div[data-baseweb="select"] > div,
        div[data-baseweb="textarea"] > div {
            transition: border-color 0.18s ease, box-shadow 0.18s ease;
        }

        div[data-testid="stAlert"] {
            animation: cxFadeSlideUp 0.24s cubic-bezier(0.22, 1, 0.36, 1) both;
            border-radius: 10px;
        }

        div[data-testid="stExpander"] {
            border-radius: 12px;
            transition: box-shadow 0.2s ease, border-color 0.2s ease;
        }

        div[data-testid="stExpander"]:hover {
            box-shadow: 0 4px 14px rgba(15, 23, 42, 0.05);
        }

        button[data-baseweb="tab"] {
            transition: color 0.18s ease, background-color 0.18s ease;
        }

        div[data-testid="stPlotlyChart"],
        div[data-testid="stDataFrame"],
        div[data-testid="stChatMessage"] {
            animation: cxFadeSlideUp 0.30s cubic-bezier(0.22, 1, 0.36, 1) both;
        }

        /* Hero Banner & Cards */
        .cx-hero-banner {
            background: linear-gradient(135deg, #0B1E3D 0%, #1E3A8A 100%);
            padding: 24px 28px;
            border-radius: 14px;
            color: #FFFFFF;
            margin-bottom: 18px;
            box-shadow: 0 8px 24px rgba(11, 30, 61, 0.16);
            animation: cxFadeSlideUp 0.30s cubic-bezier(0.22, 1, 0.36, 1) both;
        }

        .cx-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 18px 20px;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
            margin-bottom: 14px;
            animation: cxFadeSlideUp 0.28s cubic-bezier(0.22, 1, 0.36, 1) both;
            transition: transform 0.20s cubic-bezier(0.22, 1, 0.36, 1),
                        box-shadow 0.20s ease,
                        border-color 0.20s ease;
        }

        .cx-card:hover {
            transform: translateY(-2px);
            border-color: #BFDBFE;
            box-shadow: 0 6px 18px rgba(15, 39, 77, 0.07);
        }

        .cx-kpi-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-top: 3px solid #1D4ED8;
            border-radius: 12px;
            padding: 16px 18px;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
            height: 100%;
            animation: cxFadeSlideUp 0.28s cubic-bezier(0.22, 1, 0.36, 1) both;
            transition: transform 0.20s cubic-bezier(0.22, 1, 0.36, 1),
                        box-shadow 0.20s ease,
                        border-color 0.20s ease;
        }

        .cx-kpi-card:hover {
            transform: translateY(-2px);
            border-color: #BFDBFE;
            box-shadow: 0 8px 20px rgba(29, 78, 216, 0.09);
        }

        .cx-kpi-label {
            font-size: 0.80rem;
            font-weight: 600;
            color: #64748B;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            margin-bottom: 6px;
        }

        .cx-kpi-value {
            font-size: 1.75rem;
            font-weight: 700;
            color: #0F172A;
            line-height: 1.15;
        }

        .cx-kpi-sub {
            font-size: 0.80rem;
            color: #475569;
            margin-top: 6px;
        }

        .cx-header-box {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-left: 5px solid #0F274D;
            border-radius: 12px;
            padding: 18px 22px;
            margin-bottom: 12px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.03);
            animation: cxFadeSlideUp 0.24s cubic-bezier(0.22, 1, 0.36, 1) both;
        }

        .cx-page-title {
            font-size: 1.55rem;
            font-weight: 700;
            color: #0F172A;
            margin: 0;
        }

        .cx-page-subtitle {
            font-size: 0.94rem;
            color: #475569;
            margin: 4px 0 0 0;
        }

        .cx-guide-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 10px;
            margin-bottom: 18px;
        }

        @media (max-width: 960px) {
            .cx-guide-grid {
                grid-template-columns: repeat(2, minmax(0, 1fr));
            }
        }

        @media (max-width: 560px) {
            .cx-guide-grid {
                grid-template-columns: 1fr;
            }
        }

        .cx-guide-item {
            background: #EFF6FF;
            border: 1px solid #DBEAFE;
            border-radius: 10px;
            padding: 11px 13px;
            animation: cxFadeSlideUp 0.28s cubic-bezier(0.22, 1, 0.36, 1) both;
            transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
        }

        .cx-guide-item:nth-child(2) { animation-delay: 40ms; }
        .cx-guide-item:nth-child(3) { animation-delay: 80ms; }
        .cx-guide-item:nth-child(4) { animation-delay: 120ms; }

        .cx-guide-item:hover {
            transform: translateY(-2px);
            border-color: #93C5FD;
            box-shadow: 0 4px 12px rgba(37, 99, 235, 0.08);
        }

        .cx-guide-label {
            font-size: 0.72rem;
            font-weight: 700;
            color: #1E3A8A;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            margin-bottom: 4px;
        }

        .cx-guide-text {
            font-size: 0.84rem;
            color: #1E293B;
            line-height: 1.38;
        }

        .cx-empty-state {
            background: #FFFFFF;
            border: 1px dashed #CBD5E1;
            border-radius: 12px;
            padding: 28px 22px;
            text-align: center;
            margin: 10px 0;
            animation: cxFadeIn 0.26s ease both;
        }

        .cx-empty-title {
            font-size: 1.02rem;
            font-weight: 600;
            color: #0F172A;
            margin-bottom: 4px;
        }

        .cx-empty-desc {
            font-size: 0.88rem;
            color: #64748B;
            margin: 0;
        }

        .cx-brand-card {
            padding: 10px 10px 14px 10px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.14);
            margin-bottom: 10px;
            animation: cxFadeIn 0.30s ease both;
        }

        .cx-brand-name {
            font-size: 1.20rem;
            font-weight: 800;
            letter-spacing: 0.06em;
            color: #FFFFFF;
            margin: 0;
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .cx-brand-dot {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 999px;
            background: #38BDF8;
            box-shadow: 0 0 8px rgba(56, 189, 248, 0.75);
            animation: cxSoftPulse 2.6s ease-in-out infinite;
        }

        .cx-brand-tag {
            font-size: 0.75rem;
            color: #93C5FD;
            margin: 3px 0 0 0;
        }

        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after {
                animation-duration: 0.01ms !important;
                animation-iteration-count: 1 !important;
                transition-duration: 0.01ms !important;
                scroll-behavior: auto !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar_brand(user: dict | None = None) -> None:
    """Render CODENIXIA brand header inside the navy sidebar."""
    with st.sidebar:
        st.markdown(
            """
            <div class="cx-brand-card">
              <div class="cx-brand-name"><span class="cx-brand-dot"></span>CODENIXIA</div>
              <div class="cx-brand-tag">Intelligent Business. Automated Operations.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if user:
            name = html.escape(str(user.get("full_name", "User")))
            role = html.escape(str(user.get("role", "admin")).title())
            st.caption(f"Signed in as **{name}** ({role})")


def set_flash_message(kind: str, message: str) -> None:
    """Persist a one-shot status banner across st.rerun()."""
    st.session_state["_cx_flash_message"] = (kind, message)


def render_flash_message() -> None:
    """Render and clear any queued one-shot flash banner."""
    flash = st.session_state.pop("_cx_flash_message", None)
    if not flash:
        return
    kind, message = flash
    if kind == "success":
        st.success(message)
    elif kind == "error":
        st.error(message)
    elif kind == "warning":
        st.warning(message)
    else:
        st.info(message)


def render_page_header(
    title: str,
    subtitle: str,
    what_it_does: str,
    why_useful: str,
    how_to_use: str,
    next_step: str,
) -> None:
    """Render uniform SaaS page header and beginner-friendly 4-point UX guide."""
    st.markdown(
        f"""
        <div class="cx-header-box">
          <div class="cx-page-title">{html.escape(title)}</div>
          <div class="cx-page-subtitle">{html.escape(subtitle)}</div>
        </div>
        <div class="cx-guide-grid">
          <div class="cx-guide-item">
            <div class="cx-guide-label">What This Does</div>
            <div class="cx-guide-text">{html.escape(what_it_does)}</div>
          </div>
          <div class="cx-guide-item">
            <div class="cx-guide-label">Why It Helps</div>
            <div class="cx-guide-text">{html.escape(why_useful)}</div>
          </div>
          <div class="cx-guide-item">
            <div class="cx-guide-label">How To Use</div>
            <div class="cx-guide-text">{html.escape(how_to_use)}</div>
          </div>
          <div class="cx-guide-item">
            <div class="cx-guide-label">Next Action</div>
            <div class="cx-guide-text">{html.escape(next_step)}</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    render_flash_message()


def render_kpi_card(
    label: str, value: str | int | float, subtext: str = "", accent: str = BLUE_ACCENT
) -> None:
    """Render a clean SaaS metric card."""
    st.markdown(
        f"""
        <div class="cx-kpi-card" style="border-top-color:{html.escape(accent)};">
          <div class="cx-kpi-label">{html.escape(str(label))}</div>
          <div class="cx-kpi-value">{html.escape(str(value))}</div>
          <div class="cx-kpi-sub">{html.escape(str(subtext))}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_empty_state(title: str, description: str) -> None:
    """Render a clean, helpful empty state card."""
    st.markdown(
        f"""
        <div class="cx-empty-state">
          <div class="cx-empty-title">{html.escape(title)}</div>
          <p class="cx-empty-desc">{html.escape(description)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def status_badge_html(status: str) -> str:
    """Return an HTML pill badge styled for the given status label."""
    bg, fg = _STATUS_COLORS.get(status, ("#F1F5F9", "#334155"))
    return (
        f'<span style="display:inline-block;padding:2px 10px;border-radius:999px;'
        f'font-size:0.78rem;font-weight:600;background:{bg};color:{fg};">'
        f"{html.escape(status)}</span>"
    )


def format_timestamp(value: object) -> str:
    """Format a datetime or ISO string cleanly for UI display."""
    if value is None:
        return "—"
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M UTC")
    return str(value)[:19].replace("T", " ")


def show_delete_confirmation_dialog(
    title: str,
    item_label: str,
    warning_message: str,
    confirm_callback: Callable[[], None],
    key_prefix: str,
) -> None:
    """Display a modal confirmation dialog before deleting an important record."""

    @st.dialog(title)
    def _confirm_modal() -> None:
        st.warning(warning_message)
        st.markdown(f"Record selected for deletion: **{item_label}**")
        col1, col2 = st.columns(2)
        with col1:
            if st.button(
                "Confirm Delete",
                type="primary",
                use_container_width=True,
                key=f"{key_prefix}_confirm_yes",
            ):
                confirm_callback()
                st.rerun()
        with col2:
            if st.button(
                "Cancel",
                use_container_width=True,
                key=f"{key_prefix}_confirm_cancel",
            ):
                st.rerun()

    _confirm_modal()
