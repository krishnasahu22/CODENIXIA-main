"""Dependency-injection service container for CODENIXIA."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from codenixia.config.settings import AppConfig, load_config
from codenixia.db.connection import DatabaseManager
from codenixia.db.repositories import RepositoryRegistry
from codenixia.services.activity_service import ActivityService
from codenixia.services.ai_service import AIService
from codenixia.services.analytics_service import AnalyticsService
from codenixia.services.auth_service import AuthService
from codenixia.services.automation_service import AutomationService
from codenixia.services.customer_service import CustomerService
from codenixia.services.email_service import EmailService
from codenixia.services.lead_service import LeadService
from codenixia.services.settings_service import SettingsService


@dataclass
class ServiceContainer:
    """Bundles initialized configuration, database manager, repos, and services."""

    config: AppConfig
    db_manager: DatabaseManager
    repos: RepositoryRegistry
    activity: ActivityService
    auth: AuthService
    settings: SettingsService
    ai: AIService
    email: EmailService
    customers: CustomerService
    leads: LeadService
    automation: AutomationService
    analytics: AnalyticsService


def build_container(
    config: AppConfig | None = None,
    mongo_client: Any | None = None,
    genai_client: Any | None = None,
    smtp_factory: Callable[..., Any] | None = None,
) -> ServiceContainer:
    """Construct all CODENIXIA services cleanly around one DatabaseManager."""
    cfg = config if config is not None else load_config()
    db_manager = DatabaseManager(
        uri=cfg.mongodb_uri,
        db_name=cfg.mongodb_db_name,
        client=mongo_client,
        backend=cfg.effective_db_backend,
        spreadsheet_id=cfg.google_sheets_spreadsheet_id,
        service_account_json=cfg.google_service_account_json,
    )
    db = db_manager.get_database()
    repos = RepositoryRegistry(db)

    activity = ActivityService(repos.activity_logs)
    auth = AuthService(
        users=repos.users,
        sessions=repos.sessions,
        secret_key=cfg.secret_key,
        activity=activity,
    )
    settings = SettingsService(
        repo=repos.app_settings,
        config=cfg,
        activity=activity,
    )
    ai = AIService(
        api_key=cfg.gemini_api_key,
        model_name=cfg.gemini_model,
        conversations=repos.conversations,
        settings_service=settings,
        activity=activity,
        client=genai_client,
    )
    email = EmailService(config=cfg, smtp_factory=smtp_factory)
    customers = CustomerService(repo=repos.customers, activity=activity)
    leads = LeadService(
        repo=repos.leads,
        customer_service=customers,
        automation_logs=repos.automation_logs,
        activity=activity,
    )
    automation = AutomationService(
        automation_logs=repos.automation_logs,
        lead_service=leads,
        ai_service=ai,
        email_service=email,
        settings_service=settings,
        activity=activity,
    )
    analytics = AnalyticsService(repos=repos)

    return ServiceContainer(
        config=cfg,
        db_manager=db_manager,
        repos=repos,
        activity=activity,
        auth=auth,
        settings=settings,
        ai=ai,
        email=email,
        customers=customers,
        leads=leads,
        automation=automation,
        analytics=analytics,
    )
