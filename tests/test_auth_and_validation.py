"""Tests for Module 2: Input validation, activity logging, and secure auth."""

from __future__ import annotations

from datetime import timedelta

import pytest

from codenixia.config.settings import AppConfig
from codenixia.db.repositories import RepositoryRegistry, utc_now
from codenixia.services.activity_service import ActivityService
from codenixia.services.auth_service import (
    AuthError,
    AuthService,
    hash_password,
    verify_password,
)
from codenixia.services.validation import (
    ValidationError,
    sanitize_csv_cell,
    validate_choice,
    validate_email,
    validate_password_strength,
    validate_phone,
    validate_required_text,
)


def test_validation_helpers() -> None:
    assert validate_required_text("  CODENIXIA  ", "Name") == "CODENIXIA"
    assert validate_email("  User@Example.COM ") == "user@example.com"
    assert validate_phone("+1 (555) 234-5678") == "+1 (555) 234-5678"
    assert validate_phone("", required=False) == ""
    assert validate_choice("New", ["New", "Converted"], "Status") == "New"
    assert sanitize_csv_cell("=CMD()") == "'=CMD()"
    assert sanitize_csv_cell("Safe Text") == "Safe Text"

    with pytest.raises(ValidationError):
        validate_email("not-an-email")
    with pytest.raises(ValidationError):
        validate_phone("123", required=True)
    with pytest.raises(ValidationError):
        validate_password_strength("weak")
    with pytest.raises(ValidationError):
        validate_choice("Unknown", ["New", "Converted"], "Status")


def test_password_hashing_and_verification() -> None:
    encoded = hash_password("StrongPass123")
    assert encoded.startswith("pbkdf2_sha256$")
    assert verify_password("StrongPass123", encoded) is True
    assert verify_password("WrongPass123", encoded) is False
    assert verify_password("StrongPass123", "malformed-hash") is False


def test_auth_lifecycle_setup_login_session_and_password_change(
    repos: RepositoryRegistry, test_config: AppConfig
) -> None:
    activity = ActivityService(repos.activity_logs)
    auth = AuthService(
        users=repos.users,
        sessions=repos.sessions,
        secret_key=test_config.secret_key,
        activity=activity,
    )

    assert auth.needs_initial_setup() is True

    user = auth.register_user(
        full_name="Krish Admin",
        username="krish_admin",
        email="krish@codenixia.ai",
        password="AdminPassword1",
        role="admin",
    )
    assert user["email"] == "krish@codenixia.ai"
    assert "password_hash" not in user
    assert auth.needs_initial_setup() is False

    # Duplicate email rejected
    with pytest.raises(ValidationError, match="email"):
        auth.register_user(
            full_name="Other",
            username="other_user",
            email="krish@codenixia.ai",
            password="AdminPassword1",
        )

    # Wrong password raises AuthError and logs warning
    with pytest.raises(AuthError):
        auth.authenticate("krish@codenixia.ai", "WrongPass99")

    # Successful login via username
    logged_in_user, token = auth.authenticate("krish_admin", "AdminPassword1")
    assert logged_in_user["id"] == user["id"]
    assert auth.validate_session(token) is not None
    assert auth.validate_session("invalid-token") is None

    # Change password invalidates existing sessions
    auth.change_password(user["id"], "AdminPassword1", "NewStrongPass2")
    assert auth.validate_session(token) is None

    _, new_token = auth.authenticate("krish@codenixia.ai", "NewStrongPass2")
    assert auth.validate_session(new_token) is not None
    assert auth.logout(new_token, actor="krish@codenixia.ai") is True
    assert auth.validate_session(new_token) is None

    # Activity logs captured auth trail
    logs = activity.list_activities(category="Auth")
    assert len(logs) >= 4


def test_expired_session_rejected(
    repos: RepositoryRegistry, test_config: AppConfig
) -> None:
    auth = AuthService(
        users=repos.users,
        sessions=repos.sessions,
        secret_key=test_config.secret_key,
    )
    user = auth.register_user(
        full_name="Test Admin",
        username="testadmin",
        email="admin@example.com",
        password="Password123",
    )
    _, token = auth.authenticate("admin@example.com", "Password123")
    # Force session expiration in DB
    repos.sessions.collection.update_many(
        {"user_id": user["id"]},
        {"$set": {"expires_at": utc_now() - timedelta(minutes=5)}},
    )
    assert auth.validate_session(token) is None


def test_public_signup_validation_and_rbac_management(
    repos: RepositoryRegistry, test_config: AppConfig
) -> None:
    activity = ActivityService(repos.activity_logs)
    auth = AuthService(
        users=repos.users,
        sessions=repos.sessions,
        secret_key=test_config.secret_key,
        activity=activity,
    )

    admin = auth.register_user(
        full_name="Root Admin",
        username="rootadmin",
        email="root@codenixia.ai",
        password="AdminPassword1",
        role="admin",
    )

    # Validation checks for Sign Up
    with pytest.raises(ValidationError, match="valid email"):
        auth.register_public_user(
            full_name="Bad Email",
            email="invalid-email",
            username="validuser1",
            password="UserPass123",
            confirm_password="UserPass123",
        )

    with pytest.raises(ValidationError, match="Password"):
        auth.register_public_user(
            full_name="Weak Pass",
            email="weak@example.com",
            username="validuser2",
            password="weak",
            confirm_password="weak",
        )

    with pytest.raises(ValidationError, match="do not match"):
        auth.register_public_user(
            full_name="Mismatch User",
            email="mismatch@example.com",
            username="validuser3",
            password="UserPass123",
            confirm_password="UserPass999",
        )

    # Successful public registration defaults to role='user'
    std_user = auth.register_public_user(
        full_name="Priya Nair",
        email="Priya@Example.com",
        username="Priya_Nair",
        phone="+91 98765 43210",
        password="UserPass123",
        confirm_password="UserPass123",
    )
    assert std_user["role"] == "user"
    assert std_user["email"] == "priya@example.com"
    assert std_user["username"] == "priya_nair"
    assert std_user["is_active"] is True
    assert std_user["created_at"] is not None
    assert "password_hash" not in std_user

    # Duplicate email and duplicate username rejected
    with pytest.raises(ValidationError, match="email already exists"):
        auth.register_public_user(
            full_name="Dup Email",
            email="priya@example.com",
            username="another_name",
            password="UserPass123",
            confirm_password="UserPass123",
        )

    with pytest.raises(ValidationError, match="username is already taken"):
        auth.register_public_user(
            full_name="Dup Username",
            email="other@example.com",
            username="priya_nair",
            password="UserPass123",
            confirm_password="UserPass123",
        )

    # Login succeeds via email or username; wrong password rejected
    signed_user, user_token = auth.authenticate("priya_nair", "UserPass123")
    assert signed_user["id"] == std_user["id"]
    with pytest.raises(AuthError):
        auth.authenticate("priya@example.com", "WrongPass123")

    # Standard user cannot call admin user-management actions
    with pytest.raises(AuthError, match="Administrator"):
        auth.list_users(std_user)
    with pytest.raises(AuthError, match="Administrator"):
        auth.assign_user_role(std_user, admin["id"], "user")
    with pytest.raises(AuthError, match="Administrator"):
        auth.set_user_active_status(std_user, admin["id"], False)
    with pytest.raises(AuthError, match="Administrator"):
        auth.delete_user(std_user, admin["id"])

    # Admin can search, deactivate (revokes active sessions & blocks login), activate, assign role, delete
    found = auth.list_users(admin, search_term="priya")
    assert len(found) == 1

    auth.set_user_active_status(admin, std_user["id"], False)
    assert auth.validate_session(user_token) is None
    with pytest.raises(AuthError, match="deactivated"):
        auth.authenticate("priya@example.com", "UserPass123")

    auth.set_user_active_status(admin, std_user["id"], True)
    promoted = auth.assign_user_role(admin, std_user["id"], "admin")
    assert promoted["role"] == "admin"

    # Admin self-protection checks
    with pytest.raises(ValidationError):
        auth.set_user_active_status(admin, admin["id"], False)
    with pytest.raises(ValidationError):
        auth.delete_user(admin, admin["id"])

    # Delete registered user cleanly
    assert auth.delete_user(admin, std_user["id"]) is True
    assert auth.list_users(admin, search_term="priya") == []
