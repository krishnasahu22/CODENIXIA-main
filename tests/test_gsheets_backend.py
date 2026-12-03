"""Tests for the Google Sheets database backend and Streamlit integration."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from pymongo.errors import DuplicateKeyError
from streamlit.testing.v1 import AppTest

from codenixia.config.settings import AppConfig, load_config, save_env_values
from codenixia.container import build_container
from codenixia.db.connection import DatabaseManager
from codenixia.db.gsheets_backend import (
    COLLECTION_SCHEMAS,
    GoogleSheetsClient,
    extract_spreadsheet_id,
    parse_service_account_info,
)
from codenixia.db.repositories import RepositoryRegistry, utc_now

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"


class _FakeSpreadsheetAdapter:
    """In-memory string-cell spreadsheet mimicking Google Sheets API behavior."""

    def __init__(self, title: str = "CODENIXIA Sheet DB") -> None:
        self._title = title
        self._sheets: dict[str, list[list[str]]] = {}

    @property
    def title(self) -> str:
        return self._title

    def list_worksheets(self) -> list[str]:
        return list(self._sheets.keys())

    def create_worksheet(self, name: str, headers: list[str]) -> None:
        self._sheets[name] = [list(headers)] if headers else []

    def batch_get_values(self, sheet_names: list[str]) -> dict[str, list[list[str]]]:
        return {
            name: [[str(c) for c in row] for row in self._sheets.get(name, [])]
            for name in sheet_names
        }

    def get_values(self, sheet_name: str) -> list[list[str]]:
        return [[str(c) for c in row] for row in self._sheets.get(sheet_name, [])]

    def append_row(self, sheet_name: str, row: list[str]) -> None:
        self._sheets.setdefault(sheet_name, []).append([str(c) for c in row])

    def update_range(
        self, sheet_name: str, range_name: str, values: list[list[str]]
    ) -> None:
        sheet = self._sheets.setdefault(sheet_name, [])
        match = re.match(r"^[A-Za-z]+(\d+)", range_name.split(":")[0])
        start_row = int(match.group(1)) if match else 1
        for offset, row in enumerate(values):
            idx = start_row - 1 + offset
            while len(sheet) <= idx:
                sheet.append([])
            sheet[idx] = [str(c) for c in row]

    def rewrite_sheet(self, sheet_name: str, rows: list[list[str]]) -> None:
        self._sheets[sheet_name] = [[str(c) for c in row] for row in rows]


def test_extract_spreadsheet_id_and_parse_service_account(tmp_path) -> None:
    url = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz_12345/edit#gid=0"
    assert extract_spreadsheet_id(url) == "1AbCdEfGhIjKlMnOpQrStUvWxYz_12345"
    assert extract_spreadsheet_id("  raw_sheet_id_999  ") == "raw_sheet_id_999"

    sa_payload = {
        "type": "service_account",
        "project_id": "codenixia-demo",
        "private_key": "-----BEGIN PRIVATE KEY-----\\nABC\\n-----END PRIVATE KEY-----\\n",
        "client_email": "bot@codenixia-demo.iam.gserviceaccount.com",
    }
    parsed = parse_service_account_info(json.dumps(sa_payload))
    assert parsed["client_email"] == "bot@codenixia-demo.iam.gserviceaccount.com"
    assert "\nABC\n" in parsed["private_key"]

    sa_file = tmp_path / "sa.json"
    sa_file.write_text(json.dumps(sa_payload), encoding="utf-8")
    parsed_from_file = parse_service_account_info(str(sa_file))
    assert parsed_from_file["project_id"] == "codenixia-demo"

    with pytest.raises(ValueError, match="missing required"):
        parse_service_account_info('{"type": "service_account"}')


def test_config_loads_gsheets_from_env_and_compacts_json(tmp_path, monkeypatch) -> None:
    for var in (
        "DB_BACKEND",
        "GOOGLE_SHEETS_SPREADSHEET_ID",
        "GOOGLE_SERVICE_ACCOUNT_JSON",
        "MONGODB_URI",
        "SECRET_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    env_file = tmp_path / ".env"
    example_file = tmp_path / ".env.example"
    example_file.write_text("DB_BACKEND=auto\nMONGODB_URI=\n", encoding="utf-8")

    multiline_sa = json.dumps(
        {
            "type": "service_account",
            "client_email": "db@demo.iam.gserviceaccount.com",
            "private_key": "line1\nline2",
        },
        indent=2,
    )
    save_env_values(
        {
            "DB_BACKEND": "gsheets",
            "GOOGLE_SHEETS_SPREADSHEET_ID": "https://docs.google.com/spreadsheets/d/1MySheetId99/edit",
            "GOOGLE_SERVICE_ACCOUNT_JSON": multiline_sa,
        },
        env_path=env_file,
        example_path=example_file,
    )

    cfg = load_config(env_path=env_file, override=True)
    assert cfg.effective_db_backend == "gsheets"
    assert cfg.is_gsheets_configured is True
    assert cfg.google_sheets_spreadsheet_id == "1MySheetId99"
    diag = cfg.masked_diagnostics()
    assert diag["db_backend"] == "gsheets"
    assert diag["google_sheets_configured"] is True
    assert "private_key" not in str(diag)


def test_gsheets_database_crud_queries_unique_and_reload() -> None:
    adapter = _FakeSpreadsheetAdapter("CODENIXIA Live Sheet")
    client = GoogleSheetsClient(adapter=adapter, cache_ttl_seconds=60.0)
    mgr = DatabaseManager(client=client, db_name="codenixia_sheet")

    ok, msg = mgr.ping()
    assert ok is True
    assert "CODENIXIA Live Sheet" in msg
    assert set(COLLECTION_SCHEMAS.keys()).issubset(set(adapter.list_worksheets()))

    repos = RepositoryRegistry(mgr.get_database())

    # Users & unique constraint enforcement
    user = repos.users.create(
        {
            "full_name": "Krish Sahu",
            "username": "krish_admin",
            "email": "krish@codenixia.ai",
            "phone": "+91-9999999999",
            "role": "admin",
            "is_active": True,
            "password_hash": "hash$1",
        }
    )
    assert user["id"]
    with pytest.raises(DuplicateKeyError):
        repos.users.create(
            {
                "full_name": "Duplicate",
                "username": "other_user",
                "email": "krish@codenixia.ai",
                "role": "user",
                "is_active": True,
                "password_hash": "hash$2",
            }
        )

    # Sessions & datetime comparison ($lte)
    expired = utc_now() - timedelta(hours=1)
    future = utc_now() + timedelta(hours=4)
    repos.sessions.create(
        {"token_hash": "tok_old", "user_id": user["id"], "expires_at": expired}
    )
    repos.sessions.create(
        {"token_hash": "tok_new", "user_id": user["id"], "expires_at": future}
    )
    assert repos.sessions.delete_expired() == 1
    assert repos.sessions.get_by_token_hash("tok_new") is not None

    # Leads, regex search, update, and aggregation
    lead = repos.leads.create(
        {
            "name": "Priya Verma",
            "email": "priya@acme.in",
            "phone": "+91-9811111111",
            "company": "Acme Tech",
            "service_interest": "AI Business Automation",
            "source": "Public Capture",
            "status": "New",
            "notes": "Needs automation",
            "ai_summary": "",
        }
    )
    assert len(repos.leads.search_leads(search_term="acme", status="New")) == 1
    updated_lead = repos.leads.update_by_id(lead["id"], {"status": "Converted"})
    assert updated_lead is not None
    assert updated_lead["status"] == "Converted"
    assert repos.leads.group_counts("status") == {"Converted": 1}

    # Conversations upsert (list[dict] round-trip)
    convo = repos.conversations.upsert_messages(
        session_id="chat-gs-1",
        user_id=user["id"],
        title="Onboarding",
        messages=[
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Hello!"},
        ],
    )
    assert convo["message_count"] == 2
    assert len(convo["messages"]) == 2

    # App settings (bool, list, str round-trip)
    repos.app_settings.set_setting("automation_enabled", False)
    repos.app_settings.set_setting("services_and_courses", ["AI Mastery", "CRM Setup"])
    repos.app_settings.set_setting("business_name", "CODENIXIA Cloud")

    # Simulate cold reboot: brand new GoogleSheetsClient reading raw string cells
    cold_client = GoogleSheetsClient(adapter=adapter, cache_ttl_seconds=60.0)
    cold_mgr = DatabaseManager(client=cold_client, db_name="codenixia_sheet")
    cold_repos = RepositoryRegistry(cold_mgr.get_database())

    reloaded_user = cold_repos.users.get_by_email("krish@codenixia.ai")
    assert reloaded_user is not None
    assert reloaded_user["is_active"] is True
    assert reloaded_user["phone"] == "+91-9999999999"

    reloaded_convo = cold_repos.conversations.get_by_session_id("chat-gs-1")
    assert reloaded_convo is not None
    assert reloaded_convo["messages"][1]["content"] == "Hello!"

    assert cold_repos.app_settings.get_setting("automation_enabled") is False
    assert cold_repos.app_settings.get_setting("services_and_courses") == [
        "AI Mastery",
        "CRM Setup",
    ]
    assert cold_repos.app_settings.get_setting("business_name") == "CODENIXIA Cloud"
    assert cold_repos.leads.delete_by_id(lead["id"]) is True
    assert cold_repos.leads.count() == 0


def test_streamlit_app_runs_end_to_end_on_gsheets() -> None:
    adapter = _FakeSpreadsheetAdapter("CODENIXIA E2E Sheet")
    gs_client = GoogleSheetsClient(adapter=adapter, cache_ttl_seconds=60.0)
    cfg = AppConfig(
        app_name="CODENIXIA",
        app_env="testing",
        db_backend="gsheets",
        google_sheets_spreadsheet_id="fake-sheet-id",
        google_service_account_json='{"client_email":"a@b.c","private_key":"k"}',
        secret_key="gsheets-ui-test-key",
        has_persistent_secret=True,
    )
    fake_genai = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kwargs: SimpleNamespace(text="AI answer")
        )
    )
    container = build_container(
        config=cfg,
        mongo_client=gs_client,
        genai_client=fake_genai,
    )

    at = AppTest.from_file(APP_PATH, default_timeout=20)
    at.session_state["_codenixia_test_container"] = container
    at.run()
    assert not at.exception
    assert any("Create Your Administrator Account" in s.value for s in at.subheader)

    at.text_input[0].set_value("Krish Admin")
    at.text_input[1].set_value("krish_gs")
    at.text_input[2].set_value("krish@gsheets.test")
    at.text_input[3].set_value("StrongPass123")
    at.text_input[4].set_value("StrongPass123")
    at.form_submit_button[0].click()
    at.run()
    assert not at.exception
    assert at.session_state["current_user"]["email"] == "krish@gsheets.test"

    # Verify the admin account was persisted into the fake Google Sheet cells
    user_rows = adapter.get_values("users")
    assert len(user_rows) == 2  # header + 1 admin row
    assert "krish@gsheets.test" in user_rows[1]


def test_gsheets_permission_error_surfaces_client_email(monkeypatch) -> None:
    def _raise_permission_error(*args, **kwargs):
        raise PermissionError()

    monkeypatch.setattr(
        "codenixia.db.gsheets_backend.GspreadSpreadsheetAdapter",
        _raise_permission_error,
    )
    sa_json = json.dumps(
        {
            "type": "service_account",
            "client_email": "bot@sodium-project.iam.gserviceaccount.com",
            "private_key": "-----BEGIN PRIVATE KEY-----\nABC\n-----END PRIVATE KEY-----\n",
        }
    )
    mgr = DatabaseManager(
        backend="gsheets",
        spreadsheet_id="1eZEDOHXObPgHhxuXLUMp4nuVJbCJj8hYDhWrnCbBo0c",
        service_account_json=sa_json,
    )
    ok, msg = mgr.ping()
    assert ok is False
    assert "bot@sodium-project.iam.gserviceaccount.com" in msg
    assert "Editor" in msg

