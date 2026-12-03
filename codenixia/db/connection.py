"""Database connection manager supporting Google Sheets and MongoDB."""

from __future__ import annotations

from typing import Any

from gspread.exceptions import APIError, GSpreadException, SpreadsheetNotFound
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

from codenixia.db.gsheets_backend import (
    GoogleSheetsClient,
    GoogleSheetsDatabase,
    extract_spreadsheet_id,
    parse_service_account_info,
)
from codenixia.db.local_mongo import ensure_local_mongod_running


class DatabaseConnectionError(RuntimeError):
    """Raised when the configured database cannot be reached or initialized."""


class DatabaseManager:
    """Manages Google Sheets or MongoDB client, health checks, and schema/indexes."""

    def __init__(
        self,
        uri: str = "",
        db_name: str = "codenixia_db",
        client: Any | None = None,
        server_selection_timeout_ms: int = 5000,
        backend: str = "auto",
        spreadsheet_id: str = "",
        service_account_json: str = "",
    ) -> None:
        self.uri = (uri or "").strip()
        self.db_name = (db_name or "codenixia_db").strip() or "codenixia_db"
        self.server_selection_timeout_ms = server_selection_timeout_ms
        self.backend = (backend or "auto").strip().lower()
        self.spreadsheet_id = extract_spreadsheet_id(spreadsheet_id)
        self.service_account_json = (service_account_json or "").strip()
        self._client = client
        self._indexes_initialized = False

    @property
    def active_backend(self) -> str:
        """Return 'gsheets' or 'mongodb' for the active/configured backend."""
        if isinstance(self._client, GoogleSheetsClient):
            return "gsheets"
        if self._client is not None:
            return "mongodb"
        if self.backend in {"gsheets", "google_sheets", "sheets"}:
            return "gsheets"
        if self.backend in {"mongodb", "mongo"}:
            return "mongodb"
        if self.spreadsheet_id or self.service_account_json:
            return "gsheets"
        if self.uri:
            return "mongodb"
        return "gsheets"

    def _gsheets_permission_message(self) -> str:
        """Build a clear diagnostic message when Google Sheets returns 403 PermissionError."""
        client_email = ""
        try:
            info = parse_service_account_info(self.service_account_json)
            client_email = str(info.get("client_email") or "").strip()
        except Exception:
            pass
        email_hint = f"'{client_email}'" if client_email else "your Service Account's `client_email`"
        return (
            f"Google Sheets permission denied (403). Make sure: "
            f"(1) you clicked Share on the Google Sheet and added {email_hint} as Editor, and "
            "(2) the Google Sheets API is enabled in your Google Cloud project."
        )

    @property
    def client(self) -> Any:
        """Return an active database client or raise DatabaseConnectionError."""
        if self._client is not None:
            return self._client

        target_backend = self.active_backend
        if target_backend == "gsheets":
            if not self.spreadsheet_id or not self.service_account_json:
                if not self.uri:
                    raise DatabaseConnectionError(
                        "Database is not configured. Connect Google Sheets "
                        "(GOOGLE_SHEETS_SPREADSHEET_ID & GOOGLE_SERVICE_ACCOUNT_JSON) "
                        "or provide MONGODB_URI in .env / Streamlit Secrets."
                    )
                raise DatabaseConnectionError(
                    "Google Sheets is not fully configured. Provide both "
                    "GOOGLE_SHEETS_SPREADSHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON."
                )
            try:
                self._client = GoogleSheetsClient(
                    spreadsheet_id=self.spreadsheet_id,
                    service_account_json=self.service_account_json,
                )
            except PermissionError as exc:
                raise DatabaseConnectionError(
                    self._gsheets_permission_message()
                ) from exc
            except SpreadsheetNotFound as exc:
                raise DatabaseConnectionError(
                    "Google Sheet not found or access denied. Verify the Spreadsheet ID/URL "
                    "and make sure you shared the sheet with your Service Account's "
                    "`client_email` as Editor."
                ) from exc
            except APIError as exc:
                raise DatabaseConnectionError(
                    f"Google Sheets API error: {exc}"
                ) from exc
            except Exception as exc:
                detail = str(exc).strip() or type(exc).__name__
                raise DatabaseConnectionError(
                    f"Failed to initialize Google Sheets database: {detail}"
                ) from exc
            return self._client

        if not self.uri:
            raise DatabaseConnectionError(
                "MONGODB_URI is not configured. Add your MongoDB Atlas or local URI to .env."
            )
        if not self.db_name:
            raise DatabaseConnectionError("MONGODB_DB_NAME cannot be empty.")
        ensure_local_mongod_running(self.uri)
        try:
            self._client = MongoClient(
                self.uri,
                serverSelectionTimeoutMS=self.server_selection_timeout_ms,
                connectTimeoutMS=self.server_selection_timeout_ms,
                tz_aware=True,
            )
        except Exception as exc:
            raise DatabaseConnectionError(
                f"Failed to initialize MongoDB client: {exc}"
            ) from exc
        return self._client

    def get_database(self) -> Database[Any] | Any:
        """Return the configured database handle and ensure collections/indexes exist."""
        db = self.client[self.db_name]
        if not self._indexes_initialized:
            self.ensure_indexes(db)
        return db

    def ping(self) -> tuple[bool, str]:
        """Verify live connectivity to Google Sheets or MongoDB."""
        try:
            ping_resp = self.client.admin.command("ping")
            self.get_database()
            if self.active_backend == "gsheets":
                title = (
                    ping_resp.get("spreadsheet_title")
                    if isinstance(ping_resp, dict)
                    else ""
                ) or self.spreadsheet_id or self.db_name
                return True, f"Connected to Google Sheets database '{title}'."
            return True, f"Connected to MongoDB database '{self.db_name}'."
        except DatabaseConnectionError as exc:
            return False, str(exc)
        except PermissionError:
            return False, self._gsheets_permission_message()
        except SpreadsheetNotFound:
            return (
                False,
                "Google Sheet not found or not shared with the Service Account `client_email`.",
            )
        except (PyMongoError, GSpreadException) as exc:
            return False, f"Database connection failed: {exc}"
        except Exception as exc:
            return False, f"Unexpected database error: {exc}"

    def ensure_indexes(self, db: Any | None = None) -> None:
        """Idempotently initialize required worksheets/indexes across CODENIXIA collections."""
        target_db = db if db is not None else self.client[self.db_name]
        try:
            if isinstance(target_db, GoogleSheetsDatabase):
                target_db.ensure_all_collections()

            target_db["users"].create_index([("email", ASCENDING)], unique=True)
            target_db["users"].create_index([("username", ASCENDING)], unique=True)

            target_db["sessions"].create_index([("token_hash", ASCENDING)], unique=True)
            target_db["sessions"].create_index([("expires_at", ASCENDING)])

            target_db["leads"].create_index([("email", ASCENDING)])
            target_db["leads"].create_index([("status", ASCENDING)])
            target_db["leads"].create_index([("created_at", DESCENDING)])
            target_db["leads"].create_index([("name", ASCENDING)])

            target_db["customers"].create_index([("email", ASCENDING)])
            target_db["customers"].create_index([("lead_id", ASCENDING)])
            target_db["customers"].create_index([("created_at", DESCENDING)])

            target_db["conversations"].create_index(
                [("session_id", ASCENDING)], unique=True
            )
            target_db["conversations"].create_index([("user_id", ASCENDING)])
            target_db["conversations"].create_index([("updated_at", DESCENDING)])

            target_db["automation_logs"].create_index([("lead_id", ASCENDING)])
            target_db["automation_logs"].create_index([("status", ASCENDING)])
            target_db["automation_logs"].create_index([("created_at", DESCENDING)])

            target_db["activity_logs"].create_index([("category", ASCENDING)])
            target_db["activity_logs"].create_index([("status", ASCENDING)])
            target_db["activity_logs"].create_index([("created_at", DESCENDING)])

            target_db["app_settings"].create_index([("key", ASCENDING)], unique=True)
            self._indexes_initialized = True
        except PermissionError as exc:
            raise DatabaseConnectionError(
                self._gsheets_permission_message()
            ) from exc
        except (PyMongoError, GSpreadException, ValueError) as exc:
            raise DatabaseConnectionError(
                f"Failed to verify database schema/indexes: {exc}"
            ) from exc

    def close(self) -> None:
        """Close the underlying database client if open."""
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None
                self._indexes_initialized = False
