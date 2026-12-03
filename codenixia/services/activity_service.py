"""Centralized activity logging service for auditability."""

from __future__ import annotations

from typing import Any

from codenixia.db.repositories import ActivityLogRepository

ACTIVITY_CATEGORIES: tuple[str, ...] = (
    "Auth",
    "Leads",
    "Customers",
    "Automation",
    "AI Assistant",
    "Settings",
    "System",
)

ACTIVITY_STATUSES: tuple[str, ...] = (
    "Success",
    "Info",
    "Warning",
    "Error",
)


class ActivityService:
    """Records and queries user and system actions across CODENIXIA."""

    def __init__(self, repo: ActivityLogRepository) -> None:
        self.repo = repo

    def log(
        self,
        category: str,
        action: str,
        details: str,
        actor: str = "System",
        status: str = "Success",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Write an activity log entry to MongoDB."""
        safe_category = category if category in ACTIVITY_CATEGORIES else "System"
        safe_status = status if status in ACTIVITY_STATUSES else "Info"
        return self.repo.create(
            {
                "category": safe_category,
                "action": action.strip(),
                "details": details.strip(),
                "actor": (actor or "System").strip(),
                "status": safe_status,
                "metadata": metadata or {},
            }
        )

    def list_activities(
        self,
        category: str = "All",
        status: str = "All",
        search_term: str = "",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """Return filtered activity logs sorted newest first."""
        return self.repo.list_activities(
            category=category,
            status=status,
            search_term=search_term,
            limit=limit,
        )

    def recent_activities(self, limit: int = 8) -> list[dict[str, Any]]:
        """Return the most recent platform activities for the Home dashboard."""
        return self.repo.find_many(sort_by="created_at", ascending=False, limit=limit)
