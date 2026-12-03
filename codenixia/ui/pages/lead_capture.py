"""Page 4: Lead Capture Intake & Automated Workflow Trigger."""

from __future__ import annotations

import streamlit as st

from codenixia.container import ServiceContainer
from codenixia.services.validation import LEAD_SOURCES, ValidationError
from codenixia.ui.theme import render_page_header, status_badge_html


def render_lead_capture_page(container: ServiceContainer, user: dict) -> None:
    """Render the Lead Capture form that saves leads and triggers automations."""
    render_page_header(
        title="Lead Capture",
        subtitle="Capture new customer inquiries and trigger instant automated follow-ups.",
        what_it_does="Records new prospective customer details and runs your automated workflow pipeline.",
        why_useful="Eliminates manual follow-up delays with instant AI summaries, alerts, and confirmations.",
        how_to_use="Complete the prospect's details below and click Capture Lead & Run Automation.",
        next_step="Review the captured lead in Lead Management or inspect logs in Automation Center.",
    )

    services = container.settings.get_services_list()
    auto_prefs = container.settings.get_automation_settings()

    st.caption(
        f"Automation Pipeline: **{'Active' if auto_prefs['automation_enabled'] else 'Paused'}** • "
        f"AI Summary: **{'On' if auto_prefs['auto_ai_summary'] else 'Off'}** • "
        f"Admin Email: **{'On' if auto_prefs['auto_admin_email'] else 'Off'}** • "
        f"Customer Email: **{'On' if auto_prefs['auto_customer_email'] else 'Off'}**"
    )

    with st.form("lead_capture_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            name = st.text_input("Full Name *", placeholder="e.g., Priya Nair")
            email = st.text_input("Email Address *", placeholder="e.g., priya@company.com")
            phone = st.text_input("Phone Number", placeholder="e.g., +1 555 234 5678")
        with col2:
            company = st.text_input("Company / Organization", placeholder="e.g., NovaTech Ltd")
            service_interest = st.selectbox("Service or Course *", services)
            source = st.selectbox("Lead Source", list(LEAD_SOURCES))

        notes = st.text_area(
            "Inquiry Details / Notes",
            placeholder="Describe what the customer is looking for...",
        )
        submitted = st.form_submit_button(
            "Capture Lead & Run Automation",
            type="primary",
            use_container_width=True,
        )

    if submitted:
        try:
            with st.spinner("Saving lead to MongoDB and running automation steps..."):
                result = container.automation.capture_lead_with_automation(
                    name=name,
                    email=email,
                    phone=phone,
                    company=company,
                    service_interest=service_interest,
                    source=source,
                    notes=notes,
                    actor=user.get("email", "Admin"),
                )
            lead = result["lead"]
            executions = result["executions"]
            st.success(f"Lead '{lead['name']}' captured successfully!")

            if lead.get("ai_summary"):
                st.info(f"**AI Lead Summary:** {lead['ai_summary']}")

            st.markdown("#### Automation Execution Results")
            for ex in executions:
                badge = status_badge_html(ex["status"])
                err = f" — Error: `{ex['error_details']}`" if ex.get("error_details") else ""
                st.markdown(
                    f"- **{ex['automation_type']}**: {badge} — {ex['message']}{err}",
                    unsafe_allow_html=True,
                )
        except ValidationError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"Could not capture lead: {exc}")
