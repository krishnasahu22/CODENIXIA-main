"""Lead management service: CRUD, filtering, conversion, details, and CSV export."""

from __future__ import annotations

import csv
import io
from typing import Any

from codenixia.db.repositories import AutomationLogRepository, LeadRepository
from codenixia.services.activity_service import ActivityService
from codenixia.services.customer_service import CustomerService
from codenixia.services.validation import (
    LEAD_SOURCES,
    LEAD_STATUSES,
    sanitize_csv_cell,
    validate_choice,
    validate_email,
    validate_optional_text,
    validate_phone,
    validate_required_text,
)


class LeadService:
    """Manages leads lifecycle, status updates, conversions, and reporting exports."""

    def __init__(
        self,
        repo: LeadRepository,
        customer_service: CustomerService | None = None,
        automation_logs: AutomationLogRepository | None = None,
        activity: ActivityService | None = None,
    ) -> None:
        self.repo = repo
        self.customer_service = customer_service
        self.automation_logs = automation_logs
        self.activity = activity

    def create_lead(
        self,
        name: str,
        email: str,
        phone: str = "",
        company: str = "",
        service_interest: str = "AI Business Automation",
        source: str = "Manual Entry",
        status: str = "New",
        notes: str = "",
        ai_summary: str = "",
        actor: str = "Admin",
    ) -> dict[str, Any]:
        """Validate inputs and create a lead in MongoDB."""
        clean_name = validate_required_text(name, "Customer name", 2, 120)
        clean_email = validate_email(email, "Email")
        clean_phone = validate_phone(phone, required=False, field_name="Phone")
        clean_company = validate_optional_text(company, "Company", 150)
        clean_service = validate_required_text(
            service_interest, "Service or Course", 2, 160
        )
        clean_source = (
            source.strip()
            if (source or "").strip() in LEAD_SOURCES
            else validate_optional_text(source, "Source", 80) or "Manual Entry"
        )
        clean_status = validate_choice(status, LEAD_STATUSES, "Lead status")
        clean_notes = validate_optional_text(notes, "Notes", 3000)
        clean_summary = validate_optional_text(ai_summary, "AI Summary", 4000)

        lead = self.repo.create(
            {
                "name": clean_name,
                "email": clean_email,
                "phone": clean_phone,
                "company": clean_company,
                "service_interest": clean_service,
                "source": clean_source,
                "status": clean_status,
                "notes": clean_notes,
                "ai_summary": clean_summary,
            }
        )
        if self.activity:
            self.activity.log(
                category="Leads",
                action="Lead Added",
                details=f"Added lead '{clean_name}' for '{clean_service}' (Status: {clean_status}).",
                actor=actor,
                status="Success",
            )

        if clean_status == "Converted" and self.customer_service is not None:
            self.customer_service.ensure_customer_for_lead(lead, actor=actor)
        return lead

    def list_leads(
        self,
        search_term: str = "",
        status: str = "All",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """Query leads filtered by name/email/company/service and status."""
        return self.repo.search_leads(
            search_term=search_term, status=status, limit=limit
        )

    def recent_leads(self, limit: int = 6) -> list[dict[str, Any]]:
        """Return newest leads for the Home dashboard."""
        return self.repo.find_many(sort_by="created_at", ascending=False, limit=limit)

    def get_lead(self, lead_id: str) -> dict[str, Any] | None:
        """Fetch a single lead by ID."""
        return self.repo.get_by_id(lead_id)

    def get_lead_detail(self, lead_id: str) -> dict[str, Any] | None:
        """Return full lead details including linked customer and automation logs."""
        lead = self.repo.get_by_id(lead_id)
        if lead is None:
            return None
        linked_customer = (
            self.customer_service.repo.get_by_lead_id(lead["id"])
            if self.customer_service is not None
            else None
        )
        logs = (
            self.automation_logs.find_many(
                {"lead_id": lead["id"]}, sort_by="created_at", ascending=False, limit=25
            )
            if self.automation_logs is not None
            else []
        )
        return {
            "lead": lead,
            "customer": linked_customer,
            "automation_logs": logs,
        }

    def update_lead(
        self,
        lead_id: str,
        name: str,
        email: str,
        phone: str = "",
        company: str = "",
        service_interest: str = "AI Business Automation",
        source: str = "Manual Entry",
        status: str = "New",
        notes: str = "",
        actor: str = "Admin",
    ) -> dict[str, Any] | None:
        """Validate and update an existing lead's information and status."""
        clean_name = validate_required_text(name, "Customer name", 2, 120)
        clean_email = validate_email(email, "Email")
        clean_phone = validate_phone(phone, required=False, field_name="Phone")
        clean_company = validate_optional_text(company, "Company", 150)
        clean_service = validate_required_text(
            service_interest, "Service or Course", 2, 160
        )
        clean_source = validate_optional_text(source, "Source", 80) or "Manual Entry"
        clean_status = validate_choice(status, LEAD_STATUSES, "Lead status")
        clean_notes = validate_optional_text(notes, "Notes", 3000)

        existing = self.repo.get_by_id(lead_id)
        if existing is None:
            return None

        updated = self.repo.update_by_id(
            lead_id,
            {
                "name": clean_name,
                "email": clean_email,
                "phone": clean_phone,
                "company": clean_company,
                "service_interest": clean_service,
                "source": clean_source,
                "status": clean_status,
                "notes": clean_notes,
            },
        )
        if updated and self.activity:
            self.activity.log(
                category="Leads",
                action="Lead Updated",
                details=f"Updated lead '{clean_name}' (Status: {clean_status}).",
                actor=actor,
                status="Success",
            )
        if updated and clean_status == "Converted" and self.customer_service is not None:
            self.customer_service.ensure_customer_for_lead(updated, actor=actor)
        return updated

    def change_status(
        self, lead_id: str, new_status: str, actor: str = "Admin"
    ) -> dict[str, Any] | None:
        """Update only a lead's status and auto-convert to Customer when Converted."""
        clean_status = validate_choice(new_status, LEAD_STATUSES, "Lead status")
        existing = self.repo.get_by_id(lead_id)
        if existing is None:
            return None
        old_status = existing.get("status", "New")
        updated = self.repo.update_by_id(lead_id, {"status": clean_status})
        if updated and self.activity:
            self.activity.log(
                category="Leads",
                action="Lead Status Changed",
                details=(
                    f"Lead '{existing.get('name', lead_id)}' status changed "
                    f"from '{old_status}' to '{clean_status}'."
                ),
                actor=actor,
                status="Success",
            )
        if updated and clean_status == "Converted" and self.customer_service is not None:
            self.customer_service.ensure_customer_for_lead(updated, actor=actor)
        return updated

    def update_ai_summary(self, lead_id: str, ai_summary: str) -> dict[str, Any] | None:
        """Store an AI-generated summary on a lead document."""
        clean_summary = validate_optional_text(ai_summary, "AI Summary", 4000)
        return self.repo.update_by_id(lead_id, {"ai_summary": clean_summary})

    def delete_lead(self, lead_id: str, actor: str = "Admin") -> bool:
        """Delete a lead record from MongoDB."""
        existing = self.repo.get_by_id(lead_id)
        if existing is None:
            return False
        deleted = self.repo.delete_by_id(lead_id)
        if deleted and self.activity:
            self.activity.log(
                category="Leads",
                action="Lead Deleted",
                details=f"Deleted lead '{existing.get('name', lead_id)}' ({existing.get('email', '')}).",
                actor=actor,
                status="Warning",
            )
        return deleted

    def export_leads_csv(self, leads: list[dict[str, Any]]) -> str:
        """Export leads list into a sanitized CSV string."""
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "Lead ID",
                "Name",
                "Email",
                "Phone",
                "Company",
                "Service or Course",
                "Source",
                "Status",
                "AI Summary",
                "Notes",
                "Created At",
            ]
        )
        for lead in leads:
            created = lead.get("created_at")
            created_str = (
                created.isoformat() if hasattr(created, "isoformat") else str(created or "")
            )
            writer.writerow(
                [
                    sanitize_csv_cell(lead.get("id", "")),
                    sanitize_csv_cell(lead.get("name", "")),
                    sanitize_csv_cell(lead.get("email", "")),
                    sanitize_csv_cell(lead.get("phone", "")),
                    sanitize_csv_cell(lead.get("company", "")),
                    sanitize_csv_cell(lead.get("service_interest", "")),
                    sanitize_csv_cell(lead.get("source", "")),
                    sanitize_csv_cell(lead.get("status", "")),
                    sanitize_csv_cell(lead.get("ai_summary", "")),
                    sanitize_csv_cell(lead.get("notes", "")),
                    sanitize_csv_cell(created_str),
                ]
            )
        return buffer.getvalue()
