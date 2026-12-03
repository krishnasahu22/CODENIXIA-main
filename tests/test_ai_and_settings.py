"""Tests for Module 3: Settings service and Gemini AI Assistant service."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from codenixia.config.settings import AppConfig
from codenixia.db.repositories import RepositoryRegistry
from codenixia.services.activity_service import ActivityService
from codenixia.services.ai_service import AIService
from codenixia.services.settings_service import SettingsService
from codenixia.services.validation import ValidationError


class _FakeModels:
    def __init__(self, reply_text: str = "CODENIXIA automates workflows.", fail: Exception | None = None) -> None:
        self.reply_text = reply_text
        self.fail = fail
        self.calls: list[dict] = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail is not None:
            raise self.fail
        return SimpleNamespace(text=self.reply_text)


class _FakeGenAIClient:
    def __init__(self, reply_text: str = "CODENIXIA automates workflows.", fail: Exception | None = None) -> None:
        self.models = _FakeModels(reply_text=reply_text, fail=fail)


def test_settings_service_defaults_and_updates(
    repos: RepositoryRegistry, test_config: AppConfig
) -> None:
    activity = ActivityService(repos.activity_logs)
    settings_svc = SettingsService(repos.app_settings, test_config, activity)

    defaults = settings_svc.get_business_settings()
    assert defaults["business_name"] == "CODENIXIA"
    assert len(defaults["services_and_courses"]) >= 5

    updated = settings_svc.update_business_settings(
        business_name="CODENIXIA Labs",
        business_tagline="Smart Automation for Modern Teams",
        support_email="support@codenixia.ai",
        services_and_courses=["AI Consulting", "Automation Bootcamp"],
        business_knowledge_context="We deliver automation training and consulting.",
        actor="admin@codenixia.ai",
    )
    assert updated["business_name"] == "CODENIXIA Labs"
    assert updated["services_and_courses"] == ["AI Consulting", "Automation Bootcamp"]

    with pytest.raises(ValidationError):
        settings_svc.update_business_settings(
            business_name="CODENIXIA",
            business_tagline="Tagline",
            support_email="",
            services_and_courses=[],
            business_knowledge_context="",
        )

    auto_prefs = settings_svc.update_automation_settings(
        automation_enabled=True,
        auto_admin_email=False,
        auto_customer_email=True,
        auto_ai_summary=True,
        actor="admin@codenixia.ai",
    )
    assert auto_prefs["auto_admin_email"] is False
    assert auto_prefs["auto_customer_email"] is True


def test_ai_service_unconfigured_handles_gracefully(
    repos: RepositoryRegistry, test_config: AppConfig
) -> None:
    activity = ActivityService(repos.activity_logs)
    settings_svc = SettingsService(repos.app_settings, test_config, activity)
    ai = AIService(
        api_key="",
        model_name="gemini-2.5-flash",
        conversations=repos.conversations,
        settings_service=settings_svc,
        activity=activity,
    )

    assert ai.is_configured is False
    res, history = ai.ask_assistant("sess-1", "user-1", "What courses do you have?")
    assert res.ok is False
    assert "GEMINI_API_KEY" in res.error
    assert history == []

    summary_res = ai.summarize_lead({"name": "Priya", "service_interest": "AI Course"})
    assert summary_res.ok is False
    assert ai.count_conversations() == 0


def test_ai_service_chat_history_summary_and_error_handling(
    repos: RepositoryRegistry, test_config: AppConfig
) -> None:
    activity = ActivityService(repos.activity_logs)
    settings_svc = SettingsService(repos.app_settings, test_config, activity)
    fake_client = _FakeGenAIClient(
        reply_text="CODENIXIA offers AI Mastery Course and Workflow Automation."
    )
    ai = AIService(
        api_key="test-key",
        model_name="gemini-2.5-flash",
        conversations=repos.conversations,
        settings_service=settings_svc,
        activity=activity,
        client=fake_client,
    )

    assert len(ai.get_suggested_questions()) >= 4
    res, messages = ai.ask_assistant(
        session_id="sess-chat",
        user_id="user-1",
        question="Tell me about your AI courses.",
        actor="admin@codenixia.ai",
    )
    assert res.ok is True
    assert "AI Mastery Course" in res.text
    assert len(messages) == 2
    assert ai.count_conversations() == 1
    assert len(ai.load_conversation("sess-chat")) == 2

    # Second turn includes prior conversation context
    res2, messages2 = ai.ask_assistant(
        session_id="sess-chat",
        user_id="user-1",
        question="Who is it for?",
        actor="admin@codenixia.ai",
    )
    assert res2.ok is True
    assert len(messages2) == 4
    assert len(fake_client.models.calls[-1]["contents"]) == 3

    summary = ai.summarize_lead(
        {
            "name": "Maya Lin",
            "company": "BrightRetail",
            "email": "maya@brightretail.com",
            "service_interest": "AI Business Automation",
            "notes": "Needs automated lead qualification.",
        }
    )
    assert summary.ok is True
    assert summary.text != ""

    assert ai.clear_conversation("sess-chat", actor="admin@codenixia.ai") is True
    assert ai.count_conversations() == 0

    # API failure handled gracefully
    failing_ai = AIService(
        api_key="test-key",
        model_name="gemini-2.5-flash",
        conversations=repos.conversations,
        settings_service=settings_svc,
        activity=activity,
        client=_FakeGenAIClient(fail=RuntimeError("Quota exceeded")),
    )
    fail_res, _ = failing_ai.ask_assistant("sess-2", "user-1", "Hello?")
    assert fail_res.ok is False
    assert "Quota exceeded" in fail_res.error
