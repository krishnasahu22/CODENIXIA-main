"""Centralized input validation and sanitization helpers."""

from __future__ import annotations

import re
from typing import Iterable

LEAD_STATUSES: tuple[str, ...] = (
    "New",
    "Contacted",
    "Qualified",
    "Proposal Sent",
    "Converted",
    "Lost",
)

CUSTOMER_STATUSES: tuple[str, ...] = (
    "Active",
    "Onboarding",
    "Paused",
    "Completed",
)

DEFAULT_SERVICES_AND_COURSES: tuple[str, ...] = (
    "AI Business Automation",
    "AI Chatbot Integration",
    "CRM & Lead Workflow Setup",
    "Data Analytics & Reporting",
    "AI Mastery Course",
    "Business Automation Bootcamp",
    "Enterprise AI Consulting",
)

LEAD_SOURCES: tuple[str, ...] = (
    "Lead Capture Form",
    "Manual Entry",
    "AI Assistant",
    "Website Inquiry",
    "Referral",
    "Partner Campaign",
)

USER_ROLES: tuple[str, ...] = ("user", "admin")

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
_PHONE_ALLOWED_RE = re.compile(r"^[0-9+\-\s().]{7,24}$")


class ValidationError(ValueError):
    """Raised when user-supplied input fails validation."""


def validate_required_text(
    value: str | None,
    field_name: str,
    min_len: int = 2,
    max_len: int = 200,
) -> str:
    """Validate and trim a required text string."""
    cleaned = (value or "").strip()
    if len(cleaned) < min_len:
        raise ValidationError(
            f"{field_name} must be at least {min_len} characters long."
        )
    if len(cleaned) > max_len:
        raise ValidationError(
            f"{field_name} must be {max_len} characters or fewer."
        )
    return cleaned


def validate_optional_text(
    value: str | None,
    field_name: str,
    max_len: int = 2000,
) -> str:
    """Validate and trim an optional text string."""
    cleaned = (value or "").strip()
    if len(cleaned) > max_len:
        raise ValidationError(
            f"{field_name} must be {max_len} characters or fewer."
        )
    return cleaned


def validate_email(email: str | None, field_name: str = "Email") -> str:
    """Validate and normalize an email address."""
    cleaned = (email or "").strip().lower()
    if not cleaned:
        raise ValidationError(f"{field_name} is required.")
    if len(cleaned) > 254 or not _EMAIL_RE.match(cleaned):
        raise ValidationError(f"Please enter a valid {field_name.lower()} address.")
    return cleaned


def validate_username(username: str | None) -> str:
    """Validate and normalize a username."""
    cleaned = (username or "").strip().lower()
    if not _USERNAME_RE.match(cleaned):
        raise ValidationError(
            "Username must be 3–32 characters and use only letters, numbers, '.', '_', or '-'."
        )
    return cleaned


def validate_phone(
    phone: str | None, required: bool = False, field_name: str = "Phone"
) -> str:
    """Validate a phone number string if provided or required."""
    cleaned = (phone or "").strip()
    if not cleaned:
        if required:
            raise ValidationError(f"{field_name} is required.")
        return ""
    if not _PHONE_ALLOWED_RE.match(cleaned):
        raise ValidationError(
            f"{field_name} may contain only digits, spaces, '+', '-', '(', and ')'."
        )
    digits = [ch for ch in cleaned if ch.isdigit()]
    if not 7 <= len(digits) <= 15:
        raise ValidationError(f"{field_name} must contain between 7 and 15 digits.")
    return cleaned


def validate_password_strength(password: str | None) -> str:
    """Validate password complexity requirements."""
    raw = password or ""
    if len(raw) < 8:
        raise ValidationError("Password must be at least 8 characters long.")
    if not any(ch.isupper() for ch in raw):
        raise ValidationError("Password must include at least one uppercase letter.")
    if not any(ch.islower() for ch in raw):
        raise ValidationError("Password must include at least one lowercase letter.")
    if not any(ch.isdigit() for ch in raw):
        raise ValidationError("Password must include at least one number.")
    return raw


def validate_choice(
    value: str | None, allowed: Iterable[str], field_name: str
) -> str:
    """Ensure value belongs to an allowed set of options."""
    allowed_list = list(allowed)
    cleaned = (value or "").strip()
    if cleaned not in allowed_list:
        raise ValidationError(
            f"Invalid {field_name}: '{cleaned}'. Allowed values: {', '.join(allowed_list)}."
        )
    return cleaned


def sanitize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula prefixes when exporting CSV cells."""
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text
