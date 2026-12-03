"""Authentication, New User Registration (Sign Up), and Public Lead Capture UI."""

from __future__ import annotations

import streamlit as st

from codenixia.container import ServiceContainer
from codenixia.services.auth_service import AuthError
from codenixia.services.validation import ValidationError
from codenixia.ui.theme import render_flash_message, render_page_header, set_flash_message


def render_auth_gate(container: ServiceContainer) -> None:
    """Render admin setup, Sign In / Sign Up auth flow, and public Lead Capture."""
    st.markdown(
        """
        <div class="cx-hero-banner">
          <div style="font-size:1.6rem;font-weight:800;letter-spacing:0.05em;">CODENIXIA</div>
          <div style="font-size:0.95rem;color:#DBEAFE;margin-top:4px;">
            CODENIXIA – AI-Powered Business Automation Platform &bull;
            Intelligent Business. Automated Operations.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_auth, tab_public_capture = st.tabs(
        ["Workspace Sign In & Sign Up", "Public Lead Inquiry Form"]
    )

    with tab_auth:
        col_left, col_center, col_right = st.columns([1, 2.2, 1])
        with col_center:
            if container.auth.needs_initial_setup():
                st.subheader("Create Your Administrator Account")
                st.info(
                    "Welcome to CODENIXIA. No administrator exists yet. "
                    "Create your secure admin credentials to unlock the workspace."
                )
                show_init_pw = st.checkbox(
                    "Show passwords", key="init_setup_show_pw"
                )
                pw_type = "default" if show_init_pw else "password"
                with st.form("initial_admin_setup_form"):
                    full_name = st.text_input("Full Name", placeholder="e.g., Alex Morgan")
                    username = st.text_input("Username", placeholder="e.g., alex_admin")
                    email = st.text_input(
                        "Work Email", placeholder="e.g., alex@yourcompany.com"
                    )
                    password = st.text_input(
                        "Password",
                        type=pw_type,
                        help="Minimum 8 characters with uppercase, lowercase, and a number.",
                    )
                    confirm_password = st.text_input(
                        "Confirm Password", type=pw_type
                    )
                    submitted = st.form_submit_button(
                        "Create Admin Account & Continue",
                        type="primary",
                        use_container_width=True,
                    )

                if submitted:
                    if password != confirm_password:
                        st.error("Passwords do not match. Please re-enter them.")
                    else:
                        try:
                            with st.spinner("Setting up your administrator workspace..."):
                                container.auth.register_user(
                                    full_name=full_name,
                                    username=username,
                                    email=email,
                                    password=password,
                                    role="admin",
                                )
                                user, token = container.auth.authenticate(email, password)
                            st.session_state["auth_token"] = token
                            st.session_state["current_user"] = user
                            st.success("Admin account created! Loading your dashboard...")
                            st.rerun()
                        except (ValidationError, AuthError) as exc:
                            st.error(str(exc))
                        except Exception as exc:
                            st.error(f"Could not create account: {exc}")
            else:
                if st.session_state.get("auth_mode") not in {"signin", "signup"}:
                    st.session_state["auth_mode"] = "signin"
                mode = st.session_state["auth_mode"]

                m1, m2 = st.columns(2)
                with m1:
                    if st.button(
                        "Sign In",
                        type="primary" if mode == "signin" else "secondary",
                        use_container_width=True,
                        key="auth_switch_signin_btn",
                    ):
                        st.session_state["auth_mode"] = "signin"
                        st.rerun()
                with m2:
                    if st.button(
                        "Create New Account",
                        type="primary" if mode == "signup" else "secondary",
                        use_container_width=True,
                        key="auth_switch_signup_btn",
                    ):
                        st.session_state["auth_mode"] = "signup"
                        st.rerun()

                render_flash_message()

                if mode == "signin":
                    st.subheader("Sign In to Your Workspace")
                    st.caption(
                        "Access AI Assistant, Lead Management, Automation Center, and Analytics."
                    )
                    show_login_pw = st.checkbox(
                        "Show password", key="signin_show_pw"
                    )
                    with st.form("login_form"):
                        identifier = st.text_input(
                            "Email or Username",
                            value=st.session_state.get("prefill_identifier", ""),
                            placeholder="Enter your email or username",
                        )
                        password = st.text_input(
                            "Password",
                            type="default" if show_login_pw else "password",
                            placeholder="Enter your password",
                        )
                        submitted = st.form_submit_button(
                            "Sign In",
                            type="primary",
                            use_container_width=True,
                        )

                    if submitted:
                        try:
                            with st.spinner("Verifying credentials..."):
                                user, token = container.auth.authenticate(
                                    identifier, password
                                )
                            st.session_state.pop("prefill_identifier", None)
                            st.session_state["auth_token"] = token
                            st.session_state["current_user"] = user
                            st.success("Signed in successfully.")
                            st.rerun()
                        except AuthError as exc:
                            st.error(str(exc))
                        except Exception as exc:
                            st.error(
                                f"Sign-in failed due to an unexpected error: {exc}"
                            )

                    if st.button(
                        "Don't have an account? Create New Account",
                        use_container_width=True,
                        key="goto_signup_link_btn",
                    ):
                        st.session_state["auth_mode"] = "signup"
                        st.rerun()

                else:
                    st.subheader("Create New Account")
                    st.caption(
                        "Register a new CODENIXIA user account to access your business automation dashboard."
                    )
                    show_signup_pw = st.checkbox(
                        "Show passwords", key="signup_show_pw"
                    )
                    signup_pw_type = "default" if show_signup_pw else "password"

                    with st.form("signup_form"):
                        s_name = st.text_input(
                            "Full Name *", placeholder="e.g., Priya Nair"
                        )
                        s_email = st.text_input(
                            "Email Address *", placeholder="e.g., priya@company.com"
                        )
                        s_username = st.text_input(
                            "Username *",
                            placeholder="e.g., priya_nair",
                            help="3–32 characters using letters, numbers, '.', '_', or '-'.",
                        )
                        s_phone = st.text_input(
                            "Phone Number (optional)",
                            placeholder="e.g., +91 98765 43210",
                        )
                        s_password = st.text_input(
                            "Password *",
                            type=signup_pw_type,
                            help="At least 8 characters with uppercase, lowercase, and a number.",
                        )
                        s_confirm_pw = st.text_input(
                            "Confirm Password *",
                            type=signup_pw_type,
                        )
                        signup_submitted = st.form_submit_button(
                            "Create Account",
                            type="primary",
                            use_container_width=True,
                        )

                    if signup_submitted:
                        try:
                            with st.spinner("Creating your account..."):
                                created = container.auth.register_public_user(
                                    full_name=s_name,
                                    email=s_email,
                                    username=s_username,
                                    phone=s_phone,
                                    password=s_password,
                                    confirm_password=s_confirm_pw,
                                )
                            st.session_state["prefill_identifier"] = created["email"]
                            st.session_state["auth_mode"] = "signin"
                            set_flash_message(
                                "success",
                                "Account Created Successfully! Please sign in with your email or username.",
                            )
                            st.rerun()
                        except ValidationError as exc:
                            st.error(str(exc))
                        except Exception as exc:
                            st.error(f"Could not create account: {exc}")

                    if st.button(
                        "Already have an account? Sign In",
                        use_container_width=True,
                        key="goto_signin_link_btn",
                    ):
                        st.session_state["auth_mode"] = "signin"
                        st.rerun()

    with tab_public_capture:
        render_page_header(
            title="Request Automation Services or Course Information",
            subtitle="Submit your inquiry directly to CODENIXIA without signing in.",
            what_it_does="Collects prospective client inquiries and stores them in the CODENIXIA lead database.",
            why_useful="Gives website visitors a simple way to request services or training courses.",
            how_to_use="Fill in your name, email, and topic of interest, then click Submit Inquiry.",
            next_step="Our automation system records your request and notifies the CODENIXIA team.",
        )
        services = container.settings.get_services_list()
        with st.form("public_lead_capture_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                p_name = st.text_input("Your Name *")
                p_email = st.text_input("Email Address *")
                p_phone = st.text_input("Phone Number (optional)")
            with c2:
                p_company = st.text_input("Company or Organization (optional)")
                p_service = st.selectbox("Service or Course of Interest *", services)
            p_notes = st.text_area(
                "How can we help your business?",
                placeholder="Tell us about your automation goals or course questions...",
            )
            submit_public = st.form_submit_button(
                "Submit Inquiry", type="primary", use_container_width=True
            )

        if submit_public:
            try:
                with st.spinner("Saving your inquiry and running automation..."):
                    result = container.automation.capture_lead_with_automation(
                        name=p_name,
                        email=p_email,
                        phone=p_phone,
                        company=p_company,
                        service_interest=p_service,
                        source="Lead Capture Form",
                        notes=p_notes,
                        actor="Public Visitor",
                    )
                st.success(
                    f"Thank you, {result['lead']['name']}! Your inquiry has been saved."
                )
            except ValidationError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Could not submit inquiry: {exc}")
