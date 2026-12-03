"""Page 1: CODENIXIA Home Dashboard."""

from __future__ import annotations

import html

import streamlit as st

from codenixia.container import ServiceContainer
from codenixia.ui.charts import build_lead_growth_chart, build_status_chart
from codenixia.ui.theme import (
    format_timestamp,
    render_empty_state,
    render_kpi_card,
    render_page_header,
    status_badge_html,
)


def render_home_page(container: ServiceContainer, user: dict) -> None:
    """Render the CODENIXIA Home Dashboard using real MongoDB records."""
    full_name = user.get("full_name", "Administrator")
    biz = container.settings.get_business_settings()

    render_page_header(
        title=f"Welcome back, {full_name}",
        subtitle=f"{biz['business_name']} Command Center • {biz['business_tagline']}",
        what_it_does="Summarizes your live leads, AI assistant conversations, and recent platform activity.",
        why_useful="Gives you an instant daily health check of your business growth and automation.",
        how_to_use="Review your KPI cards and charts below, or click any Quick Action button to jump straight to work.",
        next_step="Follow up with New Leads or capture a new prospect using Lead Capture.",
    )

    with st.spinner("Loading live dashboard metrics..."):
        kpis = container.analytics.get_home_kpis()
        report = container.analytics.get_analytics_report(days=14)
        recent_leads = container.leads.recent_leads(limit=5)
        recent_activities = container.activity.recent_activities(limit=6)

    # Top KPI cards
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_kpi_card(
            "Total Leads",
            kpis["total_leads"],
            f"{kpis['total_customers']} active customers",
            accent="#1D4ED8",
        )
    with c2:
        render_kpi_card(
            "New Leads",
            kpis["new_leads"],
            "Awaiting first response",
            accent="#0EA5E9",
        )
    with c3:
        render_kpi_card(
            "Converted Leads",
            kpis["converted_leads"],
            f"{kpis['conversion_rate']}% conversion rate",
            accent="#10B981",
        )
    with c4:
        render_kpi_card(
            "Total Conversations",
            kpis["total_conversations"],
            "Saved AI Assistant threads",
            accent="#0F274D",
        )

    st.markdown("#### Quick Actions")
    nav_pages = st.session_state.get("_nav_pages", {})
    qa1, qa2, qa3, qa4 = st.columns(4)
    with qa1:
        if st.button(
            "Capture New Lead",
            type="primary",
            use_container_width=True,
            key="home_qa_capture",
        ):
            if "lead_capture" in nav_pages:
                st.switch_page(nav_pages["lead_capture"])
    with qa2:
        if st.button(
            "Open AI Assistant",
            use_container_width=True,
            key="home_qa_ai",
        ):
            if "ai_assistant" in nav_pages:
                st.switch_page(nav_pages["ai_assistant"])
    with qa3:
        if st.button(
            "Manage Leads",
            use_container_width=True,
            key="home_qa_leads",
        ):
            if "lead_management" in nav_pages:
                st.switch_page(nav_pages["lead_management"])
    with qa4:
        if st.button(
            "View Analytics",
            use_container_width=True,
            key="home_qa_analytics",
        ):
            if "analytics_reports" in nav_pages:
                st.switch_page(nav_pages["analytics_reports"])

    st.divider()

    # Charts Row
    chart_left, chart_right = st.columns(2)
    with chart_left:
        if kpis["total_leads"] > 0:
            fig_growth = build_lead_growth_chart(
                report["daily_trend"], title="Lead Growth (Last 14 Days)"
            )
            st.plotly_chart(fig_growth, use_container_width=True)
        else:
            render_empty_state(
                "No Lead Growth Data Yet",
                "Capture or add your first lead to see daily lead growth trends here.",
            )

    with chart_right:
        if kpis["total_leads"] > 0:
            fig_status = build_status_chart(
                report["status_distribution"], title="Lead Status Breakdown"
            )
            st.plotly_chart(fig_status, use_container_width=True)
        else:
            render_empty_state(
                "No Lead Status Breakdown Yet",
                "Lead statuses will appear automatically once leads are recorded.",
            )

    st.divider()

    # Recent Leads & Recent Activities
    col_leads, col_acts = st.columns(2)
    with col_leads:
        st.markdown("#### Recent Leads")
        if not recent_leads:
            render_empty_state(
                "No Leads Recorded Yet",
                "Use Lead Capture or Lead Management to add your first prospective customer.",
            )
        else:
            for lead in recent_leads:
                name = html.escape(str(lead.get("name", "Unknown")))
                service = html.escape(str(lead.get("service_interest", "General")))
                email = html.escape(str(lead.get("email", "")))
                badge = status_badge_html(str(lead.get("status", "New")))
                created = format_timestamp(lead.get("created_at"))
                st.markdown(
                    f"""
                    <div class="cx-card" style="padding:12px 15px;margin-bottom:8px;">
                      <div style="display:flex;justify-content:space-between;align-items:center;">
                        <strong style="color:#0F172A;">{name}</strong>
                        {badge}
                      </div>
                      <div style="font-size:0.83rem;color:#475569;margin-top:4px;">
                        {service} &bull; {email} &bull; {created}
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    with col_acts:
        st.markdown("#### Recent Activities")
        if not recent_activities:
            render_empty_state(
                "No Activity Recorded Yet",
                "System events, logins, lead captures, and automations will appear here.",
            )
        else:
            for act in recent_activities:
                action = html.escape(str(act.get("action", "")))
                details = html.escape(str(act.get("details", "")))
                category = html.escape(str(act.get("category", "System")))
                badge = status_badge_html(str(act.get("status", "Info")))
                created = format_timestamp(act.get("created_at"))
                st.markdown(
                    f"""
                    <div class="cx-card" style="padding:12px 15px;margin-bottom:8px;">
                      <div style="display:flex;justify-content:space-between;align-items:center;">
                        <strong style="color:#0F172A;">{action}</strong>
                        {badge}
                      </div>
                      <div style="font-size:0.83rem;color:#475569;margin-top:4px;">
                        [{category}] {details}
                      </div>
                      <div style="font-size:0.75rem;color:#64748B;margin-top:3px;">
                        {created}
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
