"""Page 3: Lead Management (Add, Search, Filter, Edit, Status, Delete, CSV Export, Details)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from codenixia.container import ServiceContainer
from codenixia.services.validation import LEAD_SOURCES, LEAD_STATUSES, ValidationError
from codenixia.ui.theme import (
    format_timestamp,
    render_empty_state,
    render_page_header,
    set_flash_message,
    show_delete_confirmation_dialog,
    status_badge_html,
)


def render_lead_management_page(container: ServiceContainer, user: dict) -> None:
    """Render full CRUD, filtering, details view, and CSV export for leads."""
    render_page_header(
        title="Lead Management",
        subtitle="Track, qualify, update, convert, and export every prospective customer.",
        what_it_does="Centralizes all incoming and manually added sales leads in MongoDB.",
        why_useful="Keeps your pipeline organized so no prospective customer slips through the cracks.",
        how_to_use="Search or filter leads below, pick a lead to inspect or edit, or add a new lead.",
        next_step="Update lead statuses as you follow up; marking a lead 'Converted' creates a Customer.",
    )

    services = container.settings.get_services_list()
    actor = user.get("email", "Admin")

    with st.expander("Add New Lead", expanded=False):
        with st.form("lm_add_lead_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                new_name = st.text_input("Customer Name *", key="lm_new_name")
                new_email = st.text_input("Email *", key="lm_new_email")
                new_phone = st.text_input("Phone", key="lm_new_phone")
            with c2:
                new_company = st.text_input("Company", key="lm_new_company")
                new_service = st.selectbox(
                    "Service or Course *", services, key="lm_new_service"
                )
                new_status = st.selectbox(
                    "Initial Status", list(LEAD_STATUSES), key="lm_new_status"
                )
            new_source = st.selectbox(
                "Source", list(LEAD_SOURCES), index=1, key="lm_new_source"
            )
            new_notes = st.text_area("Notes", key="lm_new_notes")
            add_submit = st.form_submit_button(
                "Save New Lead", type="primary", use_container_width=True
            )

        if add_submit:
            try:
                created = container.leads.create_lead(
                    name=new_name,
                    email=new_email,
                    phone=new_phone,
                    company=new_company,
                    service_interest=new_service,
                    source=new_source,
                    status=new_status,
                    notes=new_notes,
                    actor=actor,
                )
                set_flash_message("success", f"Lead '{created['name']}' added successfully.")
                st.rerun()
            except ValidationError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Could not save lead: {exc}")

    # Search, Filter, and CSV Export bar
    f1, f2, f3 = st.columns([2.2, 1.2, 1.1])
    with f1:
        search_term = st.text_input(
            "Search by Customer Name, Email, or Company",
            placeholder="Type a customer name...",
            key="lm_search",
        )
    with f2:
        status_filter = st.selectbox(
            "Filter by Lead Status",
            options=["All", *LEAD_STATUSES],
            key="lm_status_filter",
        )
    leads = container.leads.list_leads(
        search_term=search_term, status=status_filter, limit=300
    )
    with f3:
        st.write("")
        st.write("")
        csv_data = container.leads.export_leads_csv(leads)
        st.download_button(
            label="Export CSV Report",
            data=csv_data,
            file_name="codenixia_leads_report.csv",
            mime="text/csv",
            use_container_width=True,
            disabled=len(leads) == 0,
            key="lm_export_csv",
        )

    if not leads:
        render_empty_state(
            "No Matching Leads Found",
            "Try clearing your search filter, or add a new lead using 'Add New Lead' above.",
        )
        return

    # Leads table
    table_rows = [
        {
            "Name": lead.get("name", ""),
            "Email": lead.get("email", ""),
            "Company": lead.get("company") or "—",
            "Service / Course": lead.get("service_interest", ""),
            "Status": lead.get("status", "New"),
            "Source": lead.get("source", ""),
            "Created": format_timestamp(lead.get("created_at")),
        }
        for lead in leads
    ]
    st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)

    st.divider()
    st.markdown("#### Customer Details & Lead Actions")

    lead_options = {
        f"{lead['name']} ({lead['email']}) — {lead['status']}": lead["id"]
        for lead in leads
    }
    selected_label = st.selectbox(
        "Select a Lead to View, Update, or Delete",
        options=list(lead_options.keys()),
        key="lm_selected_lead",
    )
    selected_id = lead_options[selected_label]
    detail = container.leads.get_lead_detail(selected_id)
    if detail is None:
        st.warning("Selected lead could not be loaded.")
        return

    lead = detail["lead"]
    linked_customer = detail["customer"]
    lead_auto_logs = detail["automation_logs"]

    # Quick Status Change + AI Summary + Delete Row
    act1, act2, act3 = st.columns([1.4, 1.1, 1.0])
    with act1:
        current_idx = (
            list(LEAD_STATUSES).index(lead["status"])
            if lead.get("status") in LEAD_STATUSES
            else 0
        )
        quick_status = st.selectbox(
            "Change Lead Status",
            options=list(LEAD_STATUSES),
            index=current_idx,
            key=f"lm_quick_status_{selected_id}",
        )
    with act2:
        st.write("")
        st.write("")
        if st.button(
            "Apply Status",
            type="primary",
            use_container_width=True,
            key=f"lm_apply_status_{selected_id}",
        ):
            try:
                container.leads.change_status(selected_id, quick_status, actor=actor)
                msg = f"Updated status to '{quick_status}'."
                if quick_status == "Converted":
                    msg += " Customer record synced in Customer Management."
                set_flash_message("success", msg)
                st.rerun()
            except ValidationError as exc:
                st.error(str(exc))
    with act3:
        st.write("")
        st.write("")
        if st.button(
            "Delete Lead",
            use_container_width=True,
            key=f"lm_delete_btn_{selected_id}",
        ):
            def _confirm_delete() -> None:
                container.leads.delete_lead(selected_id, actor=actor)
                set_flash_message("success", f"Lead '{lead['name']}' deleted.")

            show_delete_confirmation_dialog(
                title="Delete Lead Record?",
                item_label=f"{lead['name']} ({lead['email']})",
                warning_message="Deleting this lead permanently removes it from MongoDB.",
                confirm_callback=_confirm_delete,
                key_prefix=f"del_lead_{selected_id}",
            )

    tab_view, tab_edit = st.tabs(["View Customer Details", "Update Lead Information"])

    with tab_view:
        badge = status_badge_html(lead.get("status", "New"))
        st.markdown(f"**Current Status:** {badge}", unsafe_allow_html=True)
        d1, d2 = st.columns(2)
        with d1:
            st.markdown(
                f"**Name:** {lead.get('name', '—')}  \n"
                f"**Email:** {lead.get('email', '—')}  \n"
                f"**Phone:** {lead.get('phone') or '—'}  \n"
                f"**Company:** {lead.get('company') or '—'}"
            )
        with d2:
            st.markdown(
                f"**Interest:** {lead.get('service_interest', '—')}  \n"
                f"**Source:** {lead.get('source', '—')}  \n"
                f"**Created:** {format_timestamp(lead.get('created_at'))}  \n"
                f"**Linked Customer:** {'Yes (Active in Customer Management)' if linked_customer else 'Not converted yet'}"
            )

        st.markdown("**Notes:**")
        st.write(lead.get("notes") or "No notes recorded.")

        st.markdown("**AI Lead Summary:**")
        if lead.get("ai_summary"):
            st.info(lead["ai_summary"])
        else:
            st.caption("No AI summary generated yet.")
            if st.button(
                "Generate AI Summary Now", key=f"lm_gen_ai_{selected_id}"
            ):
                with st.spinner("Generating AI summary..."):
                    exec_log = container.automation.trigger_ai_summary(lead, actor=actor)
                if exec_log["status"] == "Success":
                    set_flash_message("success", "AI summary generated and saved.")
                    st.rerun()
                else:
                    st.error(exec_log.get("error_details") or exec_log["message"])

        if lead_auto_logs:
            st.markdown("**Automation History for This Lead:**")
            for alog in lead_auto_logs[:5]:
                st.markdown(
                    f"- **{alog['automation_type']}**: {status_badge_html(alog['status'])} — "
                    f"{alog['message']} ({format_timestamp(alog.get('created_at'))})",
                    unsafe_allow_html=True,
                )

    with tab_edit:
        with st.form(f"lm_edit_form_{selected_id}"):
            e1, e2 = st.columns(2)
            with e1:
                ed_name = st.text_input("Customer Name *", value=lead.get("name", ""))
                ed_email = st.text_input("Email *", value=lead.get("email", ""))
                ed_phone = st.text_input("Phone", value=lead.get("phone", ""))
            with e2:
                ed_company = st.text_input("Company", value=lead.get("company", ""))
                service_opts = (
                    services
                    if lead.get("service_interest") in services
                    else [lead.get("service_interest", services[0]), *services]
                )
                ed_service = st.selectbox(
                    "Service or Course *",
                    options=service_opts,
                    index=service_opts.index(lead.get("service_interest", service_opts[0])),
                )
                ed_status = st.selectbox(
                    "Lead Status",
                    options=list(LEAD_STATUSES),
                    index=current_idx,
                )
            ed_source = st.text_input("Source", value=lead.get("source", "Manual Entry"))
            ed_notes = st.text_area("Notes", value=lead.get("notes", ""))
            save_edit = st.form_submit_button(
                "Update Lead Information", type="primary", use_container_width=True
            )

        if save_edit:
            try:
                container.leads.update_lead(
                    lead_id=selected_id,
                    name=ed_name,
                    email=ed_email,
                    phone=ed_phone,
                    company=ed_company,
                    service_interest=ed_service,
                    source=ed_source,
                    status=ed_status,
                    notes=ed_notes,
                    actor=actor,
                )
                set_flash_message("success", "Lead information updated successfully.")
                st.rerun()
            except ValidationError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Could not update lead: {exc}")
