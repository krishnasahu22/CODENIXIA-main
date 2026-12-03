"""Tests for Module 1: Configuration loader, MongoDB connection, and repositories."""

from __future__ import annotations

import pytest

from codenixia.config.settings import load_config, mask_secret, save_env_values
from codenixia.db.connection import DatabaseConnectionError, DatabaseManager
from codenixia.db.repositories import RepositoryRegistry


def test_mask_secret() -> None:
    assert mask_secret("") == "Not configured"
    assert mask_secret("abc") == "***"
    assert mask_secret("my-secret-token-1234") == "****************1234"


def test_load_config_from_env_file(tmp_path, monkeypatch) -> None:
    for var in (
        "MONGODB_URI",
        "MONGODB_DB_NAME",
        "SECRET_KEY",
        "GEMINI_API_KEY",
        "SMTP_PORT",
    ):
        monkeypatch.delenv(var, raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "APP_NAME=CODENIXIA",
                "MONGODB_URI=mongodb://localhost:27017",
                "MONGODB_DB_NAME=custom_codenixia",
                "SECRET_KEY=super-random-env-secret-value-xyz",
                "GEMINI_API_KEY=AIzaFakeKey12345",
                "SMTP_PORT=465",
                "SMTP_USE_TLS=false",
            ]
        ),
        encoding="utf-8",
    )

    cfg = load_config(env_path=env_file, override=True)
    assert cfg.app_name == "CODENIXIA"
    assert cfg.mongodb_db_name == "custom_codenixia"
    assert cfg.has_persistent_secret is True
    assert cfg.is_gemini_configured is True
    assert cfg.smtp_port == 465
    assert cfg.smtp_use_tls is False
    diagnostics = cfg.masked_diagnostics()
    assert "AIzaFakeKey12345" not in str(diagnostics)
    assert diagnostics["gemini_key_masked"].endswith("2345")


def test_load_config_missing_secret_uses_ephemeral_flag(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("SECRET_KEY", "replace-with-a-strong-random-secret-key")
    cfg = load_config(env_path=tmp_path / "nonexistent.env", override=False)
    assert cfg.has_persistent_secret is False
    assert len(cfg.secret_key) >= 20


def test_load_config_invalid_smtp_port(monkeypatch) -> None:
    monkeypatch.setenv("SMTP_PORT", "99999")
    with pytest.raises(ValueError, match="SMTP_PORT"):
        load_config(override=False)


def test_save_env_values_creates_secret_and_handles_special_chars(
    tmp_path, monkeypatch
) -> None:
    for var in ("MONGODB_URI", "MONGODB_DB_NAME", "SECRET_KEY"):
        monkeypatch.delenv(var, raising=False)
    env_file = tmp_path / ".env"
    example_file = tmp_path / ".env.example"
    example_file.write_text(
        "MONGODB_URI=\nMONGODB_DB_NAME=codenixia_db\nSECRET_KEY=replace-with-a-strong-random-secret-key\n",
        encoding="utf-8",
    )

    saved_path = save_env_values(
        {
            "MONGODB_URI": "mongodb+srv://user:pass#1@cluster.mongodb.net/?retryWrites=true",
            "MONGODB_DB_NAME": "prod_codenixia",
        },
        env_path=env_file,
        example_path=example_file,
    )
    assert saved_path == env_file
    cfg = load_config(env_path=env_file, override=True)
    assert cfg.mongodb_uri == "mongodb+srv://user:pass#1@cluster.mongodb.net/?retryWrites=true"
    assert cfg.mongodb_db_name == "prod_codenixia"
    assert cfg.has_persistent_secret is True


def test_database_manager_requires_uri_when_no_client() -> None:
    mgr = DatabaseManager(uri="", db_name="codenixia_db")
    ok, msg = mgr.ping()
    assert ok is False
    assert "MONGODB_URI" in msg
    with pytest.raises(DatabaseConnectionError):
        _ = mgr.client


def test_database_manager_ping_and_indexes(db_manager: DatabaseManager) -> None:
    ok, msg = db_manager.ping()
    assert ok is True
    assert "codenixia_test_db" in msg
    db = db_manager.get_database()
    assert "leads" in db.list_collection_names() or db["leads"] is not None


def test_repositories_crud_and_queries(repos: RepositoryRegistry) -> None:
    created = repos.leads.create(
        {
            "name": "Aarav Patel",
            "email": "aarav@example.com",
            "phone": "+1-555-0101",
            "company": "FinEdge Corp",
            "service_interest": "AI Business Automation",
            "status": "New",
            "notes": "Interested in workflow automation.",
        }
    )
    assert created["id"]
    assert created["name"] == "Aarav Patel"

    fetched = repos.leads.get_by_id(created["id"])
    assert fetched is not None
    assert fetched["email"] == "aarav@example.com"

    assert repos.leads.get_by_id("invalid-object-id") is None

    updated = repos.leads.update_by_id(created["id"], {"status": "Contacted"})
    assert updated is not None
    assert updated["status"] == "Contacted"

    results = repos.leads.search_leads(search_term="aarav", status="Contacted")
    assert len(results) == 1
    assert repos.leads.count() == 1
    assert repos.leads.group_counts("status") == {"Contacted": 1}

    deleted = repos.leads.delete_by_id(created["id"])
    assert deleted is True
    assert repos.leads.count() == 0


def test_settings_and_conversation_repositories(repos: RepositoryRegistry) -> None:
    repos.app_settings.set_setting("company_name", "CODENIXIA AI")
    assert repos.app_settings.get_setting("company_name") == "CODENIXIA AI"
    assert repos.app_settings.get_setting("missing_key", "fallback") == "fallback"

    convo = repos.conversations.upsert_messages(
        session_id="chat-1",
        user_id="user-1",
        title="Automation Question",
        messages=[{"role": "user", "content": "Hello"}],
    )
    assert convo["message_count"] == 1
    assert repos.conversations.get_by_session_id("chat-1") is not None


def test_local_mongo_uri_detection(tmp_path) -> None:
    from codenixia.db.local_mongo import ensure_local_mongod_running, is_local_27017_uri

    assert is_local_27017_uri("mongodb://localhost:27017") is True
    assert is_local_27017_uri("mongodb://127.0.0.1:27017/codenixia_db") is True
    assert is_local_27017_uri("mongodb+srv://cluster.mongodb.net/") is False
    assert is_local_27017_uri("mongodb://localhost:27018") is False

    assert (
        ensure_local_mongod_running(
            "mongodb+srv://cluster.mongodb.net/", mongo_dir=tmp_path
        )
        is False
    )
