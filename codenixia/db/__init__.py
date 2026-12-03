"""Database connection and repository layer for CODENIXIA."""

from codenixia.db.connection import DatabaseConnectionError, DatabaseManager
from codenixia.db.gsheets_backend import (
    GoogleSheetsClient,
    GoogleSheetsDatabase,
    extract_spreadsheet_id,
    parse_service_account_info,
)
from codenixia.db.repositories import (
    ActivityLogRepository,
    AutomationLogRepository,
    BaseRepository,
    ConversationRepository,
    CustomerRepository,
    LeadRepository,
    RepositoryRegistry,
    SessionRepository,
    SettingsRepository,
    UserRepository,
)

__all__ = [
    "ActivityLogRepository",
    "AutomationLogRepository",
    "BaseRepository",
    "ConversationRepository",
    "CustomerRepository",
    "DatabaseConnectionError",
    "DatabaseManager",
    "GoogleSheetsClient",
    "GoogleSheetsDatabase",
    "LeadRepository",
    "RepositoryRegistry",
    "SessionRepository",
    "SettingsRepository",
    "UserRepository",
    "extract_spreadsheet_id",
    "parse_service_account_info",
]
