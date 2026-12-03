"""Modular MongoDB repositories for CODENIXIA collections."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.collection import Collection
from pymongo.database import Database


def utc_now() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def to_object_id(doc_id: str | ObjectId) -> ObjectId | None:
    """Convert a string ID to ObjectId, returning None if invalid."""
    if isinstance(doc_id, ObjectId):
        return doc_id
    if not isinstance(doc_id, str):
        return None
    cleaned = doc_id.strip()
    if not cleaned:
        return None
    try:
        return ObjectId(cleaned)
    except (InvalidId, TypeError):
        return None


def serialize_doc(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """Normalize a MongoDB document with string 'id' while preserving fields."""
    if doc is None:
        return None
    result = dict(doc)
    raw_id = result.pop("_id", None)
    if raw_id is not None:
        result["id"] = str(raw_id)
    for key, val in list(result.items()):
        if isinstance(val, datetime) and val.tzinfo is None:
            result[key] = val.replace(tzinfo=timezone.utc)
    return result


class BaseRepository:
    """Reusable base repository providing standard MongoDB CRUD helpers."""

    collection_name: str = ""

    def __init__(self, db: Database[Any]) -> None:
        if not self.collection_name:
            raise ValueError(f"{self.__class__.__name__} must define collection_name.")
        self.db = db

    @property
    def collection(self) -> Collection[Any]:
        return self.db[self.collection_name]

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        """Insert a new document with UTC timestamps and return serialized record."""
        now = utc_now()
        payload = dict(data)
        payload.setdefault("created_at", now)
        payload.setdefault("updated_at", now)
        inserted = self.collection.insert_one(payload)
        created = self.collection.find_one({"_id": inserted.inserted_id})
        serialized = serialize_doc(created)
        if serialized is None:
            raise RuntimeError(
                f"Inserted document could not be reloaded from {self.collection_name}."
            )
        return serialized

    def get_by_id(self, doc_id: str | ObjectId) -> dict[str, Any] | None:
        """Fetch a single document by string or ObjectId."""
        oid = to_object_id(doc_id)
        if oid is None:
            return None
        return serialize_doc(self.collection.find_one({"_id": oid}))

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        """Fetch the first document matching query."""
        return serialize_doc(self.collection.find_one(query))

    def find_many(
        self,
        query: dict[str, Any] | None = None,
        sort_by: str = "created_at",
        ascending: bool = False,
        limit: int = 100,
        skip: int = 0,
    ) -> list[dict[str, Any]]:
        """Query multiple documents with sorting and pagination."""
        direction = ASCENDING if ascending else DESCENDING
        cursor = (
            self.collection.find(query or {})
            .sort(sort_by, direction)
            .skip(max(0, skip))
            .limit(max(1, limit))
        )
        return [
            item
            for raw in cursor
            if (item := serialize_doc(raw)) is not None
        ]

    def update_by_id(
        self, doc_id: str | ObjectId, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        """Update a document by ID and return the updated record."""
        oid = to_object_id(doc_id)
        if oid is None:
            return None
        payload = dict(updates)
        payload["updated_at"] = utc_now()
        updated = self.collection.find_one_and_update(
            {"_id": oid},
            {"$set": payload},
            return_document=ReturnDocument.AFTER,
        )
        return serialize_doc(updated)

    def delete_by_id(self, doc_id: str | ObjectId) -> bool:
        """Delete a document by ID, returning True if deleted."""
        oid = to_object_id(doc_id)
        if oid is None:
            return False
        result = self.collection.delete_one({"_id": oid})
        return result.deleted_count > 0

    def delete_many(self, query: dict[str, Any]) -> int:
        """Delete documents matching query, returning deleted count."""
        result = self.collection.delete_many(query)
        return int(result.deleted_count)

    def count(self, query: dict[str, Any] | None = None) -> int:
        """Return count of documents matching query."""
        return int(self.collection.count_documents(query or {}))


class UserRepository(BaseRepository):
    """Repository for authenticated CODENIXIA users."""

    collection_name = "users"

    def get_by_email(self, email: str) -> dict[str, Any] | None:
        return self.find_one({"email": email.strip().lower()})

    def get_by_username(self, username: str) -> dict[str, Any] | None:
        return self.find_one({"username": username.strip().lower()})

    def count_admins(self) -> int:
        return self.count({"role": "admin", "is_active": True})

    def search_users(
        self,
        search_term: str = "",
        role: str = "All",
        status: str = "All",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        query: dict[str, Any] = {}
        cleaned_search = (search_term or "").strip()
        if cleaned_search:
            escaped = re.escape(cleaned_search)
            regex = {"$regex": escaped, "$options": "i"}
            query["$or"] = [
                {"full_name": regex},
                {"email": regex},
                {"username": regex},
            ]
        normalized_role = (role or "").strip().lower()
        if normalized_role in {"admin", "user"}:
            query["role"] = normalized_role
        if status == "Active":
            query["is_active"] = True
        elif status == "Inactive":
            query["is_active"] = False
        return self.find_many(query, sort_by="created_at", ascending=False, limit=limit)


class SessionRepository(BaseRepository):
    """Repository for hashed user authentication sessions."""

    collection_name = "sessions"

    def get_by_token_hash(self, token_hash: str) -> dict[str, Any] | None:
        return self.find_one({"token_hash": token_hash})

    def delete_by_token_hash(self, token_hash: str) -> bool:
        result = self.collection.delete_one({"token_hash": token_hash})
        return result.deleted_count > 0

    def delete_for_user(self, user_id: str) -> int:
        return self.delete_many({"user_id": user_id})

    def delete_expired(self, reference_time: datetime | None = None) -> int:
        now = reference_time or utc_now()
        return self.delete_many({"expires_at": {"$lte": now}})


class LeadRepository(BaseRepository):
    """Repository for lead capture and lifecycle management."""

    collection_name = "leads"

    def get_by_email(self, email: str) -> dict[str, Any] | None:
        return self.find_one({"email": email.strip().lower()})

    def search_leads(
        self,
        search_term: str = "",
        status: str = "All",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        query: dict[str, Any] = {}
        cleaned_search = (search_term or "").strip()
        if cleaned_search:
            escaped = re.escape(cleaned_search)
            regex = {"$regex": escaped, "$options": "i"}
            query["$or"] = [
                {"name": regex},
                {"email": regex},
                {"company": regex},
                {"service_interest": regex},
            ]
        if status and status != "All":
            query["status"] = status
        return self.find_many(query, sort_by="created_at", ascending=False, limit=limit)

    def group_counts(self, field: str) -> dict[str, int]:
        pipeline = [
            {"$group": {"_id": f"${field}", "count": {"$sum": 1}}},
        ]
        counts: dict[str, int] = {}
        for row in self.collection.aggregate(pipeline):
            key = row.get("_id") or "Unspecified"
            counts[str(key)] = int(row.get("count", 0))
        return counts


class CustomerRepository(BaseRepository):
    """Repository for converted and managed customers."""

    collection_name = "customers"

    def get_by_email(self, email: str) -> dict[str, Any] | None:
        return self.find_one({"email": email.strip().lower()})

    def get_by_lead_id(self, lead_id: str) -> dict[str, Any] | None:
        return self.find_one({"lead_id": lead_id})

    def search_customers(
        self,
        search_term: str = "",
        status: str = "All",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        query: dict[str, Any] = {}
        cleaned_search = (search_term or "").strip()
        if cleaned_search:
            escaped = re.escape(cleaned_search)
            regex = {"$regex": escaped, "$options": "i"}
            query["$or"] = [
                {"name": regex},
                {"email": regex},
                {"company": regex},
                {"plan_or_service": regex},
            ]
        if status and status != "All":
            query["status"] = status
        return self.find_many(query, sort_by="created_at", ascending=False, limit=limit)


class ConversationRepository(BaseRepository):
    """Repository for AI Assistant conversation histories."""

    collection_name = "conversations"

    def get_by_session_id(self, session_id: str) -> dict[str, Any] | None:
        return self.find_one({"session_id": session_id})

    def upsert_messages(
        self,
        session_id: str,
        user_id: str,
        title: str,
        messages: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now = utc_now()
        updated = self.collection.find_one_and_update(
            {"session_id": session_id},
            {
                "$set": {
                    "user_id": user_id,
                    "title": title,
                    "messages": messages,
                    "message_count": len(messages),
                    "updated_at": now,
                },
                "$setOnInsert": {
                    "session_id": session_id,
                    "created_at": now,
                },
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        serialized = serialize_doc(updated)
        if serialized is None:
            raise RuntimeError("Failed to upsert conversation document.")
        return serialized

    def list_recent(
        self, user_id: str | None = None, limit: int = 25
    ) -> list[dict[str, Any]]:
        query = {"user_id": user_id} if user_id else {}
        return self.find_many(query, sort_by="updated_at", ascending=False, limit=limit)


class AutomationLogRepository(BaseRepository):
    """Repository for tracking automation executions and errors."""

    collection_name = "automation_logs"

    def list_logs(
        self,
        status: str = "All",
        automation_type: str = "All",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        query: dict[str, Any] = {}
        if status and status != "All":
            query["status"] = status
        if automation_type and automation_type != "All":
            query["automation_type"] = automation_type
        return self.find_many(query, sort_by="created_at", ascending=False, limit=limit)


class ActivityLogRepository(BaseRepository):
    """Repository for audit trail and activity logging."""

    collection_name = "activity_logs"

    def list_activities(
        self,
        category: str = "All",
        status: str = "All",
        search_term: str = "",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        query: dict[str, Any] = {}
        if category and category != "All":
            query["category"] = category
        if status and status != "All":
            query["status"] = status
        cleaned_search = (search_term or "").strip()
        if cleaned_search:
            escaped = re.escape(cleaned_search)
            regex = {"$regex": escaped, "$options": "i"}
            query["$or"] = [
                {"action": regex},
                {"details": regex},
                {"actor": regex},
            ]
        return self.find_many(query, sort_by="created_at", ascending=False, limit=limit)


class SettingsRepository(BaseRepository):
    """Repository for persisted application & business settings."""

    collection_name = "app_settings"

    def get_setting(self, key: str, default: Any = None) -> Any:
        doc = self.find_one({"key": key})
        if doc is None:
            return default
        return doc.get("value", default)

    def set_setting(self, key: str, value: Any) -> dict[str, Any]:
        now = utc_now()
        updated = self.collection.find_one_and_update(
            {"key": key},
            {
                "$set": {"value": value, "updated_at": now},
                "$setOnInsert": {"key": key, "created_at": now},
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        serialized = serialize_doc(updated)
        if serialized is None:
            raise RuntimeError(f"Failed to persist setting {key!r}.")
        return serialized


class RepositoryRegistry:
    """Container bundling all CODENIXIA MongoDB repositories."""

    def __init__(self, db: Database[Any]) -> None:
        self.db = db
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)
        self.leads = LeadRepository(db)
        self.customers = CustomerRepository(db)
        self.conversations = ConversationRepository(db)
        self.automation_logs = AutomationLogRepository(db)
        self.activity_logs = ActivityLogRepository(db)
        self.app_settings = SettingsRepository(db)
