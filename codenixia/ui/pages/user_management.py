"""Admin-only User Management page: view, search, activate/deactivate, roles, delete."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from codenixia.container import ServiceContainer
from codenixia.services.auth_service import AuthError
from codenixia.services.validation import USER_ROLES, ValidationError
from codenixia.ui.theme import (
    format_timestamp,
    render_empty_state,
    render_kpi_card,
    render_page_header,
    set_flash_message,
    show_delete_confirmation_dialog,
    status_badge_html,
)


def render_user_management_page(container: ServiceContainer, user: dict) -> None:
    """Render Admin User Management with strict RBAC protection."""
    if user.get("role") != "admin":
        st.error(
            "Access Denied: Only authorized administrators can access User Management."
        )
        return

    render_page_header(
        title="User Management",
        subtitle="Manage registered CODENIXIA users, roles, account status, and access.",
        what_it_does="Displays all registered accounts with tools to search, activate/deactivate, assign roles, or delete users.",
        why_useful="Keeps workspace access secure and ensures only active, authorized team members can sign in.",
        how_to_use="Search or filter accounts below, then pick a user to update their status, role, or remove access.",
        next_step="Review newly registered users and assign Administrator or User roles as needed.",
    )

    all_users = container.auth.list_users(user, limit=500)
    total_count = len(all_users)
    active_count = sum(1 for u in all_users if u.get("is_active", True))
    admin_count = sum(1 for u in all_users if u.get("role") == "admin")
    inactive_count = total_count - active_count

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Registered Users", total_count, "Total accounts", "#1D4ED8")
    with k2:
        render_kpi_card("Active Accounts", active_count, "Allowed to sign in", "#10B981")
    with k3:
        render_kpi_card("Administrators", admin_count, "Full platform access", "#0F274D")
    with k4:
        render_kpi_card("Deactivated", inactive_count, "Sign-in blocked", "#DC2626")

    st.divider()
    f1, f2, f3 = st.columns([2.2, 1.0, 1.0])
    with f1:
        search_term = st.text_input(
            "Search Users by Name, Email, or Username",
            placeholder="Type a name, email, or username...",
            key="um_search",
        )
    with f2:
        role_filter = st.selectbox(
            "Filter by Role",
            options=["All", "Admin", "User"],
            key="um_role_filter",
        )
    with f3:
        status_filter = st.selectbox(
            "Filter by Status",
            options=["All", "Active", "Inactive"],
            key="um_status_filter",
        )

    filtered_users = container.auth.list_users(
        user,
        search_term=search_term,
        role=role_filter,
        status=status_filter,
        limit=300,
    )

    if not filtered_users:
        render_empty_state(
            "No Users Match Your Search",
            "Try clearing your search keyword or role/status filters.",
        )
        return

    rows = [
        {
            "Full Name": u.get("full_name", ""),
            "Email": u.get("email", ""),
            "Username": u.get("username", ""),
            "Phone": u.get("phone") or "—",
            "Role": str(u.get("role", "user")).title(),
            "Status": "Active" if u.get("is_active", True) else "Inactive",
            "Registered": format_timestamp(u.get("created_at")),
            "Last Sign In": format_timestamp(u.get("last_login_at")),
        }
        for u in filtered_users
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.divider()
    st.markdown("#### Manage Selected User")

    user_map = {
        f"{u['full_name']} ({u['email']} • @{u['username']}) — "
        f"{str(u.get('role', 'user')).title()} • "
        f"{'Active' if u.get('is_active', True) else 'Inactive'}": u
        for u in filtered_users
    }
    selected_label = st.selectbox(
        "Select a User Account",
        options=list(user_map.keys()),
        key="um_selected_user",
    )
    target = user_map[selected_label]
    target_id = target["id"]
    is_active = bool(target.get("is_active", True))
    current_role = (
        target.get("role") if target.get("role") in USER_ROLES else "user"
    )

    info_col1, info_col2 = st.columns(2)
    with info_col1:
        st.markdown(
            f"**Full Name:** {target.get('full_name', '—')}  \n"
            f"**Email:** {target.get('email', '—')}  \n"
            f"**Username:** @{target.get('username', '—')}  \n"
            f"**Phone:** {target.get('phone') or '—'}"
        )
    with info_col2:
        st.markdown(
            f"**Account Status:** {status_badge_html('Active' if is_active else 'Paused')}  \n"
            f"**Role:** {str(current_role).title()}  \n"
            f"**Registered On:** {format_timestamp(target.get('created_at'))}  \n"
            f"**Last Sign In:** {format_timestamp(target.get('last_login_at'))}",
            unsafe_allow_html=True,
        )

    c_role, c_role_btn, c_status_btn, c_del_btn = st.columns([1.2, 1.0, 1.1, 1.0])
    with c_role:
        chosen_role = st.selectbox(
            "Assign Role",
            options=list(USER_ROLES),
            index=list(USER_ROLES).index(current_role),
            format_func=lambda r: r.title(),
            key=f"um_role_select_{target_id}",
        )
    with c_role_btn:
        st.write("")
        st.write("")
        if st.button(
            "Update Role",
            type="primary",
            use_container_width=True,
            key=f"um_update_role_btn_{target_id}",
        ):
            try:
                container.auth.assign_user_role(user, target_id, chosen_role)
                set_flash_message(
                    "success",
                    f"Updated role for '{target['email']}' to {chosen_role.title()}.",
                )
                st.rerun()
            except (ValidationError, AuthError) as exc:
                st.error(str(exc))

    with c_status_btn:
        st.write("")
        st.write("")
        action_label = "Deactivate Account" if is_active else "Activate Account"
        if st.button(
            action_label,
            use_container_width=True,
            key=f"um_toggle_active_btn_{target_id}",
        ):
            try:
                container.auth.set_user_active_status(
                    user, target_id, not is_active
                )
                set_flash_message(
                    "success",
                    f"{'Deactivated' if is_active else 'Activated'} account '{target['email']}'.",
                )
                st.rerun()
            except (ValidationError, AuthError) as exc:
                st.error(str(exc))

    with c_del_btn:
        st.write("")
        st.write("")
        if st.button(
            "Delete User",
            use_container_width=True,
            key=f"um_delete_btn_{target_id}",
        ):
            def _confirm_del_user() -> None:
                container.auth.delete_user(user, target_id)
                set_flash_message(
                    "success", f"Deleted user account '{target['email']}'."
                )

            show_delete_confirmation_dialog(
                title="Delete User Account?",
                item_label=f"{target['full_name']} ({target['email']})",
                warning_message=(
                    "Deleting this user permanently removes their account and revokes all active sessions."
                ),
                confirm_callback=_confirm_del_user,
                key_prefix=f"del_user_{target_id}",
            )
