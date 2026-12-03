"""End-to-end Streamlit AppTest UI & workflow tests for CODENIXIA."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import mongomock
from streamlit.testing.v1 import AppTest

from codenixia.config.settings import AppConfig
from codenixia.container import ServiceContainer, build_container

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"


class _FakeSMTP:
    def __init__(self, host, port, timeout=15) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def ehlo(self):
        return (250, b"OK")

    def starttls(self):
        return (220, b"Ready")

    def login(self, username, password):
        return (235, b"Authenticated")

    def send_message(self, msg):
        return {}

    def noop(self):
        return (250, b"OK")


class _FakeGenAIClient:
    def __init__(self) -> None:
        self.models = SimpleNamespace(
            generate_content=lambda **kwargs: SimpleNamespace(
                text="CODENIXIA provides AI automation and training bootcamps."
            )
        )


def _make_test_container() -> ServiceContainer:
    cfg = AppConfig(
        app_name="CODENIXIA",
        app_full_name="CODENIXIA – AI-Powered Business Automation Platform",
        app_tagline="Intelligent Business. Automated Operations.",
        app_env="testing",
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="codenixia_ui_test",
        secret_key="ui-test-signing-key",
        has_persistent_secret=True,
        gemini_api_key="fake-test-key",
        gemini_model="gemini-2.5-flash",
        smtp_host="smtp.codenixia.test",
        smtp_port=587,
        smtp_username="mailer",
        smtp_password="pw",
        smtp_use_tls=True,
        smtp_from_email="noreply@codenixia.test",
        smtp_from_name="CODENIXIA Automation",
        admin_notification_email="admin@codenixia.test",
    )
    return build_container(
        config=cfg,
        mongo_client=mongomock.MongoClient(tz_aware=True),
        genai_client=_FakeGenAIClient(),
        smtp_factory=_FakeSMTP,
    )


def test_app_displays_database_error_without_uri(tmp_path, monkeypatch) -> None:
    missing_env = tmp_path / "missing.env"
    monkeypatch.setattr("codenixia.config.settings.DEFAULT_ENV_PATH", missing_env)
    monkeypatch.setattr("app.DEFAULT_ENV_PATH", missing_env)
    monkeypatch.setenv("DB_BACKEND", "auto")
    monkeypatch.setenv("GOOGLE_SHEETS_SPREADSHEET_ID", "")
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", "")
    monkeypatch.setenv("MONGODB_URI", "")
    at = AppTest.from_file(APP_PATH, default_timeout=15)
    at.run()
    assert not at.exception
    assert any("MONGODB_URI" in e.value for e in at.error)

    # Submitting empty Google Sheets Quick Setup form shows clean validation error
    at.form_submit_button[0].click()
    at.run()
    assert not at.exception
    assert any("Google Sheet URL" in e.value for e in at.error)

    # Submitting empty MongoDB Quick Setup form shows clean validation error
    at.form_submit_button[1].click()
    at.run()
    assert not at.exception
    assert any("Please enter a valid MongoDB Connection URI" in e.value for e in at.error)

    # Clicking Retry button does not crash
    at.button(key="retry_db_conn_btn").click()
    at.run()
    assert not at.exception


def test_onboarding_public_lead_and_all_nine_pages() -> None:
    container = _make_test_container()
    at = AppTest.from_file(APP_PATH, default_timeout=20)
    at.session_state["_codenixia_test_container"] = container
    at.run()
    assert not at.exception

    # 1. Verify initial admin setup screen renders and creates admin account
    assert any("Create Your Administrator Account" in s.value for s in at.subheader)
    at.text_input[0].set_value("Krish Admin")
    at.text_input[1].set_value("krish_admin")
    at.text_input[2].set_value("krish@codenixia.ai")
    at.text_input[3].set_value("StrongPass123")
    at.text_input[4].set_value("StrongPass123")
    at.form_submit_button[0].click()
    at.run()
    assert not at.exception
    assert at.session_state["current_user"]["email"] == "krish@codenixia.ai"

    # 2. Home page renders and Quick Action navigates to Lead Capture
    at.button(key="home_qa_capture").click()
    at.run()
    assert not at.exception

    # 3. Lead Capture submits a real lead and runs automation
    at.text_input[0].set_value("Ananya Rao")
    at.text_input[1].set_value("ananya@client.io")
    at.text_input[2].set_value("+91 98111 22333")
    at.text_input[3].set_value("ClientWorks")
    at.text_area[0].set_value("Interested in AI Business Automation.")
    at.form_submit_button[0].click()
    at.run()
    assert not at.exception
    assert any("captured successfully" in s.value for s in at.success)
    assert container.repos.leads.count() == 1

    # 4. AI Assistant page: ask suggested question & summarize lead
    at.switch_page("codenixia/ui/entries/ai_assistant.py").run()
    assert not at.exception
    at.button(key="suggested_q_0").click()
    at.run()
    assert not at.exception
    assert container.repos.conversations.count() == 1

    at.button(key="ai_gen_summary_btn").click()
    at.run()
    assert not at.exception
    assert any("generated and saved" in s.value for s in at.success)

    # 5. Lead Management page: convert lead to Customer & test delete dialog
    at.switch_page("codenixia/ui/entries/lead_management.py").run()
    assert not at.exception
    lead_id = container.leads.list_leads()[0]["id"]
    at.selectbox(key=f"lm_quick_status_{lead_id}").select("Converted")
    at.button(key=f"lm_apply_status_{lead_id}").click()
    at.run()
    assert not at.exception
    assert container.repos.customers.count() == 1

    # 6. Automation Center page
    at.switch_page("codenixia/ui/entries/automation_center.py").run()
    assert not at.exception
    at.button(key="ac_btn_full").click()
    at.run()
    assert not at.exception
    assert container.automation.get_summary_metrics()["total"] >= 4

    # 7. Analytics & Reports page
    at.switch_page("codenixia/ui/entries/analytics_reports.py").run()
    assert not at.exception
    assert len(at.download_button) >= 1

    # 8. Customer Management page + delete confirmation dialog
    at.switch_page("codenixia/ui/entries/customer_management.py").run()
    assert not at.exception
    cust_id = container.customers.list_customers()[0]["id"]
    at.button(key=f"cm_delete_btn_{cust_id}").click()
    at.run()
    assert not at.exception
    at.button(key=f"del_cust_{cust_id}_confirm_yes").click()
    at.run()
    assert not at.exception
    assert container.repos.customers.count() == 0

    # 9. Activity Logs page
    at.switch_page("codenixia/ui/entries/activity_logs.py").run()
    assert not at.exception
    assert len(container.activity.list_activities()) >= 3

    # 10. Settings page diagnostics & sign out
    at.switch_page("codenixia/ui/entries/settings_page.py").run()
    assert not at.exception
    at.button(key="diag_test_mongo").click()
    at.run()
    assert not at.exception
    assert any("Connected to MongoDB" in s.value for s in at.success)

    at.button(key="sidebar_signout_btn").click()
    at.run()
    assert not at.exception
    assert "auth_token" not in at.session_state


def test_public_lead_capture_without_login() -> None:
    container = _make_test_container()
    # Pre-register an admin so Login + Public Lead Inquiry tabs render cleanly
    container.auth.register_user(
        full_name="Admin User",
        username="adminuser",
        email="admin@codenixia.ai",
        password="StrongPassword1",
        role="admin",
    )
    at = AppTest.from_file(APP_PATH, default_timeout=20)
    at.session_state["_codenixia_test_container"] = container
    at.run()
    assert not at.exception

    # Public form is rendered in the second tab; submit it directly
    at.text_input[2].set_value("Public Prospect")
    at.text_input[3].set_value("prospect@visitor.com")
    at.text_input[4].set_value("+1 555 019 8877")
    at.text_input[5].set_value("Visitor Co")
    at.text_area[0].set_value("Looking for AI Mastery Course info.")
    at.form_submit_button[1].click()
    at.run()
    assert not at.exception
    assert any("Thank you, Public Prospect" in s.value for s in at.success)
    assert container.repos.leads.count() == 1


def test_user_signup_login_rbac_and_admin_user_management() -> None:
    container = _make_test_container()
    container.auth.register_user(
        full_name="Root Admin",
        username="root_admin",
        email="root@codenixia.ai",
        password="AdminPassword1",
        role="admin",
    )

    at = AppTest.from_file(APP_PATH, default_timeout=20)
    at.session_state["_codenixia_test_container"] = container
    at.run()
    assert not at.exception

    # Switch to Create New Account (Sign Up)
    at.button(key="auth_switch_signup_btn").click()
    at.run()
    assert not at.exception
    assert any("Create New Account" in s.value for s in at.subheader)

    # Password mismatch triggers clear validation error
    at.text_input[0].set_value("Rohan Verma")
    at.text_input[1].set_value("rohan@client.com")
    at.text_input[2].set_value("rohan_v")
    at.text_input[3].set_value("+91 98765 43210")
    at.text_input[4].set_value("UserStrong1")
    at.text_input[5].set_value("MismatchPass2")
    at.form_submit_button[0].click()
    at.run()
    assert not at.exception
    assert any("do not match" in e.value for e in at.error)

    # Valid registration succeeds and redirects back to Sign In with prefilled email
    at.text_input[0].set_value("Rohan Verma")
    at.text_input[1].set_value("rohan@client.com")
    at.text_input[2].set_value("rohan_v")
    at.text_input[3].set_value("+91 98765 43210")
    at.text_input[4].set_value("UserStrong1")
    at.text_input[5].set_value("UserStrong1")
    at.form_submit_button[0].click()
    at.run()
    assert not at.exception
    assert st_has_success(at, "Account Created Successfully")
    assert at.session_state["auth_mode"] == "signin"

    # Log in as the newly registered standard User
    at.text_input[0].set_value("rohan_v")
    at.text_input[1].set_value("UserStrong1")
    at.form_submit_button[0].click()
    at.run()
    assert not at.exception
    assert at.session_state["current_user"]["role"] == "user"
    assert "user_management" not in at.session_state["_nav_pages"]
    assert "automation_center" not in at.session_state["_nav_pages"]

    # Standard user accessing Settings only sees Account & Security (no admin .env diagnostics)
    at.switch_page("codenixia/ui/entries/settings_page.py").run()
    assert not at.exception
    assert len(at.button) >= 1
    assert not any(b.key == "diag_test_mongo" for b in at.button)

    # Sign out and sign in as Admin
    at.button(key="sidebar_signout_btn").click()
    at.run()
    at.text_input[0].set_value("root@codenixia.ai")
    at.text_input[1].set_value("AdminPassword1")
    at.form_submit_button[0].click()
    at.run()
    assert not at.exception
    assert "user_management" in at.session_state["_nav_pages"]

    # Open Admin User Management page
    at.switch_page("codenixia/ui/entries/user_management.py").run()
    assert not at.exception
    rohan_doc = container.repos.users.get_by_email("rohan@client.com")
    assert rohan_doc is not None
    rohan_id = rohan_doc["id"]

    # Search for Rohan and deactivate his account
    at.text_input(key="um_search").set_value("rohan")
    at.run()
    at.button(key=f"um_toggle_active_btn_{rohan_id}").click()
    at.run()
    assert not at.exception
    assert container.repos.users.get_by_id(rohan_id)["is_active"] is False

    # Assign role and delete with modal confirmation
    at.selectbox(key=f"um_role_select_{rohan_id}").select("admin")
    at.button(key=f"um_update_role_btn_{rohan_id}").click()
    at.run()
    assert not at.exception
    assert container.repos.users.get_by_id(rohan_id)["role"] == "admin"

    at.button(key=f"um_delete_btn_{rohan_id}").click()
    at.run()
    at.button(key=f"del_user_{rohan_id}_confirm_yes").click()
    at.run()
    assert not at.exception
    assert container.repos.users.get_by_id(rohan_id) is None


def st_has_success(at: AppTest, substring: str) -> bool:
    return any(substring in s.value for s in at.success)
