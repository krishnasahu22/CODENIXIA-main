"""Secure authentication, registration, RBAC, and DB-backed session service."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Any

from pymongo.errors import DuplicateKeyError

from codenixia.db.repositories import SessionRepository, UserRepository, utc_now
from codenixia.services.activity_service import ActivityService
from codenixia.services.validation import (
    USER_ROLES,
    ValidationError,
    validate_choice,
    validate_email,
    validate_password_strength,
    validate_phone,
    validate_required_text,
    validate_username,
)

_PBKDF2_ITERATIONS = 600_000


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt.hex()}${derived.hex()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        algorithm, iter_str, salt_hex, hash_hex = encoded_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, TypeError):
        return False

    candidate = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(candidate, expected)


def hash_session_token(token: str, secret_key: str) -> str:
    """Hash a session token with HMAC-SHA256 before storing or querying in MongoDB."""
    return hmac.new(
        secret_key.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def sanitize_user(user_doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """Strip sensitive authentication fields from a user record."""
    if user_doc is None:
        return None
    sanitized = dict(user_doc)
    sanitized.pop("password_hash", None)
    return sanitized


class AuthError(ValueError):
    """Raised when authentication or authorization fails."""


class AuthService:
    """Handles registration, login, logout, RBAC user management, and sessions."""

    def __init__(
        self,
        users: UserRepository,
        sessions: SessionRepository,
        secret_key: str,
        activity: ActivityService | None = None,
        session_ttl_hours: int = 24,
    ) -> None:
        self.users = users
        self.sessions = sessions
        self.secret_key = secret_key
        self.activity = activity
        self.session_ttl_hours = session_ttl_hours

    def needs_initial_setup(self) -> bool:
        """Return True when no active admin account exists yet."""
        return self.users.count_admins() == 0

    def register_user(
        self,
        full_name: str,
        username: str,
        email: str,
        password: str,
        role: str = "user",
        phone: str = "",
        confirm_password: str | None = None,
    ) -> dict[str, Any]:
        """Create a new user account with validated inputs and hashed password."""
        clean_name = validate_required_text(full_name, "Full name", 2, 120)
        clean_email = validate_email(email)
        clean_username = validate_username(username)
        clean_phone = validate_phone(phone, required=False, field_name="Phone number")
        clean_password = validate_password_strength(password)
        if confirm_password is not None and clean_password != confirm_password:
            raise ValidationError("Password and Confirm Password do not match.")

        normalized_role = (role or "user").strip().lower()
        if normalized_role == "member":
            normalized_role = "user"
        clean_role = normalized_role if normalized_role in USER_ROLES else "user"

        if self.users.get_by_email(clean_email) is not None:
            raise ValidationError("An account with this email already exists.")
        if self.users.get_by_username(clean_username) is not None:
            raise ValidationError("This username is already taken.")

        try:
            user = self.users.create(
                {
                    "full_name": clean_name,
                    "username": clean_username,
                    "email": clean_email,
                    "phone": clean_phone,
                    "role": clean_role,
                    "is_active": True,
                    "password_hash": hash_password(clean_password),
                }
            )
        except DuplicateKeyError as exc:
            raise ValidationError(
                "A user with that email or username already exists."
            ) from exc

        if self.activity:
            self.activity.log(
                category="Auth",
                action="User Account Created",
                details=f"Registered {clean_role} account for {clean_email}.",
                actor=clean_email,
                status="Success",
            )
        safe = sanitize_user(user)
        assert safe is not None
        return safe

    def register_public_user(
        self,
        full_name: str,
        email: str,
        username: str,
        password: str,
        confirm_password: str,
        phone: str = "",
    ) -> dict[str, Any]:
        """Register a standard User account from the public Sign Up form."""
        return self.register_user(
            full_name=full_name,
            username=username,
            email=email,
            password=password,
            role="user",
            phone=phone,
            confirm_password=confirm_password,
        )

    def authenticate(
        self, identifier: str, password: str
    ) -> tuple[dict[str, Any], str]:
        """Verify email or username + password, returning (user, session_token)."""
        cleaned_id = (identifier or "").strip().lower()
        if not cleaned_id or not password:
            raise AuthError("Please enter both your email/username and password.")

        user = self.users.get_by_email(cleaned_id) or self.users.get_by_username(
            cleaned_id
        )
        if user is None or not verify_password(password, user.get("password_hash", "")):
            if self.activity:
                self.activity.log(
                    category="Auth",
                    action="Failed Sign-In Attempt",
                    details=f"Invalid credentials provided for '{cleaned_id}'.",
                    actor=cleaned_id,
                    status="Warning",
                )
            raise AuthError("Invalid email/username or password.")

        if not user.get("is_active", True):
            if self.activity:
                self.activity.log(
                    category="Auth",
                    action="Deactivated Account Sign-In Blocked",
                    details=f"Blocked sign-in for deactivated account '{user['email']}'.",
                    actor=user["email"],
                    status="Warning",
                )
            raise AuthError(
                "This account has been deactivated. Contact an administrator."
            )

        self.sessions.delete_expired()
        raw_token = secrets.token_urlsafe(32)
        expires_at = utc_now() + timedelta(hours=self.session_ttl_hours)
        self.sessions.create(
            {
                "token_hash": hash_session_token(raw_token, self.secret_key),
                "user_id": user["id"],
                "expires_at": expires_at,
            }
        )
        self.users.update_by_id(user["id"], {"last_login_at": utc_now()})

        if self.activity:
            self.activity.log(
                category="Auth",
                action="User Signed In",
                details=f"{user['full_name']} signed in to CODENIXIA.",
                actor=user["email"],
                status="Success",
            )

        safe = sanitize_user(user)
        assert safe is not None
        return safe, raw_token

    def validate_session(self, raw_token: str | None) -> dict[str, Any] | None:
        """Validate a raw session token against MongoDB and return sanitized user."""
        if not raw_token:
            return None
        token_hash = hash_session_token(raw_token, self.secret_key)
        session_doc = self.sessions.get_by_token_hash(token_hash)
        if session_doc is None:
            return None

        expires_at = session_doc.get("expires_at")
        if expires_at is None or expires_at <= utc_now():
            self.sessions.delete_by_token_hash(token_hash)
            return None

        user = self.users.get_by_id(session_doc["user_id"])
        if user is None or not user.get("is_active", True):
            self.sessions.delete_by_token_hash(token_hash)
            return None

        return sanitize_user(user)

    def logout(self, raw_token: str | None, actor: str = "User") -> bool:
        """Revoke an active session token."""
        if not raw_token:
            return False
        token_hash = hash_session_token(raw_token, self.secret_key)
        revoked = self.sessions.delete_by_token_hash(token_hash)
        if revoked and self.activity:
            self.activity.log(
                category="Auth",
                action="User Signed Out",
                details=f"Session ended for {actor}.",
                actor=actor,
                status="Info",
            )
        return revoked

    def change_password(
        self,
        user_id: str,
        current_password: str,
        new_password: str,
    ) -> None:
        """Change a user's password after verifying current credentials."""
        user = self.users.get_by_id(user_id)
        if user is None:
            raise AuthError("User account not found.")
        if not verify_password(current_password, user.get("password_hash", "")):
            raise AuthError("Current password is incorrect.")
        validated_new = validate_password_strength(new_password)
        if current_password == validated_new:
            raise ValidationError(
                "New password must be different from your current password."
            )

        self.users.update_by_id(
            user_id, {"password_hash": hash_password(validated_new)}
        )
        self.sessions.delete_for_user(user_id)
        if self.activity:
            self.activity.log(
                category="Auth",
                action="Password Changed",
                details=f"Password updated for {user['email']}.",
                actor=user["email"],
                status="Success",
            )

    @staticmethod
    def _require_admin(actor_user: dict[str, Any] | None) -> dict[str, Any]:
        """Enforce administrator role before user management operations."""
        if not actor_user or actor_user.get("role") != "admin":
            raise AuthError("Administrator permissions are required for this action.")
        return actor_user

    def list_users(
        self,
        actor_user: dict[str, Any] | None,
        search_term: str = "",
        role: str = "All",
        status: str = "All",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """List sanitized user accounts for authorized administrators."""
        self._require_admin(actor_user)
        raw_users = self.users.search_users(
            search_term=search_term, role=role, status=status, limit=limit
        )
        return [
            safe
            for u in raw_users
            if (safe := sanitize_user(u)) is not None
        ]

    def set_user_active_status(
        self,
        actor_user: dict[str, Any] | None,
        target_user_id: str,
        is_active: bool,
    ) -> dict[str, Any]:
        """Activate or deactivate a user account with admin and safety checks."""
        admin = self._require_admin(actor_user)
        target = self.users.get_by_id(target_user_id)
        if target is None:
            raise AuthError("Selected user account could not be found.")
        if not is_active and target["id"] == admin.get("id"):
            raise ValidationError(
                "You cannot deactivate your own administrator account."
            )
        if (
            not is_active
            and target.get("role") == "admin"
            and target.get("is_active", True)
            and self.users.count_admins() <= 1
        ):
            raise ValidationError("Cannot deactivate the last active administrator.")

        updated = self.users.update_by_id(
            target["id"], {"is_active": bool(is_active)}
        )
        if not is_active:
            self.sessions.delete_for_user(target["id"])

        if self.activity:
            action = "User Activated" if is_active else "User Deactivated"
            self.activity.log(
                category="Auth",
                action=action,
                details=f"{action} account '{target['email']}'.",
                actor=admin.get("email", "Admin"),
                status="Success" if is_active else "Warning",
            )
        safe = sanitize_user(updated)
        assert safe is not None
        return safe

    def assign_user_role(
        self,
        actor_user: dict[str, Any] | None,
        target_user_id: str,
        new_role: str,
    ) -> dict[str, Any]:
        """Assign an authorized role ('user' or 'admin') to a user account."""
        admin = self._require_admin(actor_user)
        clean_role = validate_choice(
            (new_role or "").strip().lower(), USER_ROLES, "User role"
        )
        target = self.users.get_by_id(target_user_id)
        if target is None:
            raise AuthError("Selected user account could not be found.")
        if clean_role != "admin" and target["id"] == admin.get("id"):
            raise ValidationError(
                "You cannot remove administrator access from your own account."
            )
        if (
            target.get("role") == "admin"
            and target.get("is_active", True)
            and clean_role != "admin"
            and self.users.count_admins() <= 1
        ):
            raise ValidationError("Cannot demote the last active administrator.")

        updated = self.users.update_by_id(target["id"], {"role": clean_role})
        if self.activity:
            self.activity.log(
                category="Auth",
                action="User Role Updated",
                details=(
                    f"Changed role for '{target['email']}' "
                    f"from '{target.get('role', 'user')}' to '{clean_role}'."
                ),
                actor=admin.get("email", "Admin"),
                status="Success",
            )
        safe = sanitize_user(updated)
        assert safe is not None
        return safe

    def delete_user(
        self,
        actor_user: dict[str, Any] | None,
        target_user_id: str,
    ) -> bool:
        """Delete a user account after enforcing admin and self-protection rules."""
        admin = self._require_admin(actor_user)
        target = self.users.get_by_id(target_user_id)
        if target is None:
            return False
        if target["id"] == admin.get("id"):
            raise ValidationError("You cannot delete your own active account.")
        if (
            target.get("role") == "admin"
            and target.get("is_active", True)
            and self.users.count_admins() <= 1
        ):
            raise ValidationError("Cannot delete the last active administrator.")

        self.sessions.delete_for_user(target["id"])
        deleted = self.users.delete_by_id(target["id"])
        if deleted and self.activity:
            self.activity.log(
                category="Auth",
                action="User Account Deleted",
                details=f"Deleted user account '{target['email']}'.",
                actor=admin.get("email", "Admin"),
                status="Warning",
            )
        return deleted
