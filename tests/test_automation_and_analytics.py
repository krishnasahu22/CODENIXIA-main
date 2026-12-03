"""Tests for Module 5: Email, Automation Center pipeline, and Analytics services."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from codenixia.config.settings import AppConfig
from codenixia.db.repositories import RepositoryRegistry
from codenixia.services.activity_service import ActivityService
from codenixia.services.ai_service import AIService
from codenixia.services.analytics_service import AnalyticsService
from codenixia.services.automation_service import AutomationService
from codenixia.services.customer_service import CustomerService
from codenixia.services.email_service import EmailService
from codenixia.services.lead_service import LeadService
from codenixia.services.settings_service import SettingsService


class _FakeSMTP:
    sent_messages: list = []

    def __init__(self, host, port, timeout=15) -> None:
        self.host = host
        self.port = port
        self.logged_in = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def ehlo(self):
        return (250, b"OK")

    def starttls(self):
        return (220, b"Ready")

    def login(self, username, password):
        self.logged_in = True
        return (235, b"Authenticated")

    def send_message(self, msg):
        self.__class__.sent_messages.append(msg)

    def noop(self):
        return (250, b"OK")


class _FakeGenAIClient:
    def __init__(self) -> None:
        self.models = SimpleNamespace(
            generate_content=lambda **kwargs: SimpleNamespace(
                text="High-intent lead seeking workflow automation. Follow up within 24 hours."
            )
        )


def test_email_service_unconfigured_and_configured(test_config: AppConfig) -> None:
    unconfigured = EmailService(test_config)
    res_fail = unconfigured.send_email("user@example.com", "Hello", "Body")
    assert res_fail.ok is False
    assert "SMTP is not configured" in res_fail.error

    _FakeSMTP.sent_messages.clear()
    smtp_cfg = test_config.model_copy(
        update={
            "smtp_host": "smtp.example.test",
            "smtp_username": "mailer",
            "smtp_password": "app-password",
            "smtp_from_email": "noreply@codenixia.test",
            "admin_notification_email": "admin@codenixia.test",
        }
    )
    email_svc = EmailService(smtp_cfg, smtp_factory=_FakeSMTP)
    ok_conn, _ = email_svc.test_connection()
    assert ok_conn is True

    sent = email_svc.send_customer_confirmation(
        {"name": "Ananya", "email": "ananya@client.com", "service_interest": "AI Mastery Course"}
    )
    assert sent.ok is True
    assert len(_FakeSMTP.sent_messages) == 1
    assert _FakeSMTP.sent_messages[0]["To"] == "ananya@client.com"


def test_automation_pipeline_success_and_error_tracking(
    repos: RepositoryRegistry, test_config: AppConfig
) -> None:
    _FakeSMTP.sent_messages.clear()
    smtp_cfg = test_config.model_copy(
        update={
            "smtp_host": "smtp.example.test",
            "smtp_from_email": "noreply@codenixia.test",
            "admin_notification_email": "admin@codenixia.test",
        }
    )
    activity = ActivityService(repos.activity_logs)
    settings_svc = SettingsService(repos.app_settings, smtp_cfg, activity)
    customers = CustomerService(repos.customers, activity=activity)
    leads = LeadService(
        repos.leads,
        customer_service=customers,
        automation_logs=repos.automation_logs,
        activity=activity,
    )
    ai = AIService(
        api_key="test-key",
        model_name="gemini-2.5-flash",
        conversations=repos.conversations,
        settings_service=settings_svc,
        activity=activity,
        client=_FakeGenAIClient(),
    )
    email_svc = EmailService(smtp_cfg, smtp_factory=_FakeSMTP)
    automation = AutomationService(
        automation_logs=repos.automation_logs,
        lead_service=leads,
        ai_service=ai,
        email_service=email_svc,
        settings_service=settings_svc,
        activity=activity,
    )

    outcome = automation.capture_lead_with_automation(
        name="Vikram Mehta",
        email="vikram@acme.io",
        company="Acme AI",
        service_interest="AI Business Automation",
        notes="Wants automated CRM alerts.",
    )
    assert "High-intent lead" in outcome["lead"]["ai_summary"]
    assert len(_FakeSMTP.sent_messages) == 2  # Admin + Customer
    metrics = automation.get_summary_metrics()
    assert metrics["success"] == 4
    assert metrics["failed"] == 0

    # Test error tracking when SMTP fails
    broken_email = EmailService(test_config)  # unconfigured SMTP
    broken_auto = AutomationService(
        automation_logs=repos.automation_logs,
        lead_service=leads,
        ai_service=ai,
        email_service=broken_email,
        settings_service=settings_svc,
        activity=activity,
    )
    broken_auto.capture_lead_with_automation(
        name="Test Error",
        email="err@acme.io",
        service_interest="AI Mastery Course",
    )
    failed_logs = broken_auto.list_logs(status="Failed")
    assert len(failed_logs) == 2  # Admin email + Customer email failed cleanly


def test_analytics_service_real_aggregations_and_csv(
    repos: RepositoryRegistry,
) -> None:
    activity = ActivityService(repos.activity_logs)
    customers = CustomerService(repos.customers, activity=activity)
    leads = LeadService(repos.leads, customer_service=customers, activity=activity)

    l1 = leads.create_lead(
        name="Lead One",
        email="one@example.com",
        service_interest="AI Business Automation",
        source="Lead Capture Form",
        status="New",
    )
    l2 = leads.create_lead(
        name="Lead Two",
        email="two@example.com",
        service_interest="AI Mastery Course",
        source="Manual Entry",
        status="Converted",
    )
    assert l1 and l2

    repos.conversations.upsert_messages(
        session_id="s1",
        user_id="u1",
        title="Course Info",
        messages=[{"role": "user", "content": "Hi"}],
    )

    # Backdate one lead to verify monthly aggregation sorts cleanly
    repos.leads.collection.update_one(
        {"email": "one@example.com"},
        {"$set": {"created_at": datetime(2026, 11, 15, 10, 0, tzinfo=timezone.utc)}},
    )

    analytics = AnalyticsService(repos)
    kpis = analytics.get_home_kpis()
    assert kpis["total_leads"] == 2
    assert kpis["new_leads"] == 1
    assert kpis["converted_leads"] == 1
    assert kpis["total_conversations"] == 1
    assert kpis["conversion_rate"] == 50.0

    report = analytics.get_analytics_report(days=14)
    assert len(report["daily_trend"]) == 14
    assert len(report["monthly_trend"]) >= 1
    assert any(item["service"] == "AI Mastery Course" for item in report["service_distribution"])

    csv_report = analytics.export_analytics_csv(report)
    assert "CODENIXIA Analytics Report" in csv_report
    assert "Lead Status Distribution" in csv_report
