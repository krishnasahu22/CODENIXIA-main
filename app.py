"""Main Streamlit entry point for CODENIXIA – AI-Powered Business Automation Platform."""

from __future__ import annotations

import streamlit as st

from codenixia.config.settings import (
    DEFAULT_ENV_PATH,
    AppConfig,
    load_config,
    save_env_values,
)
from codenixia.container import ServiceContainer, build_container
from codenixia.db.connection import DatabaseConnectionError, DatabaseManager
from codenixia.ui.auth_ui import render_auth_gate
from codenixia.ui.theme import inject_saas_theme, render_sidebar_brand


@st.cache_resource(show_spinner="Connecting to CODENIXIA services...")
def _cached_production_container(config_json: str) -> ServiceContainer:
    """Create and cache the live ServiceContainer keyed on full active config."""
    cfg = AppConfig.model_validate_json(config_json)
    return build_container(config=cfg)


def _resolve_container() -> tuple[ServiceContainer, AppConfig]:
    """Return injected test container (if present) or cached live container."""
    injected = st.session_state.get("_codenixia_test_container")
    if injected is not None:
        return injected, injected.config

    env_mtime = (
        DEFAULT_ENV_PATH.stat().st_mtime if DEFAULT_ENV_PATH.exists() else None
    )
    last_mtime = st.session_state.get("_loaded_env_mtime")
    force_reload = bool(st.session_state.pop("_force_env_reload", False)) or (
        env_mtime is not None and last_mtime is not None and env_mtime != last_mtime
    )
    if env_mtime is not None and last_mtime is None and DEFAULT_ENV_PATH.exists():
        # Pick up edits made to .env after the server process originally started
        force_reload = True

    if force_reload:
        _cached_production_container.clear()

    cfg = load_config(override=force_reload)
    st.session_state["_loaded_env_mtime"] = env_mtime
    return _cached_production_container(cfg.model_dump_json()), cfg


def _render_database_error_screen(message: str, current_cfg: AppConfig | None = None) -> None:
    """Render database diagnostics and an interactive .env setup form."""
    st.markdown(
        """
        <div class="cx-hero-banner">
          <h2 style="margin:0;">CODENIXIA – Database Setup Required</h2>
          <p style="margin:6px 0 0;color:#BFDBFE;">Intelligent Business. Automated Operations.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.error(f"Database Connection Issue: {message}")

    col_form, col_help = st.columns([1.45, 1.0])
    with col_form:
        st.markdown("#### Quick Setup: Connect Your Database")
        st.caption(
            f"Saves your connection details cleanly to `{DEFAULT_ENV_PATH.name}` "
            "(for Streamlit Cloud, paste the same keys into **App settings → Secrets** so they persist across restarts)."
        )
        tab_gsheets, tab_mongo = st.tabs(
            ["Google Sheets (Recommended)", "MongoDB (Atlas / Local)"]
        )

        with tab_gsheets:
            uploaded_sa = st.file_uploader(
                "Upload Service Account JSON file (optional)",
                type=["json"],
                key="gsheets_sa_upload",
                help="Download this JSON key from Google Cloud Console → IAM & Admin → Service Accounts.",
            )
            with st.form("gsheets_setup_form"):
                sheet_input = st.text_input(
                    "Google Sheet URL or Spreadsheet ID *",
                    value=(
                        current_cfg.google_sheets_spreadsheet_id
                        if current_cfg
                        else ""
                    ),
                    placeholder="https://docs.google.com/spreadsheets/d/1AbC.../edit or Spreadsheet ID",
                    help="Create a blank Google Sheet and share it with your Service Account email as Editor.",
                )
                sa_json_input = st.text_area(
                    "Google Service Account JSON *",
                    value="",
                    height=130,
                    placeholder='{"type": "service_account", "project_id": "...", "private_key": "...", "client_email": "..."}',
                    help="Paste the full JSON key contents, or upload the .json file above.",
                )
                gemini_gs_input = st.text_input(
                    "Gemini API Key (optional, can also be set later)",
                    value="",
                    type="password",
                    placeholder="Leave blank to keep existing key or configure later",
                )
                save_gsheets = st.form_submit_button(
                    "Test Google Sheets & Save .env",
                    type="primary",
                    use_container_width=True,
                )

            if save_gsheets:
                clean_sheet = sheet_input.strip()
                clean_sa = sa_json_input.strip()
                if not clean_sa and uploaded_sa is not None:
                    clean_sa = uploaded_sa.getvalue().decode("utf-8").strip()
                if not clean_sa and current_cfg and current_cfg.google_service_account_json:
                    clean_sa = current_cfg.google_service_account_json

                if not clean_sheet or not clean_sa:
                    st.error(
                        "Please provide both a Google Sheet URL / Spreadsheet ID and Service Account JSON."
                    )
                else:
                    with st.spinner("Connecting to Google Sheets and initializing tabs..."):
                        probe = DatabaseManager(
                            backend="gsheets",
                            spreadsheet_id=clean_sheet,
                            service_account_json=clean_sa,
                        )
                        ok, ping_msg = probe.ping()
                        probe.close()
                    if not ok:
                        st.error(f"Could not connect to Google Sheets: {ping_msg}")
                    else:
                        updates = {
                            "DB_BACKEND": "gsheets",
                            "GOOGLE_SHEETS_SPREADSHEET_ID": clean_sheet,
                            "GOOGLE_SERVICE_ACCOUNT_JSON": clean_sa,
                        }
                        if gemini_gs_input.strip():
                            updates["GEMINI_API_KEY"] = gemini_gs_input.strip()
                        save_env_values(updates)
                        _cached_production_container.clear()
                        st.session_state["_force_env_reload"] = True
                        st.success(
                            "Google Sheets connected and saved to .env! Opening CODENIXIA..."
                        )
                        st.rerun()

        with tab_mongo:
            with st.form("db_setup_form"):
                uri_input = st.text_input(
                    "MongoDB Connection URI *",
                    value=current_cfg.mongodb_uri if current_cfg else "",
                    placeholder="mongodb+srv://<user>:<password>@cluster.mongodb.net/?retryWrites=true&w=majority",
                    help="Use your MongoDB Atlas SRV URI or local URI (mongodb://localhost:27017).",
                )
                db_name_input = st.text_input(
                    "MongoDB Database Name *",
                    value=(
                        current_cfg.mongodb_db_name
                        if current_cfg and current_cfg.mongodb_db_name
                        else "codenixia_db"
                    ),
                )
                gemini_input = st.text_input(
                    "Gemini API Key (optional, can also be set later in .env)",
                    value="",
                    type="password",
                    placeholder="Leave blank to keep existing key or configure later",
                )
                save_and_connect = st.form_submit_button(
                    "Test Connection & Save .env",
                    type="primary",
                    use_container_width=True,
                )

            if save_and_connect:
                clean_uri = uri_input.strip()
                clean_db = db_name_input.strip() or "codenixia_db"
                if not clean_uri:
                    st.error("Please enter a valid MongoDB Connection URI.")
                else:
                    with st.spinner("Testing connection to MongoDB..."):
                        probe = DatabaseManager(
                            backend="mongodb", uri=clean_uri, db_name=clean_db
                        )
                        ok, ping_msg = probe.ping()
                        probe.close()
                    if not ok:
                        st.error(f"Could not connect with those details: {ping_msg}")
                    else:
                        updates = {
                            "DB_BACKEND": "mongodb",
                            "MONGODB_URI": clean_uri,
                            "MONGODB_DB_NAME": clean_db,
                        }
                        if gemini_input.strip():
                            updates["GEMINI_API_KEY"] = gemini_input.strip()
                        save_env_values(updates)
                        _cached_production_container.clear()
                        st.session_state["_force_env_reload"] = True
                        st.success("MongoDB connected and saved to .env! Opening CODENIXIA...")
                        st.rerun()

        if st.button("Retry Database Connection", key="retry_db_conn_btn"):
            _cached_production_container.clear()
            st.session_state["_force_env_reload"] = True
            st.rerun()

    with col_help:
        st.info(
            "**How to connect Google Sheets in 3 minutes:**\n\n"
            "1. Create a blank spreadsheet in **Google Sheets** and copy its URL or ID.\n"
            "2. In **Google Cloud Console**, enable the **Google Sheets API**.\n"
            "3. Go to **IAM & Admin → Service Accounts**, create a service account, and download a **JSON key**.\n"
            "4. Click **Share** on your Google Sheet and add the JSON's `client_email` as **Editor**.\n"
            "5. Paste the Sheet URL/ID and JSON key on the left (or in **Streamlit Cloud → Secrets**)."
        )
        st.caption(
            "CODENIXIA automatically creates the 8 worksheet tabs "
            "(`users`, `sessions`, `leads`, `customers`, `conversations`, "
            "`automation_logs`, `activity_logs`, `app_settings`) on first connection."
        )


def main() -> None:
    st.set_page_config(
        page_title="CODENIXIA – AI-Powered Business Automation Platform",
        page_icon="⚡",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_saas_theme()

    current_cfg: AppConfig | None = None
    try:
        container, current_cfg = _resolve_container()
        db_ok, db_msg = container.db_manager.ping()
        if not db_ok:
            _render_database_error_screen(db_msg, current_cfg)
            return
    except DatabaseConnectionError as exc:
        _render_database_error_screen(str(exc), current_cfg)
        return
    except Exception as exc:
        _render_database_error_screen(f"Unexpected startup failure: {exc}", current_cfg)
        return

    token = st.session_state.get("auth_token")
    current_user = container.auth.validate_session(token) if token else None
    if current_user is None:
        st.session_state.pop("auth_token", None)
        st.session_state.pop("current_user", None)
        st.session_state.pop("_active_container", None)
        render_auth_gate(container)
        return

    st.session_state["_active_container"] = container
    st.session_state["current_user"] = current_user
    render_sidebar_brand(current_user)

    is_admin = current_user.get("role") == "admin"
    pages = {
        "home": st.Page(
            "codenixia/ui/entries/home.py",
            title="Home",
            icon=":material/home:",
            url_path="home",
            default=True,
        ),
        "ai_assistant": st.Page(
            "codenixia/ui/entries/ai_assistant.py",
            title="AI Assistant",
            icon=":material/smart_toy:",
            url_path="ai-assistant",
        ),
        "lead_management": st.Page(
            "codenixia/ui/entries/lead_management.py",
            title="Lead Management",
            icon=":material/group:",
            url_path="lead-management",
        ),
        "lead_capture": st.Page(
            "codenixia/ui/entries/lead_capture.py",
            title="Lead Capture",
            icon=":material/person_add:",
            url_path="lead-capture",
        ),
        "analytics_reports": st.Page(
            "codenixia/ui/entries/analytics_reports.py",
            title="Analytics & Reports",
            icon=":material/analytics:",
            url_path="analytics-reports",
        ),
        "customer_management": st.Page(
            "codenixia/ui/entries/customer_management.py",
            title="Customer Management",
            icon=":material/badge:",
            url_path="customer-management",
        ),
    }
    if is_admin:
        pages["automation_center"] = st.Page(
            "codenixia/ui/entries/automation_center.py",
            title="Automation Center",
            icon=":material/bolt:",
            url_path="automation-center",
        )
        pages["activity_logs"] = st.Page(
            "codenixia/ui/entries/activity_logs.py",
            title="Activity Logs",
            icon=":material/history:",
            url_path="activity-logs",
        )
        pages["user_management"] = st.Page(
            "codenixia/ui/entries/user_management.py",
            title="User Management",
            icon=":material/manage_accounts:",
            url_path="user-management",
        )
    pages["settings"] = st.Page(
        "codenixia/ui/entries/settings_page.py",
        title="Settings",
        icon=":material/settings:",
        url_path="settings",
    )
    st.session_state["_nav_pages"] = pages

    with st.sidebar:
        st.divider()
        if st.button("Sign Out", use_container_width=True, key="sidebar_signout_btn"):
            container.auth.logout(token, actor=current_user.get("email", "User"))
            st.session_state.pop("auth_token", None)
            st.session_state.pop("current_user", None)
            st.session_state.pop("_active_container", None)
            st.rerun()

    nav = st.navigation(list(pages.values()), position="sidebar")
    nav.run()


if __name__ == "__main__":
    main()
