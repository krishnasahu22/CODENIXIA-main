"""Environment-driven application configuration with zero hardcoded secrets."""

from __future__ import annotations

import json
import os
import secrets
import shutil
from pathlib import Path
from typing import Any

from dotenv import load_dotenv, set_key
from pydantic import BaseModel, Field, field_validator

from codenixia.db.gsheets_backend import extract_spreadsheet_id

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"
DEFAULT_ENV_EXAMPLE_PATH = PROJECT_ROOT / ".env.example"

_PLACEHOLDER_SECRETS = {
    "",
    "replace-with-a-strong-random-secret-key",
    "changeme",
    "secret",
}

_EPHEMERAL_FALLBACK_KEY = secrets.token_urlsafe(32)


def mask_secret(value: str, visible_tail: int = 4) -> str:
    """Return a masked representation of a secret for safe UI diagnostics."""
    cleaned = (value or "").strip()
    if not cleaned:
        return "Not configured"
    if len(cleaned) <= visible_tail:
        return "*" * len(cleaned)
    return ("*" * max(4, len(cleaned) - visible_tail)) + cleaned[-visible_tail:]


def _parse_bool(raw: str | bool | None, default: bool = True) -> bool:
    """Parse boolean environment values safely."""
    if isinstance(raw, bool):
        return raw
    if raw is None:
        return default
    normalized = str(raw).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


class AppConfig(BaseModel):
    """Typed, validated configuration loaded from environment variables."""

    app_name: str = Field(default="CODENIXIA")
    app_full_name: str = Field(
        default="CODENIXIA – AI-Powered Business Automation Platform"
    )
    app_tagline: str = Field(default="Intelligent Business. Automated Operations.")
    app_env: str = Field(default="development")

    db_backend: str = Field(default="auto")
    google_sheets_spreadsheet_id: str = Field(default="")
    google_service_account_json: str = Field(default="")

    mongodb_uri: str = Field(default="")
    mongodb_db_name: str = Field(default="codenixia_db")

    secret_key: str = Field(default="")
    has_persistent_secret: bool = Field(default=False)

    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-2.5-flash")

    smtp_host: str = Field(default="")
    smtp_port: int = Field(default=587)
    smtp_username: str = Field(default="")
    smtp_password: str = Field(default="")
    smtp_use_tls: bool = Field(default=True)
    smtp_from_email: str = Field(default="")
    smtp_from_name: str = Field(default="CODENIXIA Automation")
    admin_notification_email: str = Field(default="")

    @field_validator("smtp_port")
    @classmethod
    def validate_smtp_port(cls, value: int) -> int:
        if not 1 <= value <= 65535:
            raise ValueError("SMTP_PORT must be between 1 and 65535.")
        return value

    @field_validator("db_backend")
    @classmethod
    def validate_db_backend(cls, value: str) -> str:
        normalized = (value or "auto").strip().lower()
        if normalized in {"", "auto"}:
            return "auto"
        if normalized in {"gsheets", "google_sheets", "sheets"}:
            return "gsheets"
        if normalized in {"mongodb", "mongo"}:
            return "mongodb"
        raise ValueError("DB_BACKEND must be 'auto', 'gsheets', or 'mongodb'.")

    @field_validator("mongodb_db_name")
    @classmethod
    def validate_db_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("MONGODB_DB_NAME cannot be empty.")
        return cleaned

    @property
    def is_gsheets_configured(self) -> bool:
        return bool(
            extract_spreadsheet_id(self.google_sheets_spreadsheet_id)
            and self.google_service_account_json.strip()
        )

    @property
    def is_mongodb_configured(self) -> bool:
        return bool(self.mongodb_uri.strip())

    @property
    def effective_db_backend(self) -> str:
        if self.db_backend in {"gsheets", "mongodb"}:
            return self.db_backend
        if self.is_gsheets_configured:
            return "gsheets"
        if self.is_mongodb_configured:
            return "mongodb"
        return "gsheets"

    @property
    def is_gemini_configured(self) -> bool:
        return bool(self.gemini_api_key.strip())

    @property
    def is_smtp_configured(self) -> bool:
        return bool(self.smtp_host.strip() and self.smtp_from_email.strip())

    def masked_diagnostics(self) -> dict[str, Any]:
        """Return non-sensitive diagnostic status for the Settings page."""
        clean_sheet_id = extract_spreadsheet_id(self.google_sheets_spreadsheet_id)
        return {
            "app_env": self.app_env,
            "db_backend": self.effective_db_backend,
            "google_sheets_configured": self.is_gsheets_configured,
            "google_sheets_spreadsheet_id_masked": mask_secret(
                clean_sheet_id, visible_tail=8
            )
            if clean_sheet_id
            else "Not configured",
            "google_service_account_configured": bool(
                self.google_service_account_json.strip()
            ),
            "mongodb_configured": self.is_mongodb_configured,
            "mongodb_uri_masked": mask_secret(self.mongodb_uri, visible_tail=12)
            if self.is_mongodb_configured
            else "Not configured",
            "mongodb_db_name": self.mongodb_db_name,
            "persistent_secret_configured": self.has_persistent_secret,
            "gemini_configured": self.is_gemini_configured,
            "gemini_model": self.gemini_model,
            "gemini_key_masked": mask_secret(self.gemini_api_key),
            "smtp_configured": self.is_smtp_configured,
            "smtp_host": self.smtp_host or "Not configured",
            "smtp_port": self.smtp_port,
            "smtp_from_email": self.smtp_from_email or "Not configured",
            "admin_notification_email": self.admin_notification_email or "Not configured",
        }


def save_env_values(
    updates: dict[str, str],
    env_path: str | Path | None = None,
    example_path: str | Path | None = None,
) -> Path:
    """Persist configuration updates to .env and refresh process environment."""
    target = Path(env_path) if env_path is not None else DEFAULT_ENV_PATH
    example = (
        Path(example_path)
        if example_path is not None
        else DEFAULT_ENV_EXAMPLE_PATH
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        if example.exists():
            shutil.copyfile(example, target)
        else:
            target.write_text("", encoding="utf-8")

    # Ensure a persistent SECRET_KEY exists whenever .env is initialized/saved
    current_cfg = load_config(env_path=target, override=False)
    merged = dict(updates)
    if "SECRET_KEY" not in merged and not current_cfg.has_persistent_secret:
        merged["SECRET_KEY"] = secrets.token_urlsafe(48)

    for key, value in merged.items():
        clean_key = key.strip()
        if not clean_key:
            continue
        clean_val = str(value or "").strip()
        if clean_key == "GOOGLE_SERVICE_ACCOUNT_JSON" and clean_val.startswith("{"):
            try:
                clean_val = json.dumps(json.loads(clean_val), ensure_ascii=False)
            except json.JSONDecodeError:
                pass
        if clean_key == "GOOGLE_SHEETS_SPREADSHEET_ID" and clean_val:
            clean_val = extract_spreadsheet_id(clean_val)
        set_key(str(target), clean_key, clean_val, quote_mode="auto")
        os.environ[clean_key] = clean_val

    load_dotenv(dotenv_path=target, override=True)
    return target


def _load_streamlit_secrets() -> dict[str, Any]:
    """Safely read Streamlit st.secrets if a secrets.toml exists."""
    try:
        from streamlit.runtime.secrets import secrets_singleton

        if not secrets_singleton.load_if_toml_exists():
            return {}
        return secrets_singleton.to_dict()
    except Exception:
        return {}


def _resolve_secret_or_env(
    secrets_map: dict[str, Any], *keys: str, default: str = ""
) -> str:
    for key in keys:
        env_val = os.getenv(key)
        if env_val is not None and env_val.strip():
            return env_val.strip()
    for key in keys:
        sec_val = secrets_map.get(key)
        if isinstance(sec_val, str) and sec_val.strip():
            return sec_val.strip()
        if isinstance(sec_val, (int, float)) and not isinstance(sec_val, bool):
            return str(sec_val)
    return default


def _resolve_service_account_json(secrets_map: dict[str, Any]) -> str:
    raw_env = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if raw_env:
        return raw_env

    for key in ("GOOGLE_SERVICE_ACCOUNT_JSON", "gcp_service_account"):
        val = secrets_map.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, dict) and val:
            return json.dumps(val, ensure_ascii=False)

    connections = secrets_map.get("connections")
    if isinstance(connections, dict):
        gsheets_sec = connections.get("gsheets")
        if isinstance(gsheets_sec, dict) and gsheets_sec.get("private_key"):
            sa_dict = {
                k: v for k, v in gsheets_sec.items() if k != "spreadsheet"
            }
            return json.dumps(sa_dict, ensure_ascii=False)
    return ""


def load_config(env_path: str | Path | None = None, override: bool = False) -> AppConfig:
    """Load application configuration from .env, OS environment, and Streamlit secrets."""
    if env_path is not None:
        target_env = Path(env_path)
        if target_env.exists():
            load_dotenv(dotenv_path=target_env, override=override)
    elif DEFAULT_ENV_PATH.exists():
        load_dotenv(dotenv_path=DEFAULT_ENV_PATH, override=override)
    else:
        load_dotenv(override=override)

    app_env = os.getenv("APP_ENV", "development").strip() or "development"
    secrets_map: dict[str, Any] = {}
    if env_path is None and app_env.lower() != "testing":
        secrets_map = _load_streamlit_secrets()

    raw_secret = _resolve_secret_or_env(secrets_map, "SECRET_KEY")
    has_persistent = raw_secret.lower() not in _PLACEHOLDER_SECRETS
    effective_secret = raw_secret if has_persistent else _EPHEMERAL_FALLBACK_KEY

    raw_port = _resolve_secret_or_env(secrets_map, "SMTP_PORT", default="587") or "587"
    try:
        smtp_port = int(raw_port)
    except ValueError as exc:
        raise ValueError(f"Invalid SMTP_PORT value: {raw_port!r}") from exc

    sheet_id = _resolve_secret_or_env(
        secrets_map, "GOOGLE_SHEETS_SPREADSHEET_ID", "GSHEETS_SPREADSHEET_ID"
    )
    if not sheet_id and isinstance(secrets_map.get("connections"), dict):
        gsheets_sec = secrets_map["connections"].get("gsheets")
        if isinstance(gsheets_sec, dict):
            sheet_id = str(gsheets_sec.get("spreadsheet") or "").strip()

    smtp_use_tls_raw = os.getenv("SMTP_USE_TLS")
    if smtp_use_tls_raw is None and "SMTP_USE_TLS" in secrets_map:
        smtp_use_tls_raw = secrets_map.get("SMTP_USE_TLS")

    return AppConfig(
        app_name=_resolve_secret_or_env(secrets_map, "APP_NAME", default="CODENIXIA"),
        app_full_name=_resolve_secret_or_env(
            secrets_map,
            "APP_FULL_NAME",
            default="CODENIXIA – AI-Powered Business Automation Platform",
        ),
        app_tagline=_resolve_secret_or_env(
            secrets_map,
            "APP_TAGLINE",
            default="Intelligent Business. Automated Operations.",
        ),
        app_env=app_env,
        db_backend=_resolve_secret_or_env(secrets_map, "DB_BACKEND", default="auto"),
        google_sheets_spreadsheet_id=extract_spreadsheet_id(sheet_id),
        google_service_account_json=_resolve_service_account_json(secrets_map),
        mongodb_uri=_resolve_secret_or_env(secrets_map, "MONGODB_URI"),
        mongodb_db_name=_resolve_secret_or_env(
            secrets_map, "MONGODB_DB_NAME", default="codenixia_db"
        ),
        secret_key=effective_secret,
        has_persistent_secret=has_persistent,
        gemini_api_key=_resolve_secret_or_env(secrets_map, "GEMINI_API_KEY"),
        gemini_model=_resolve_secret_or_env(
            secrets_map, "GEMINI_MODEL", default="gemini-2.5-flash"
        ),
        smtp_host=_resolve_secret_or_env(secrets_map, "SMTP_HOST"),
        smtp_port=smtp_port,
        smtp_username=_resolve_secret_or_env(secrets_map, "SMTP_USERNAME"),
        smtp_password=_resolve_secret_or_env(secrets_map, "SMTP_PASSWORD"),
        smtp_use_tls=_parse_bool(smtp_use_tls_raw, default=True),
        smtp_from_email=_resolve_secret_or_env(secrets_map, "SMTP_FROM_EMAIL"),
        smtp_from_name=_resolve_secret_or_env(
            secrets_map, "SMTP_FROM_NAME", default="CODENIXIA Automation"
        ),
        admin_notification_email=_resolve_secret_or_env(
            secrets_map, "ADMIN_NOTIFICATION_EMAIL"
        ),
    )
