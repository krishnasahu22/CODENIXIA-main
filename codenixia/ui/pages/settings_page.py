"""Page 9: Platform Settings, Automation Toggles, Integration Tests, and Security."""

from __future__ import annotations

import streamlit as st

from codenixia.config.settings import save_env_values
from codenixia.container import ServiceContainer
from codenixia.services.auth_service import AuthError
from codenixia.services.validation import ValidationError
from codenixia.ui.theme import render_page_header, set_flash_message


def _render_account_security_tab(container: ServiceContainer, user: dict) -> None:
    """Render user profile details and password change form."""
    st.markdown("#### Account Profile")
    st.markdown(
        f"**Name:** {user.get('full_name', '—')}  \n"
        f"**Email:** {user.get('email', '—')}  \n"
        f"**Username:** @{user.get('username', '—')}  \n"
        f"**Role:** {str(user.get('role', 'user')).title()}"
    )
    st.divider()
    st.markdown("#### Change Your Password")
    st.caption(
        "Updating your password revokes active sessions and signs you back in cleanly."
    )
    show_pw = st.checkbox("Show passwords", key="settings_sec_show_pw")
    pw_type = "default" if show_pw else "password"
    with st.form("settings_password_form", clear_on_submit=True):
        cur_pw = st.text_input("Current Password", type=pw_type)
        new_pw = st.text_input(
            "New Password",
            type=pw_type,
            help="Minimum 8 characters with uppercase, lowercase, and a number.",
        )
        conf_pw = st.text_input("Confirm New Password", type=pw_type)
        pw_submit = st.form_submit_button(
            "Update Password", type="primary", use_container_width=True
        )

    if pw_submit:
        if new_pw != conf_pw:
            st.error("New password and confirmation do not match.")
        else:
            try:
                container.auth.change_password(
                    user_id=user["id"],
                    current_password=cur_pw,
                    new_password=new_pw,
                )
                _, fresh_token = container.auth.authenticate(
                    user["email"], new_pw
                )
                st.session_state["auth_token"] = fresh_token
                st.success("Password updated successfully.")
            except (AuthError, ValidationError) as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Could not update password: {exc}")


def render_settings_page(container: ServiceContainer, user: dict) -> None:
    """Render business settings, automation controls, connection diagnostics, and security."""
    is_admin = user.get("role") == "admin"
    render_page_header(
        title="Settings",
        subtitle=(
            "Configure business details, AI context, automation toggles, and account security."
            if is_admin
            else "Manage your CODENIXIA profile details and account password."
        ),
        what_it_does=(
            "Lets you customize services, courses, automation workflows, and check integration health."
            if is_admin
            else "Lets you review your account profile and update your login password securely."
        ),
        why_useful="Keeps your account and platform settings organized and secure.",
        how_to_use=(
            "Switch between the tabs below to update settings, run connection tests, or change your password."
            if is_admin
            else "Enter your current password and a strong new password below to update your credentials."
        ),
        next_step=(
            "Verify database, Gemini, and SMTP connections in Integration Diagnostics."
            if is_admin
            else "Keep your password secure and avoid sharing credentials."
        ),
    )

    if not is_admin:
        _render_account_security_tab(container, user)
        return

    actor = user.get("email", "Admin")
    tab_biz, tab_auto, tab_diag, tab_sec = st.tabs(
        [
            "Business & AI Context",
            "Automation Preferences",
            "Integration Diagnostics",
            "Account & Security",
        ]
    )

    with tab_biz:
        biz = container.settings.get_business_settings()
        with st.form("settings_business_form"):
            b_name = st.text_input("Business Name *", value=biz["business_name"])
            b_tagline = st.text_input("Tagline *", value=biz["business_tagline"])
            b_support = st.text_input(
                "Support / Notification Email",
                value=biz["support_email"],
                help="Fallback admin email used for lead notifications.",
            )
            services_text = st.text_area(
                "Services & Courses Offered (one per line) *",
                value="\n".join(biz["services_and_courses"]),
                height=160,
            )
            b_context = st.text_area(
                "AI Assistant Business & Course Knowledge Context",
                value=biz["business_knowledge_context"],
                height=120,
                help="Used by the Gemini AI Assistant to answer questions accurately.",
            )
            save_biz = st.form_submit_button(
                "Save Business Settings", type="primary", use_container_width=True
            )

        if save_biz:
            try:
                services_list = [
                    line.strip()
                    for line in services_text.splitlines()
                    if line.strip()
                ]
                container.settings.update_business_settings(
                    business_name=b_name,
                    business_tagline=b_tagline,
                    support_email=b_support,
                    services_and_courses=services_list,
                    business_knowledge_context=b_context,
                    actor=actor,
                )
                st.success("Business settings saved successfully.")
            except ValidationError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Could not save settings: {exc}")

    with tab_auto:
        prefs = container.settings.get_automation_settings()
        with st.form("settings_automation_form"):
            master_on = st.toggle(
                "Enable Lead Capture Automation Pipeline",
                value=prefs["automation_enabled"],
                help="Master switch for automated workflows when new leads are captured.",
            )
            ai_sum_on = st.toggle(
                "Auto-Generate AI Lead Summary (Gemini)",
                value=prefs["auto_ai_summary"],
            )
            admin_mail_on = st.toggle(
                "Send Automatic Admin Email Notifications",
                value=prefs["auto_admin_email"],
            )
            cust_mail_on = st.toggle(
                "Send Automatic Customer Confirmation Emails",
                value=prefs["auto_customer_email"],
            )
            save_auto = st.form_submit_button(
                "Save Automation Preferences", type="primary", use_container_width=True
            )

        if save_auto:
            container.settings.update_automation_settings(
                automation_enabled=master_on,
                auto_admin_email=admin_mail_on,
                auto_customer_email=cust_mail_on,
                auto_ai_summary=ai_sum_on,
                actor=actor,
            )
            st.success("Automation preferences updated.")

    with tab_diag:
        st.markdown("#### Environment & Integration Diagnostics")
        st.caption(
            "Sensitive keys are loaded strictly from `.env` and masked below. "
            "Never hardcode credentials in source files."
        )
        diag = container.config.masked_diagnostics()
        st.json(diag)

        if not diag["persistent_secret_configured"]:
            st.warning(
                "SECRET_KEY is not set in `.env`. Set a strong random `SECRET_KEY` so user sessions persist securely across server restarts."
            )

        c1, c2, c3 = st.columns(3)
        with c1:
            if st.button(
                "Test Database Connection",
                use_container_width=True,
                key="diag_test_mongo",
            ):
                ok, msg = container.db_manager.ping()
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)
        with c2:
            if st.button(
                "Test Gemini AI Connection",
                use_container_width=True,
                key="diag_test_gemini",
            ):
                with st.spinner("Testing Gemini..."):
                    ok, msg = container.ai.test_connection()
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)
        with c3:
            if st.button(
                "Test SMTP Connection",
                use_container_width=True,
                key="diag_test_smtp",
            ):
                with st.spinner("Testing SMTP server..."):
                    ok, msg = container.email.test_connection()
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)

        with st.expander("Configure Gemini AI & SMTP Keys (.env)", expanded=False):
            st.caption(
                "Leave any password or API key field blank to keep its existing value in `.env`."
            )
            with st.form("settings_env_keys_form", clear_on_submit=True):
                new_gemini_key = st.text_input(
                    "Gemini API Key",
                    type="password",
                    placeholder="AIza...",
                )
                e1, e2 = st.columns(2)
                with e1:
                    new_smtp_host = st.text_input(
                        "SMTP Host",
                        value=container.config.smtp_host,
                        placeholder="smtp.gmail.com",
                    )
                    new_smtp_user = st.text_input(
                        "SMTP Username",
                        value=container.config.smtp_username,
                    )
                    new_from_email = st.text_input(
                        "SMTP From Email",
                        value=container.config.smtp_from_email,
                    )
                with e2:
                    new_smtp_port = st.number_input(
                        "SMTP Port",
                        min_value=1,
                        max_value=65535,
                        value=int(container.config.smtp_port),
                    )
                    new_smtp_pass = st.text_input(
                        "SMTP Password / App Password",
                        type="password",
                        placeholder="Leave blank to keep existing password",
                    )
                    new_admin_email = st.text_input(
                        "Admin Notification Email",
                        value=container.config.admin_notification_email,
                    )
                save_keys_btn = st.form_submit_button(
                    "Save Integration Keys to .env",
                    type="primary",
                    use_container_width=True,
                )

            if save_keys_btn:
                updates = {
                    "SMTP_HOST": new_smtp_host.strip(),
                    "SMTP_PORT": str(int(new_smtp_port)),
                    "SMTP_USERNAME": new_smtp_user.strip(),
                    "SMTP_FROM_EMAIL": new_from_email.strip(),
                    "ADMIN_NOTIFICATION_EMAIL": new_admin_email.strip(),
                }
                if new_gemini_key.strip():
                    updates["GEMINI_API_KEY"] = new_gemini_key.strip()
                if new_smtp_pass.strip():
                    updates["SMTP_PASSWORD"] = new_smtp_pass.strip()

                save_env_values(updates)
                st.cache_resource.clear()
                st.session_state["_force_env_reload"] = True
                set_flash_message(
                    "success", "Integration keys saved to .env and reloaded."
                )
                st.rerun()

    with tab_sec:
        _render_account_security_tab(container, user)
