"""Shared pytest fixtures for CODENIXIA tests using mongomock."""

from __future__ import annotations

import mongomock
import pytest

from codenixia.config.settings import AppConfig
from codenixia.db.connection import DatabaseManager
from codenixia.db.repositories import RepositoryRegistry


@pytest.fixture
def test_config() -> AppConfig:
    """Provide an isolated test AppConfig without external network secrets."""
    return AppConfig(
        app_name="CODENIXIA",
        app_full_name="CODENIXIA – AI-Powered Business Automation Platform",
        app_tagline="Intelligent Business. Automated Operations.",
        app_env="testing",
        mongodb_uri="mongodb://localhost:27017",
        mongodb_db_name="codenixia_test_db",
        secret_key="test-only-signing-key-not-for-production",
        has_persistent_secret=True,
        gemini_api_key="",
        gemini_model="gemini-2.5-flash",
        smtp_host="",
        smtp_port=587,
        smtp_username="",
        smtp_password="",
        smtp_use_tls=True,
        smtp_from_email="noreply@codenixia.test",
        smtp_from_name="CODENIXIA Automation",
        admin_notification_email="admin@codenixia.test",
    )


@pytest.fixture
def mock_mongo_client() -> mongomock.MongoClient:
    """Create a fresh in-memory mongomock client per test."""
    return mongomock.MongoClient(tz_aware=True)


@pytest.fixture
def db_manager(
    mock_mongo_client: mongomock.MongoClient, test_config: AppConfig
) -> DatabaseManager:
    """Create a DatabaseManager backed by mongomock with indexes initialized."""
    manager = DatabaseManager(
        uri=test_config.mongodb_uri,
        db_name=test_config.mongodb_db_name,
        client=mock_mongo_client,
    )
    manager.ensure_indexes()
    return manager


@pytest.fixture
def repos(db_manager: DatabaseManager) -> RepositoryRegistry:
    """Provide a RepositoryRegistry connected to the test database."""
    return RepositoryRegistry(db_manager.get_database())
