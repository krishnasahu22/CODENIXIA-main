"""Persisted business, catalog, and automation settings service."""

from __future__ import annotations

from typing import Any

from codenixia.config.settings import AppConfig
from codenixia.db.repositories import SettingsRepository
from codenixia.services.activity_service import ActivityService
from codenixia.services.validation import (
    DEFAULT_SERVICES_AND_COURSES,
    ValidationError,
    validate_email,
    validate_optional_text,
    validate_required_text,
)

DEFAULT_BUSINESS_CONTEXT = (
    "CODENIXIA is an AI-Powered Business Automation Platform offering workflow "
    "automation, custom AI chatbot integration, CRM & lead pipeline setup, "
    "business analytics dashboards, and practical training courses including the "
    "AI Mastery Course and Business Automation Bootcamp."
)


class SettingsService:
    """Manages editable platform settings persisted in MongoDB."""

    def __init__(
        self,
        repo: SettingsRepository,
        config: AppConfig,
        activity: ActivityService | None = None,
    ) -> None:
        self.repo = repo
        self.config = config
        self.activity = activity

    def get_business_settings(self) -> dict[str, Any]:
        """Return business identity, services/courses catalog, and AI context."""
        services = self.repo.get_setting(
            "services_and_courses", list(DEFAULT_SERVICES_AND_COURSES)
        )
        if not isinstance(services, list) or not services:
            services = list(DEFAULT_SERVICES_AND_COURSES)

        return {
            "business_name": self.repo.get_setting(
                "business_name", self.config.app_name
            ),
            "business_tagline": self.repo.get_setting(
                "business_tagline", self.config.app_tagline
            ),
            "support_email": self.repo.get_setting(
                "support_email",
                self.config.admin_notification_email or self.config.smtp_from_email,
            ),
            "services_and_courses": [str(s).strip() for s in services if str(s).strip()],
            "business_knowledge_context": self.repo.get_setting(
                "business_knowledge_context", DEFAULT_BUSINESS_CONTEXT
            ),
        }

    def get_services_list(self) -> list[str]:
        """Return active services and courses for dropdowns and AI grounding."""
        return self.get_business_settings()["services_and_courses"]

    def update_business_settings(
        self,
        business_name: str,
        business_tagline: str,
        support_email: str,
        services_and_courses: list[str],
        business_knowledge_context: str,
        actor: str = "Admin",
    ) -> dict[str, Any]:
        """Validate and persist updated business settings."""
        clean_name = validate_required_text(business_name, "Business name", 2, 120)
        clean_tagline = validate_required_text(
            business_tagline, "Business tagline", 2, 200
        )
        clean_email = (
            validate_email(support_email, "Support email")
            if (support_email or "").strip()
            else ""
        )
        clean_services = [
            s.strip() for s in services_and_courses if s and s.strip()
        ]
        if not clean_services:
            raise ValidationError(
                "Please include at least one service or course offering."
            )
        clean_context = validate_optional_text(
            business_knowledge_context, "Business knowledge context", 4000
        )

        self.repo.set_setting("business_name", clean_name)
        self.repo.set_setting("business_tagline", clean_tagline)
        self.repo.set_setting("support_email", clean_email)
        self.repo.set_setting("services_and_courses", clean_services)
        self.repo.set_setting("business_knowledge_context", clean_context)

        if self.activity:
            self.activity.log(
                category="Settings",
                action="Business Settings Updated",
                details=f"Updated business profile and {len(clean_services)} service/course items.",
                actor=actor,
                status="Success",
            )
        return self.get_business_settings()

    def get_automation_settings(self) -> dict[str, bool]:
        """Return automation feature toggles."""
        return {
            "automation_enabled": bool(
                self.repo.get_setting("automation_enabled", True)
            ),
            "auto_admin_email": bool(self.repo.get_setting("auto_admin_email", True)),
            "auto_customer_email": bool(
                self.repo.get_setting("auto_customer_email", True)
            ),
            "auto_ai_summary": bool(self.repo.get_setting("auto_ai_summary", True)),
        }

    def update_automation_settings(
        self,
        automation_enabled: bool,
        auto_admin_email: bool,
        auto_customer_email: bool,
        auto_ai_summary: bool,
        actor: str = "Admin",
    ) -> dict[str, bool]:
        """Persist automation workflow toggles."""
        self.repo.set_setting("automation_enabled", bool(automation_enabled))
        self.repo.set_setting("auto_admin_email", bool(auto_admin_email))
        self.repo.set_setting("auto_customer_email", bool(auto_customer_email))
        self.repo.set_setting("auto_ai_summary", bool(auto_ai_summary))

        if self.activity:
            self.activity.log(
                category="Settings",
                action="Automation Preferences Updated",
                details=(
                    f"Automation={'On' if automation_enabled else 'Off'}, "
                    f"AdminEmail={'On' if auto_admin_email else 'Off'}, "
                    f"CustomerEmail={'On' if auto_customer_email else 'Off'}, "
                    f"AISummary={'On' if auto_ai_summary else 'Off'}."
                ),
                actor=actor,
                status="Success",
            )
        return self.get_automation_settings()
