"""Google Sheets database adapter compatible with CODENIXIA's repository layer."""

from __future__ import annotations

import copy
import json
import re
import threading
import time
from collections import Counter
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

import gspread
from bson import ObjectId
from bson.errors import InvalidId
from gspread.exceptions import APIError
from gspread.utils import ValueInputOption, rowcol_to_a1
from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

GSHEETS_SCOPES: tuple[str, ...] = ("https://www.googleapis.com/auth/spreadsheets",)

COLLECTION_SCHEMAS: dict[str, list[str]] = {
    "users": [
        "_id",
        "full_name",
        "username",
        "email",
        "phone",
        "role",
        "is_active",
        "password_hash",
        "last_login_at",
        "created_at",
        "updated_at",
    ],
    "sessions": [
        "_id",
        "token_hash",
        "user_id",
        "expires_at",
        "created_at",
        "updated_at",
    ],
    "leads": [
        "_id",
        "name",
        "email",
        "phone",
        "company",
        "service_interest",
        "source",
        "status",
        "notes",
        "ai_summary",
        "created_at",
        "updated_at",
    ],
    "customers": [
        "_id",
        "lead_id",
        "name",
        "email",
        "phone",
        "company",
        "plan_or_service",
        "status",
        "notes",
        "created_at",
        "updated_at",
    ],
    "conversations": [
        "_id",
        "session_id",
        "user_id",
        "title",
        "messages",
        "message_count",
        "created_at",
        "updated_at",
    ],
    "automation_logs": [
        "_id",
        "lead_id",
        "lead_name",
        "lead_email",
        "automation_type",
        "status",
        "message",
        "error_details",
        "recipient",
        "created_at",
        "updated_at",
    ],
    "activity_logs": [
        "_id",
        "category",
        "action",
        "details",
        "actor",
        "status",
        "metadata",
        "created_at",
        "updated_at",
    ],
    "app_settings": [
        "_id",
        "key",
        "value",
        "value_type",
        "created_at",
        "updated_at",
    ],
}

DATETIME_FIELDS: frozenset[str] = frozenset(
    {"created_at", "updated_at", "expires_at", "last_login_at"}
)
BOOL_FIELDS: frozenset[str] = frozenset({"is_active"})
INT_FIELDS: frozenset[str] = frozenset({"message_count"})
JSON_FIELDS: frozenset[str] = frozenset({"messages", "metadata"})

_SPREADSHEET_URL_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9-_]+)")


def extract_spreadsheet_id(raw_value: str) -> str:
    """Extract a Google Spreadsheet ID from either a raw ID or full Sheets URL."""
    cleaned = (raw_value or "").strip()
    if not cleaned:
        return ""
    match = _SPREADSHEET_URL_RE.search(cleaned)
    if match:
        return match.group(1)
    return cleaned


def parse_service_account_info(
    raw_value: str | Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Parse Google Service Account credentials from dict, JSON string, or file path."""
    info: dict[str, Any]
    if isinstance(raw_value, Mapping):
        info = dict(raw_value)
    elif isinstance(raw_value, str):
        cleaned = raw_value.strip()
        if not cleaned:
            raise ValueError(
                "Google Service Account credentials are empty. "
                "Add GOOGLE_SERVICE_ACCOUNT_JSON in .env or Streamlit Secrets."
            )
        if cleaned.startswith("{"):
            try:
                parsed = json.loads(cleaned)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"GOOGLE_SERVICE_ACCOUNT_JSON is not valid JSON: {exc}"
                ) from exc
            if not isinstance(parsed, dict):
                raise ValueError("GOOGLE_SERVICE_ACCOUNT_JSON must decode to a JSON object.")
            info = parsed
        else:
            candidate_path = Path(cleaned).expanduser()
            if not candidate_path.is_file():
                raise ValueError(
                    "GOOGLE_SERVICE_ACCOUNT_JSON must be a valid JSON string or an existing .json file path."
                )
            try:
                parsed = json.loads(candidate_path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise ValueError(
                    f"Failed to read service account JSON file '{candidate_path}': {exc}"
                ) from exc
            if not isinstance(parsed, dict):
                raise ValueError("Service account file must contain a JSON object.")
            info = parsed
    else:
        raise ValueError("Google Service Account credentials are not configured.")

    if "private_key" in info and isinstance(info["private_key"], str):
        info["private_key"] = info["private_key"].replace("\\n", "\n")

    missing = [k for k in ("client_email", "private_key") if not str(info.get(k) or "").strip()]
    if missing:
        raise ValueError(
            f"Google Service Account JSON is missing required field(s): {', '.join(missing)}."
        )
    return info


class SpreadsheetAdapter(Protocol):
    """Minimal worksheet operations required by the Google Sheets backend."""

    @property
    def title(self) -> str: ...

    def list_worksheets(self) -> list[str]: ...

    def create_worksheet(self, name: str, headers: list[str]) -> None: ...

    def batch_get_values(self, sheet_names: list[str]) -> dict[str, list[list[str]]]: ...

    def get_values(self, sheet_name: str) -> list[list[str]]: ...

    def append_row(self, sheet_name: str, row: list[str]) -> None: ...

    def update_range(
        self, sheet_name: str, range_name: str, values: list[list[str]]
    ) -> None: ...

    def rewrite_sheet(self, sheet_name: str, rows: list[list[str]]) -> None: ...


class GspreadSpreadsheetAdapter:
    """Live Google Sheets API v4 adapter powered by gspread."""

    def __init__(
        self,
        spreadsheet_id: str,
        service_account_info: Mapping[str, Any],
    ) -> None:
        clean_id = extract_spreadsheet_id(spreadsheet_id)
        if not clean_id:
            raise ValueError("GOOGLE_SHEETS_SPREADSHEET_ID cannot be empty.")
        self._spreadsheet_id = clean_id
        self._client = gspread.service_account_from_dict(
            dict(service_account_info),
            scopes=list(GSHEETS_SCOPES),
        )
        self._spreadsheet = self._with_retry(
            lambda: self._client.open_by_key(self._spreadsheet_id)
        )
        self._worksheet_cache: dict[str, gspread.Worksheet] = {}

    @staticmethod
    def _with_retry(operation: Any) -> Any:
        delays = (0.5, 1.0, 2.0)
        for attempt in range(len(delays) + 1):
            try:
                return operation()
            except APIError as exc:
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if status in {429, 500, 502, 503} and attempt < len(delays):
                    time.sleep(delays[attempt])
                    continue
                raise

    @property
    def title(self) -> str:
        return str(getattr(self._spreadsheet, "title", "") or self._spreadsheet_id)

    def _refresh_worksheets(self) -> list[gspread.Worksheet]:
        sheets = self._with_retry(self._spreadsheet.worksheets)
        self._worksheet_cache = {ws.title: ws for ws in sheets}
        return sheets

    def _get_worksheet(self, name: str) -> gspread.Worksheet:
        ws = self._worksheet_cache.get(name)
        if ws is not None:
            return ws
        self._refresh_worksheets()
        ws = self._worksheet_cache.get(name)
        if ws is None:
            ws = self._with_retry(lambda: self._spreadsheet.worksheet(name))
            self._worksheet_cache[name] = ws
        return ws

    def list_worksheets(self) -> list[str]:
        return [ws.title for ws in self._refresh_worksheets()]

    def create_worksheet(self, name: str, headers: list[str]) -> None:
        ws = self._with_retry(
            lambda: self._spreadsheet.add_worksheet(
                title=name,
                rows=1000,
                cols=max(20, len(headers) + 4),
            )
        )
        self._worksheet_cache[name] = ws
        if headers:
            self._with_retry(
                lambda: ws.update(
                    [headers],
                    range_name="A1",
                    value_input_option=ValueInputOption.raw,
                )
            )

    def batch_get_values(self, sheet_names: list[str]) -> dict[str, list[list[str]]]:
        if not sheet_names:
            return {}
        ranges = [f"'{name}'" for name in sheet_names]
        resp = self._with_retry(
            lambda: self._spreadsheet.values_batch_get(ranges)
        )
        value_ranges = resp.get("valueRanges", []) if isinstance(resp, dict) else []
        result: dict[str, list[list[str]]] = {}
        for idx, name in enumerate(sheet_names):
            raw_rows: list[list[Any]] = []
            if idx < len(value_ranges):
                raw_rows = value_ranges[idx].get("values", []) or []
            result[name] = [[str(cell) for cell in row] for row in raw_rows]
        return result

    def get_values(self, sheet_name: str) -> list[list[str]]:
        ws = self._get_worksheet(sheet_name)
        raw_rows = self._with_retry(ws.get_all_values)
        return [[str(cell) for cell in row] for row in raw_rows]

    def append_row(self, sheet_name: str, row: list[str]) -> None:
        ws = self._get_worksheet(sheet_name)
        self._with_retry(
            lambda: ws.append_row(row, value_input_option=ValueInputOption.raw)
        )

    def update_range(
        self, sheet_name: str, range_name: str, values: list[list[str]]
    ) -> None:
        ws = self._get_worksheet(sheet_name)
        self._with_retry(
            lambda: ws.update(
                values,
                range_name=range_name,
                value_input_option=ValueInputOption.raw,
            )
        )

    def rewrite_sheet(self, sheet_name: str, rows: list[list[str]]) -> None:
        ws = self._get_worksheet(sheet_name)
        self._with_retry(ws.clear)
        if rows:
            self._with_retry(
                lambda: ws.update(
                    rows,
                    range_name="A1",
                    value_input_option=ValueInputOption.raw,
                )
            )


def _normalize_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return None


def _encode_settings_value(value: Any) -> tuple[str, str]:
    if isinstance(value, bool):
        return ("true" if value else "false"), "bool"
    if isinstance(value, int):
        return str(value), "int"
    if isinstance(value, float):
        return str(value), "float"
    if isinstance(value, list):
        return json.dumps(value, ensure_ascii=False), "list"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False), "dict"
    if value is None:
        return "", "none"
    return str(value), "str"


def _decode_settings_value(raw_cell: str, value_type: str) -> Any:
    vtype = (value_type or "").strip().lower()
    if vtype == "bool":
        return raw_cell.strip().lower() in {"true", "1", "yes", "on"}
    if vtype == "int":
        try:
            return int(raw_cell)
        except ValueError:
            return 0
    if vtype == "float":
        try:
            return float(raw_cell)
        except ValueError:
            return 0.0
    if vtype in {"list", "dict"}:
        if not raw_cell.strip():
            return [] if vtype == "list" else {}
        try:
            return json.loads(raw_cell)
        except json.JSONDecodeError:
            return [] if vtype == "list" else {}
    if vtype == "none":
        return None
    if vtype == "str":
        return raw_cell

    # Fallback if a human edited the Google Sheet row manually without value_type
    lowered = raw_cell.strip().lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if raw_cell.strip().startswith(("[", "{")):
        try:
            return json.loads(raw_cell)
        except json.JSONDecodeError:
            return raw_cell
    return raw_cell


def _serialize_cell(field: str, value: Any) -> str:
    if value is None:
        return ""
    if field == "_id":
        return str(value)
    if field in DATETIME_FIELDS:
        dt = _normalize_dt(value)
        return dt.isoformat() if dt is not None else ""
    if field in BOOL_FIELDS:
        return "TRUE" if bool(value) else "FALSE"
    if field in INT_FIELDS:
        return str(int(value))
    if field in JSON_FIELDS or isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, datetime):
        return (_normalize_dt(value) or value).isoformat()
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    return str(value)


def _deserialize_cell(field: str, raw_cell: str) -> Any:
    if field == "_id":
        cleaned = raw_cell.strip()
        if not cleaned:
            return ObjectId()
        try:
            return ObjectId(cleaned)
        except (InvalidId, TypeError):
            return cleaned
    if field in DATETIME_FIELDS:
        return _normalize_dt(raw_cell)
    if field in BOOL_FIELDS:
        return raw_cell.strip().lower() in {"true", "1", "yes", "on"}
    if field in INT_FIELDS:
        try:
            return int(raw_cell) if raw_cell.strip() else 0
        except ValueError:
            return 0
    if field in JSON_FIELDS:
        if not raw_cell.strip():
            return [] if field == "messages" else {}
        try:
            return json.loads(raw_cell)
        except json.JSONDecodeError:
            return [] if field == "messages" else {}
    return raw_cell


def _compare_values(lhs: Any, rhs: Any) -> int | None:
    if lhs is None or rhs is None:
        return None
    if isinstance(lhs, datetime) or isinstance(rhs, datetime):
        dt_l = _normalize_dt(lhs)
        dt_r = _normalize_dt(rhs)
        if dt_l is None or dt_r is None:
            return None
        if dt_l < dt_r:
            return -1
        if dt_l > dt_r:
            return 1
        return 0
    try:
        if lhs < rhs:
            return -1
        if lhs > rhs:
            return 1
        return 0
    except TypeError:
        return None


def _matches_field_condition(doc_val: Any, cond: Any) -> bool:
    if isinstance(cond, dict):
        if "$regex" in cond:
            pattern = str(cond.get("$regex", ""))
            options = str(cond.get("$options", ""))
            flags = re.IGNORECASE if "i" in options else 0
            text = "" if doc_val is None else str(doc_val)
            return re.search(pattern, text, flags) is not None
        for op, expected in cond.items():
            if op == "$options":
                continue
            if op == "$eq":
                if doc_val != expected:
                    return False
            elif op == "$ne":
                if doc_val == expected:
                    return False
            elif op == "$in":
                if doc_val not in expected:
                    return False
            elif op in {"$lte", "$lt", "$gte", "$gt"}:
                cmp_res = _compare_values(doc_val, expected)
                if cmp_res is None:
                    return False
                if op == "$lte" and cmp_res > 0:
                    return False
                if op == "$lt" and cmp_res >= 0:
                    return False
                if op == "$gte" and cmp_res < 0:
                    return False
                if op == "$gt" and cmp_res <= 0:
                    return False
        return True

    if isinstance(doc_val, ObjectId) or isinstance(cond, ObjectId):
        return str(doc_val) == str(cond)
    if isinstance(doc_val, datetime) or isinstance(cond, datetime):
        return _compare_values(doc_val, cond) == 0
    return doc_val == cond


def _matches_query(doc: dict[str, Any], query: dict[str, Any] | None) -> bool:
    if not query:
        return True
    for key, val in query.items():
        if key == "$or":
            if not any(_matches_query(doc, sub) for sub in val):
                return False
        elif key == "$and":
            if not all(_matches_query(doc, sub) for sub in val):
                return False
        else:
            if not _matches_field_condition(doc.get(key), val):
                return False
    return True


def _sort_key_for_field(doc: dict[str, Any], field: str) -> tuple[int, Any]:
    val = doc.get(field)
    if val is None:
        return (1, "")
    if isinstance(val, datetime):
        return (0, (_normalize_dt(val) or val).timestamp())
    if isinstance(val, ObjectId):
        return (0, str(val))
    if isinstance(val, (int, float)):
        return (0, float(val))
    return (0, str(val).lower())


class _InsertOneResult:
    def __init__(self, inserted_id: ObjectId) -> None:
        self.inserted_id = inserted_id


class _DeleteResult:
    def __init__(self, deleted_count: int) -> None:
        self.deleted_count = deleted_count


class GoogleSheetsCursor:
    """In-memory cursor supporting Mongo-style sort, skip, limit, and iteration."""

    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs
        self._sort_field: str | None = None
        self._sort_direction: int = ASCENDING
        self._skip_count: int = 0
        self._limit_count: int | None = None

    def sort(self, key_or_list: str, direction: int = ASCENDING) -> GoogleSheetsCursor:
        self._sort_field = key_or_list
        self._sort_direction = direction
        return self

    def skip(self, skip: int) -> GoogleSheetsCursor:
        self._skip_count = max(0, int(skip))
        return self

    def limit(self, limit: int) -> GoogleSheetsCursor:
        self._limit_count = max(0, int(limit))
        return self

    def __iter__(self):
        items = list(self._docs)
        if self._sort_field:
            reverse = self._sort_direction < 0
            items.sort(
                key=lambda d: _sort_key_for_field(d, self._sort_field),
                reverse=reverse,
            )
        if self._skip_count:
            items = items[self._skip_count :]
        if self._limit_count is not None:
            items = items[: self._limit_count]
        return iter([copy.deepcopy(item) for item in items])


class GoogleSheetsCollection:
    """PyMongo-compatible collection backed by a worksheet tab in Google Sheets."""

    def __init__(self, db: GoogleSheetsDatabase, name: str) -> None:
        self._db = db
        self.name = name

    def create_index(
        self, keys: list[tuple[str, int]], unique: bool = False
    ) -> str:
        field_tuple = tuple(field for field, _ in keys)
        if unique and field_tuple:
            self._db._register_unique_index(self.name, field_tuple)
        self._db._ensure_sheet_exists(self.name)
        return "_".join(field_tuple)

    def insert_one(self, document: dict[str, Any]) -> _InsertOneResult:
        with self._db._lock:
            headers, docs = self._db._get_cached_collection(self.name)
            doc = copy.deepcopy(document)
            oid = doc.get("_id")
            if not isinstance(oid, ObjectId):
                oid = ObjectId() if oid is None else ObjectId(str(oid))
            doc["_id"] = oid

            self._db._check_unique_constraints(self.name, doc, docs, ignore_index=None)

            new_headers = self._db._merge_headers(self.name, headers, doc)
            row = self._db._doc_to_row(self.name, doc, new_headers)
            self._db._adapter.append_row(self.name, row)
            docs.append(copy.deepcopy(doc))
            self._db._set_cached_collection(self.name, new_headers, docs)
            return _InsertOneResult(oid)

    def find_one(self, query: dict[str, Any] | None = None) -> dict[str, Any] | None:
        with self._db._lock:
            _, docs = self._db._get_cached_collection(self.name)
            for doc in docs:
                if _matches_query(doc, query):
                    return copy.deepcopy(doc)
            return None

    def find(self, query: dict[str, Any] | None = None) -> GoogleSheetsCursor:
        with self._db._lock:
            _, docs = self._db._get_cached_collection(self.name)
            matched = [
                copy.deepcopy(doc)
                for doc in docs
                if _matches_query(doc, query)
            ]
            return GoogleSheetsCursor(matched)

    def find_one_and_update(
        self,
        filter_query: dict[str, Any],
        update_doc: dict[str, Any],
        upsert: bool = False,
        return_document: Any = ReturnDocument.AFTER,
    ) -> dict[str, Any] | None:
        with self._db._lock:
            headers, docs = self._db._get_cached_collection(self.name)
            match_idx: int | None = None
            for idx, existing in enumerate(docs):
                if _matches_query(existing, filter_query):
                    match_idx = idx
                    break

            set_fields = dict(update_doc.get("$set", {}))
            set_on_insert = dict(update_doc.get("$setOnInsert", {}))

            if match_idx is None:
                if not upsert:
                    return None
                new_doc: dict[str, Any] = {}
                for k, v in filter_query.items():
                    if not str(k).startswith("$") and not isinstance(v, dict):
                        new_doc[k] = v
                new_doc.update(copy.deepcopy(set_on_insert))
                new_doc.update(copy.deepcopy(set_fields))
                oid = new_doc.get("_id")
                if not isinstance(oid, ObjectId):
                    oid = ObjectId() if oid is None else ObjectId(str(oid))
                new_doc["_id"] = oid

                self._db._check_unique_constraints(
                    self.name, new_doc, docs, ignore_index=None
                )
                new_headers = self._db._merge_headers(self.name, headers, new_doc)
                row = self._db._doc_to_row(self.name, new_doc, new_headers)
                self._db._adapter.append_row(self.name, row)
                docs.append(copy.deepcopy(new_doc))
                self._db._set_cached_collection(self.name, new_headers, docs)
                return (
                    copy.deepcopy(new_doc)
                    if return_document == ReturnDocument.AFTER
                    else None
                )

            before_doc = copy.deepcopy(docs[match_idx])
            after_doc = copy.deepcopy(before_doc)
            after_doc.update(copy.deepcopy(set_fields))

            self._db._check_unique_constraints(
                self.name, after_doc, docs, ignore_index=match_idx
            )
            new_headers = self._db._merge_headers(self.name, headers, after_doc)
            row = self._db._doc_to_row(self.name, after_doc, new_headers)
            row_number = match_idx + 2
            end_a1 = rowcol_to_a1(row_number, len(new_headers))
            self._db._adapter.update_range(
                self.name, f"A{row_number}:{end_a1}", [row]
            )
            docs[match_idx] = copy.deepcopy(after_doc)
            self._db._set_cached_collection(self.name, new_headers, docs)
            return copy.deepcopy(
                after_doc if return_document == ReturnDocument.AFTER else before_doc
            )

    def delete_one(self, query: dict[str, Any]) -> _DeleteResult:
        with self._db._lock:
            headers, docs = self._db._get_cached_collection(self.name)
            for idx, doc in enumerate(docs):
                if _matches_query(doc, query):
                    remaining = docs[:idx] + docs[idx + 1 :]
                    rows = [headers] + [
                        self._db._doc_to_row(self.name, item, headers)
                        for item in remaining
                    ]
                    self._db._adapter.rewrite_sheet(self.name, rows)
                    self._db._set_cached_collection(self.name, headers, remaining)
                    return _DeleteResult(1)
            return _DeleteResult(0)

    def delete_many(self, query: dict[str, Any]) -> _DeleteResult:
        with self._db._lock:
            headers, docs = self._db._get_cached_collection(self.name)
            remaining = [doc for doc in docs if not _matches_query(doc, query)]
            deleted_count = len(docs) - len(remaining)
            if deleted_count > 0:
                rows = [headers] + [
                    self._db._doc_to_row(self.name, item, headers)
                    for item in remaining
                ]
                self._db._adapter.rewrite_sheet(self.name, rows)
                self._db._set_cached_collection(self.name, headers, remaining)
            return _DeleteResult(deleted_count)

    def count_documents(self, query: dict[str, Any] | None = None) -> int:
        with self._db._lock:
            _, docs = self._db._get_cached_collection(self.name)
            if not query:
                return len(docs)
            return sum(1 for doc in docs if _matches_query(doc, query))

    def aggregate(self, pipeline: list[dict[str, Any]]) -> list[dict[str, Any]]:
        with self._db._lock:
            _, docs = self._db._get_cached_collection(self.name)
            current = list(docs)
            for stage in pipeline:
                if "$match" in stage:
                    current = [
                        d for d in current if _matches_query(d, stage["$match"])
                    ]
                elif "$group" in stage:
                    group_spec = stage["$group"]
                    group_id_expr = str(group_spec.get("_id", ""))
                    field = group_id_expr[1:] if group_id_expr.startswith("$") else group_id_expr
                    counts: Counter[Any] = Counter()
                    for d in current:
                        counts[d.get(field)] += 1
                    return [{"_id": key, "count": cnt} for key, cnt in counts.items()]
            return current


class GoogleSheetsDatabase:
    """PyMongo-compatible Database handle backed by a Google Spreadsheet."""

    def __init__(
        self,
        adapter: SpreadsheetAdapter,
        cache_ttl_seconds: float = 10.0,
    ) -> None:
        self._adapter = adapter
        self._cache_ttl_seconds = max(0.0, float(cache_ttl_seconds))
        self._lock = threading.RLock()
        self._known_sheets: set[str] | None = None
        self._unique_indexes: dict[str, set[tuple[str, ...]]] = {}
        self._cache: dict[str, tuple[list[str], list[dict[str, Any]], float]] = {}
        self._collections: dict[str, GoogleSheetsCollection] = {}

    @property
    def spreadsheet_title(self) -> str:
        return self._adapter.title

    def __getitem__(self, name: str) -> GoogleSheetsCollection:
        col = self._collections.get(name)
        if col is None:
            col = GoogleSheetsCollection(self, name)
            self._collections[name] = col
        return col

    def list_collection_names(self) -> list[str]:
        with self._lock:
            sheets = self._adapter.list_worksheets()
            self._known_sheets = set(sheets)
            return sheets

    def invalidate_cache(self, name: str | None = None) -> None:
        with self._lock:
            if name is None:
                self._cache.clear()
            else:
                self._cache.pop(name, None)

    def _register_unique_index(self, name: str, fields: tuple[str, ...]) -> None:
        with self._lock:
            self._unique_indexes.setdefault(name, set()).add(fields)

    def _default_headers(self, name: str) -> list[str]:
        return list(COLLECTION_SCHEMAS.get(name, ["_id", "created_at", "updated_at"]))

    def _ensure_sheet_exists(self, name: str) -> None:
        with self._lock:
            if self._known_sheets is None:
                self._known_sheets = set(self._adapter.list_worksheets())
            if name not in self._known_sheets:
                headers = self._default_headers(name)
                self._adapter.create_worksheet(name, headers)
                self._known_sheets.add(name)
                self._cache[name] = (headers, [], time.monotonic())

    def ensure_all_collections(self) -> None:
        """Create any missing collection worksheets and preload all tabs in one batch."""
        with self._lock:
            existing = set(self._adapter.list_worksheets())
            self._known_sheets = set(existing)
            for name, schema in COLLECTION_SCHEMAS.items():
                if name not in existing:
                    self._adapter.create_worksheet(name, list(schema))
                    self._known_sheets.add(name)
                    self._cache[name] = (list(schema), [], time.monotonic())

            to_load = [name for name in COLLECTION_SCHEMAS if name in existing]
            if to_load:
                batched = self._adapter.batch_get_values(to_load)
                now = time.monotonic()
                for name in to_load:
                    raw_rows = batched.get(name, [])
                    headers, docs = self._parse_sheet_rows(name, raw_rows)
                    self._cache[name] = (headers, docs, now)

    def _parse_sheet_rows(
        self, name: str, raw_rows: list[list[str]]
    ) -> tuple[list[str], list[dict[str, Any]]]:
        if not raw_rows or not any(cell.strip() for cell in raw_rows[0]):
            headers = self._default_headers(name)
            self._adapter.update_range(name, "A1", [headers])
            return headers, []

        headers = [h.strip() for h in raw_rows[0]]
        docs: list[dict[str, Any]] = []
        for raw_row in raw_rows[1:]:
            if not any(cell.strip() for cell in raw_row):
                continue
            doc = self._row_to_doc(name, headers, raw_row)
            docs.append(doc)
        return headers, docs

    def _get_cached_collection(
        self, name: str
    ) -> tuple[list[str], list[dict[str, Any]]]:
        self._ensure_sheet_exists(name)
        entry = self._cache.get(name)
        now = time.monotonic()
        if entry is not None and (now - entry[2]) <= self._cache_ttl_seconds:
            return list(entry[0]), list(entry[1])

        raw_rows = self._adapter.get_values(name)
        headers, docs = self._parse_sheet_rows(name, raw_rows)
        self._cache[name] = (headers, docs, now)
        return list(headers), list(docs)

    def _set_cached_collection(
        self, name: str, headers: list[str], docs: list[dict[str, Any]]
    ) -> None:
        self._cache[name] = (list(headers), list(docs), time.monotonic())

    def _merge_headers(
        self, name: str, current_headers: list[str], doc: dict[str, Any]
    ) -> list[str]:
        headers = list(current_headers)
        added = False
        for key in doc.keys():
            if key not in headers:
                headers.append(key)
                added = True
        if name == "app_settings" and "value_type" not in headers:
            headers.append("value_type")
            added = True
        if added:
            end_a1 = rowcol_to_a1(1, len(headers))
            self._adapter.update_range(name, f"A1:{end_a1}", [headers])
        return headers

    def _doc_to_row(
        self, name: str, doc: dict[str, Any], headers: list[str]
    ) -> list[str]:
        encoded_setting: tuple[str, str] | None = None
        if name == "app_settings" and "value" in doc:
            encoded_setting = _encode_settings_value(doc.get("value"))

        row: list[str] = []
        for col in headers:
            if name == "app_settings" and encoded_setting is not None:
                if col == "value":
                    row.append(encoded_setting[0])
                    continue
                if col == "value_type":
                    row.append(encoded_setting[1])
                    continue
            row.append(_serialize_cell(col, doc.get(col)))
        return row

    def _row_to_doc(
        self, name: str, headers: list[str], raw_row: list[str]
    ) -> dict[str, Any]:
        padded = list(raw_row) + [""] * max(0, len(headers) - len(raw_row))
        raw_map = {headers[i]: padded[i] for i in range(len(headers)) if headers[i]}

        doc: dict[str, Any] = {}
        value_type_hint = raw_map.get("value_type", "")
        for col, raw_cell in raw_map.items():
            if name == "app_settings" and col == "value_type":
                continue
            if name == "app_settings" and col == "value":
                doc[col] = _decode_settings_value(raw_cell, value_type_hint)
                continue
            doc[col] = _deserialize_cell(col, raw_cell)
        return doc

    def _check_unique_constraints(
        self,
        name: str,
        candidate: dict[str, Any],
        docs: list[dict[str, Any]],
        ignore_index: int | None,
    ) -> None:
        for unique_fields in self._unique_indexes.get(name, set()):
            candidate_key = tuple(candidate.get(f) for f in unique_fields)
            if all(v is None for v in candidate_key):
                continue
            for idx, existing in enumerate(docs):
                if ignore_index is not None and idx == ignore_index:
                    continue
                existing_key = tuple(existing.get(f) for f in unique_fields)
                if existing_key == candidate_key:
                    raise DuplicateKeyError(
                        f"Duplicate value for unique index {unique_fields} in '{name}'."
                    )


class _GoogleSheetsAdmin:
    def __init__(self, client: GoogleSheetsClient) -> None:
        self._client = client

    def command(self, name: str) -> dict[str, Any]:
        if name == "ping":
            title = self._client._adapter.title
            return {"ok": 1, "spreadsheet_title": title}
        return {"ok": 1}


class GoogleSheetsClient:
    """PyMongo-compatible client wrapper around a Google Spreadsheet."""

    def __init__(
        self,
        spreadsheet_id: str = "",
        service_account_json: str | Mapping[str, Any] = "",
        adapter: SpreadsheetAdapter | None = None,
        cache_ttl_seconds: float = 10.0,
    ) -> None:
        if adapter is not None:
            self._adapter = adapter
        else:
            info = parse_service_account_info(service_account_json)
            self._adapter = GspreadSpreadsheetAdapter(
                spreadsheet_id=spreadsheet_id,
                service_account_info=info,
            )
        self._cache_ttl_seconds = cache_ttl_seconds
        self._databases: dict[str, GoogleSheetsDatabase] = {}
        self.admin = _GoogleSheetsAdmin(self)

    def __getitem__(self, db_name: str) -> GoogleSheetsDatabase:
        key = db_name or "codenixia_sheet"
        db = self._databases.get(key)
        if db is None:
            db = GoogleSheetsDatabase(
                self._adapter, cache_ttl_seconds=self._cache_ttl_seconds
            )
            self._databases[key] = db
        return db

    def close(self) -> None:
        self._databases.clear()
