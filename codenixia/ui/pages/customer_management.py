"""Page 7: Customer Management (Active Clients, Details, Updates, CSV Export, Delete Confirmation)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from codenixia.container import ServiceContainer
from codenixia.services.validation import CUSTOMER_STATUSES, ValidationError
from codenixia.ui.theme import (
    format_timestamp,
    render_empty_state,
    render_page_header,
    set_flash_message,
    show_delete_confirmation_dialog,
    status_badge_html,
)


def render_customer_management_page(container: ServiceContainer, user: dict) -> None:
    """Render Customer Management CRUD, search, filter, and CSV export."""
    render_page_header(
        title="Customer Management",
        subtitle="Manage active clients, onboarding statuses, service plans, and account notes.",
        what_it_does="Stores converted leads and directly added customers in MongoDB.",
        why_useful="Keeps customer profiles, active services, and history easy to access in one place.",
        how_to_use="Search or filter customers below, select one to inspect or edit, or add a new customer.",
        next_step="Update customer statuses as onboarding progresses or export your customer roster.",
    )

    services = container.settings.get_services_list()
    actor = user.get("email", "Admin")

    with st.expander("Add New Customer", expanded=False):
        with st.form("cm_add_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                c_name = st.text_input("Customer Name *", key="cm_new_name")
                c_email = st.text_input("Email *", key="cm_new_email")
                c_phone = st.text_input("Phone", key="cm_new_phone")
            with c2:
                c_company = st.text_input("Company", key="cm_new_company")
                c_service = st.selectbox(
                    "Service or Course *", services, key="cm_new_service"
                )
                c_status = st.selectbox(
                    "Customer Status", list(CUSTOMER_STATUSES), key="cm_new_status"
                )
            c_notes = st.text_area("Account Notes", key="cm_new_notes")
            add_btn = st.form_submit_button(
                "Save Customer", type="primary", use_container_width=True
            )

        if add_btn:
            try:
                created = container.customers.create_customer(
                    name=c_name,
                    email=c_email,
                    phone=c_phone,
                    company=c_company,
                    plan_or_service=c_service,
                    status=c_status,
                    notes=c_notes,
                    actor=actor,
                )
                set_flash_message("success", f"Customer '{created['name']}' added successfully.")
                st.rerun()
            except ValidationError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Could not save customer: {exc}")

    f1, f2, f3 = st.columns([2.2, 1.2, 1.1])
    with f1:
        search_term = st.text_input(
            "Search Customers",
            placeholder="Search by name, email, company, or service...",
            key="cm_search",
        )
    with f2:
        status_filter = st.selectbox(
            "Filter by Status",
            options=["All", *CUSTOMER_STATUSES],
            key="cm_status_filter",
        )

    customers = container.customers.list_customers(
        search_term=search_term, status=status_filter, limit=300
    )
    with f3:
        st.write("")
        st.write("")
        csv_data = container.customers.export_customers_csv(customers)
        st.download_button(
            label="Export CSV",
            data=csv_data,
            file_name="codenixia_customers.csv",
            mime="text/csv",
            use_container_width=True,
            disabled=len(customers) == 0,
            key="cm_export_csv",
        )

    if not customers:
        render_empty_state(
            "No Customers Recorded Yet",
            "Convert a lead to 'Converted' in Lead Management or add a customer directly above.",
        )
        return

    rows = [
        {
            "Name": c.get("name", ""),
            "Email": c.get("email", ""),
            "Company": c.get("company") or "—",
            "Service / Course": c.get("plan_or_service", ""),
            "Status": c.get("status", "Active"),
            "Converted Lead": "Yes" if c.get("lead_id") else "Direct",
            "Added": format_timestamp(c.get("created_at")),
        }
        for c in customers
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.divider()
    st.markdown("#### Customer Profile & Updates")
    cust_map = {
        f"{c['name']} ({c['email']}) — {c['status']}": c for c in customers
    }
    selected_label = st.selectbox(
        "Select Customer",
        options=list(cust_map.keys()),
        key="cm_selected_customer",
    )
    cust = cust_map[selected_label]
    cust_id = cust["id"]

    d1, d2 = st.columns([3, 1])
    with d1:
        st.markdown(
            f"**Status:** {status_badge_html(cust.get('status', 'Active'))}",
            unsafe_allow_html=True,
        )
    with d2:
        if st.button(
            "Delete Customer",
            use_container_width=True,
            key=f"cm_delete_btn_{cust_id}",
        ):
            def _confirm_del() -> None:
                container.customers.delete_customer(cust_id, actor=actor)
                set_flash_message("success", f"Customer '{cust['name']}' deleted.")

            show_delete_confirmation_dialog(
                title="Delete Customer Record?",
                item_label=f"{cust['name']} ({cust['email']})",
                warning_message="Deleting this customer permanently removes their profile from MongoDB.",
                confirm_callback=_confirm_del,
                key_prefix=f"del_cust_{cust_id}",
            )

    tab_details, tab_edit = st.tabs(["Customer Details", "Update Customer"])
    with tab_details:
        c_left, c_right = st.columns(2)
        with c_left:
            st.markdown(
                f"**Name:** {cust.get('name', '—')}  \n"
                f"**Email:** {cust.get('email', '—')}  \n"
                f"**Phone:** {cust.get('phone') or '—'}"
            )
        with c_right:
            st.markdown(
                f"**Company:** {cust.get('company') or '—'}  \n"
                f"**Service / Course:** {cust.get('plan_or_service', '—')}  \n"
                f"**Origin:** {'Converted from Lead' if cust.get('lead_id') else 'Direct Customer'}"
            )
        st.markdown("**Notes:**")
        st.write(cust.get("notes") or "No notes recorded.")

    with tab_edit:
        with st.form(f"cm_edit_form_{cust_id}"):
            u1, u2 = st.columns(2)
            with u1:
                ed_name = st.text_input("Customer Name *", value=cust.get("name", ""))
                ed_email = st.text_input("Email *", value=cust.get("email", ""))
                ed_phone = st.text_input("Phone", value=cust.get("phone", ""))
            with u2:
                ed_company = st.text_input("Company", value=cust.get("company", ""))
                svc_opts = (
                    services
                    if cust.get("plan_or_service") in services
                    else [cust.get("plan_or_service", services[0]), *services]
                )
                ed_service = st.selectbox(
                    "Service or Course *",
                    options=svc_opts,
                    index=svc_opts.index(cust.get("plan_or_service", svc_opts[0])),
                )
                status_idx = (
                    list(CUSTOMER_STATUSES).index(cust.get("status"))
                    if cust.get("status") in CUSTOMER_STATUSES
                    else 0
                )
                ed_status = st.selectbox(
                    "Customer Status",
                    options=list(CUSTOMER_STATUSES),
                    index=status_idx,
                )
            ed_notes = st.text_area("Notes", value=cust.get("notes", ""))
            save_btn = st.form_submit_button(
                "Save Customer Changes", type="primary", use_container_width=True
            )

        if save_btn:
            try:
                container.customers.update_customer(
                    customer_id=cust_id,
                    name=ed_name,
                    email=ed_email,
                    phone=ed_phone,
                    company=ed_company,
                    plan_or_service=ed_service,
                    status=ed_status,
                    notes=ed_notes,
                    actor=actor,
                )
                set_flash_message("success", "Customer updated successfully.")
                st.rerun()
            except ValidationError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Could not update customer: {exc}")
