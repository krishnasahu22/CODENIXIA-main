"""Page 5: Automation Center (Workflows, Execution Status, Manual Triggers, Error Tracking)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from codenixia.container import ServiceContainer
from codenixia.ui.theme import (
    format_timestamp,
    render_empty_state,
    render_kpi_card,
    render_page_header,
    status_badge_html,
)


def render_automation_center_page(container: ServiceContainer, user: dict) -> None:
    """Render Automation Center status, manual action triggers, and error logs."""
    if user.get("role") != "admin":
        st.error(
            "Access Denied: Only authorized administrators can access the Automation Center."
        )
        return

    render_page_header(
        title="Automation Center",
        subtitle="Monitor email notifications, AI lead summaries, activity logging, and errors.",
        what_it_does="Shows every automated workflow run and lets you re-run actions for any lead.",
        why_useful="Gives full visibility into what succeeded, what failed, and why.",
        how_to_use="Inspect the KPI summary, test or re-run an automation on a lead, or filter error logs.",
        next_step="Fix any configuration warnings in Settings or retry failed lead notifications below.",
    )

    prefs = container.settings.get_automation_settings()
    metrics = container.automation.get_summary_metrics()
    actor = user.get("email", "Admin")

    # KPI Cards
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Total Executions", metrics["total"], "All recorded runs", "#0F274D")
    with k2:
        render_kpi_card("Succeeded", metrics["success"], "Completed cleanly", "#10B981")
    with k3:
        render_kpi_card("Failed", metrics["failed"], "Requires attention", "#DC2626")
    with k4:
        render_kpi_card("Skipped", metrics["skipped"], "Paused by settings", "#64748B")

    st.markdown("#### Active Automation Rules")
    r1, r2, r3, r4 = st.columns(4)
    rules = [
        ("Admin Email Notification", prefs["auto_admin_email"] and prefs["automation_enabled"], container.email.is_configured),
        ("Customer Confirmation", prefs["auto_customer_email"] and prefs["automation_enabled"], container.email.is_configured),
        ("AI Lead Summary", prefs["auto_ai_summary"] and prefs["automation_enabled"], container.ai.is_configured),
        ("Lead Activity Logging", prefs["automation_enabled"], True),
    ]
    for col, (rule_name, enabled, integration_ready) in zip((r1, r2, r3, r4), rules):
        with col:
            state_label = "Active" if enabled else "Paused"
            ready_label = "Integration Ready" if integration_ready else "Env Key Needed"
            st.markdown(
                f"""
                <div class="cx-card" style="padding:12px 14px;">
                  <div style="font-weight:600;color:#0F172A;font-size:0.92rem;">{rule_name}</div>
                  <div style="margin-top:6px;">{status_badge_html('Success' if enabled else 'Skipped')}
                    <span style="font-size:0.78rem;color:#64748B;margin-left:6px;">{state_label} &bull; {ready_label}</span>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.divider()
    st.markdown("#### Run or Retry Automation for a Lead")
    leads = container.leads.list_leads(limit=100)
    if not leads:
        render_empty_state(
            "No Leads Available for Automation",
            "Capture or add a lead first to trigger email notifications or AI summaries.",
        )
    else:
        lead_map = {
            f"{lead['name']} ({lead['email']}) — {lead['status']}": lead
            for lead in leads
        }
        chosen_label = st.selectbox(
            "Select Lead",
            options=list(lead_map.keys()),
            key="ac_lead_select",
        )
        chosen_lead = lead_map[chosen_label]

        b1, b2, b3, b4 = st.columns(4)
        with b1:
            if st.button(
                "Generate AI Summary",
                use_container_width=True,
                key="ac_btn_ai",
            ):
                with st.spinner("Running AI summary..."):
                    res = container.automation.trigger_ai_summary(chosen_lead, actor=actor)
                if res["status"] == "Success":
                    st.success(res["message"])
                else:
                    st.error(res.get("error_details") or res["message"])
        with b2:
            if st.button(
                "Send Admin Alert Email",
                use_container_width=True,
                key="ac_btn_admin_email",
            ):
                with st.spinner("Sending admin alert email..."):
                    res = container.automation.trigger_admin_notification(chosen_lead)
                if res["status"] == "Success":
                    st.success(res["message"])
                else:
                    st.error(res.get("error_details") or res["message"])
        with b3:
            if st.button(
                "Send Customer Confirmation",
                use_container_width=True,
                key="ac_btn_cust_email",
            ):
                with st.spinner("Sending confirmation email..."):
                    res = container.automation.trigger_customer_confirmation(chosen_lead)
                if res["status"] == "Success":
                    st.success(res["message"])
                else:
                    st.error(res.get("error_details") or res["message"])
        with b4:
            if st.button(
                "Run Full Pipeline",
                type="primary",
                use_container_width=True,
                key="ac_btn_full",
            ):
                with st.spinner("Executing full automation pipeline..."):
                    results = container.automation.run_lead_pipeline(
                        chosen_lead, actor=actor
                    )
                ok_count = sum(1 for r in results if r["status"] == "Success")
                fail_count = sum(1 for r in results if r["status"] == "Failed")
                if fail_count == 0:
                    st.success(f"Pipeline completed ({ok_count} steps succeeded).")
                else:
                    st.warning(
                        f"Pipeline finished with {ok_count} succeeded and {fail_count} failed step(s). Check Execution Logs below."
                    )

    st.divider()
    st.markdown("#### Execution History & Error Tracking")
    f_col1, f_col2 = st.columns(2)
    with f_col1:
        log_status = st.selectbox(
            "Filter by Execution Status",
            options=["All", "Success", "Failed", "Skipped"],
            key="ac_filter_status",
        )
    with f_col2:
        log_type = st.selectbox(
            "Filter by Automation Type",
            options=[
                "All",
                "AI Lead Summary",
                "Admin Email Notification",
                "Customer Confirmation Email",
                "Lead Activity Logging",
                "Lead Workflow Pipeline",
            ],
            key="ac_filter_type",
        )

    logs = container.automation.list_logs(
        status=log_status, automation_type=log_type, limit=200
    )
    if not logs:
        render_empty_state(
            "No Automation Logs Match Your Filter",
            "Automation runs will be recorded here automatically whenever leads are captured or workflows run.",
        )
    else:
        rows = [
            {
                "Time": format_timestamp(item.get("created_at")),
                "Lead": item.get("lead_name", "—"),
                "Automation": item.get("automation_type", ""),
                "Status": item.get("status", ""),
                "Recipient": item.get("recipient") or "—",
                "Message": item.get("message", ""),
                "Error Details": item.get("error_details") or "—",
            }
            for item in logs
        ]
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
