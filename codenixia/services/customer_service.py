"""Customer management business logic and CSV export."""

from __future__ import annotations

import csv
import io
from typing import Any

from codenixia.db.repositories import CustomerRepository
from codenixia.services.activity_service import ActivityService
from codenixia.services.validation import (
    CUSTOMER_STATUSES,
    sanitize_csv_cell,
    validate_choice,
    validate_email,
    validate_optional_text,
    validate_phone,
    validate_required_text,
)


class CustomerService:
    """Handles CRUD, search, lead-conversion linkage, and CSV export for customers."""

    def __init__(
        self,
        repo: CustomerRepository,
        activity: ActivityService | None = None,
    ) -> None:
        self.repo = repo
        self.activity = activity

    def create_customer(
        self,
        name: str,
        email: str,
        phone: str = "",
        company: str = "",
        plan_or_service: str = "AI Business Automation",
        status: str = "Active",
        notes: str = "",
        lead_id: str = "",
        actor: str = "Admin",
    ) -> dict[str, Any]:
        """Validate and create a new customer record in MongoDB."""
        clean_name = validate_required_text(name, "Customer name", 2, 120)
        clean_email = validate_email(email, "Customer email")
        clean_phone = validate_phone(phone, required=False, field_name="Phone")
        clean_company = validate_optional_text(company, "Company", 150)
        clean_service = validate_required_text(
            plan_or_service, "Service or Course", 2, 160
        )
        clean_status = validate_choice(status, CUSTOMER_STATUSES, "Customer status")
        clean_notes = validate_optional_text(notes, "Notes", 2000)

        customer = self.repo.create(
            {
                "name": clean_name,
                "email": clean_email,
                "phone": clean_phone,
                "company": clean_company,
                "plan_or_service": clean_service,
                "status": clean_status,
                "notes": clean_notes,
                "lead_id": (lead_id or "").strip(),
            }
        )
        if self.activity:
            self.activity.log(
                category="Customers",
                action="Customer Created",
                details=f"Added customer '{clean_name}' ({clean_email}).",
                actor=actor,
                status="Success",
            )
        return customer

    def ensure_customer_for_lead(
        self, lead: dict[str, Any], actor: str = "System"
    ) -> tuple[dict[str, Any], bool]:
        """Convert a lead into a customer if not already present. Returns (customer, created)."""
        lead_id = str(lead.get("id", "")).strip()
        email = str(lead.get("email", "")).strip().lower()

        existing = None
        if lead_id:
            existing = self.repo.get_by_lead_id(lead_id)
        if existing is None and email:
            existing = self.repo.get_by_email(email)

        if existing is not None:
            if lead_id and not existing.get("lead_id"):
                updated = self.repo.update_by_id(existing["id"], {"lead_id": lead_id})
                return (updated or existing), False
            return existing, False

        customer = self.create_customer(
            name=lead.get("name", ""),
            email=lead.get("email", ""),
            phone=lead.get("phone", ""),
            company=lead.get("company", ""),
            plan_or_service=lead.get("service_interest", "AI Business Automation"),
            status="Active",
            notes=lead.get("notes", ""),
            lead_id=lead_id,
            actor=actor,
        )
        return customer, True

    def list_customers(
        self,
        search_term: str = "",
        status: str = "All",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """List customers matching search query and status filter."""
        return self.repo.search_customers(
            search_term=search_term, status=status, limit=limit
        )

    def get_customer(self, customer_id: str) -> dict[str, Any] | None:
        """Retrieve a single customer by ID."""
        return self.repo.get_by_id(customer_id)

    def update_customer(
        self,
        customer_id: str,
        name: str,
        email: str,
        phone: str = "",
        company: str = "",
        plan_or_service: str = "AI Business Automation",
        status: str = "Active",
        notes: str = "",
        actor: str = "Admin",
    ) -> dict[str, Any] | None:
        """Validate and update an existing customer record."""
        clean_name = validate_required_text(name, "Customer name", 2, 120)
        clean_email = validate_email(email, "Customer email")
        clean_phone = validate_phone(phone, required=False, field_name="Phone")
        clean_company = validate_optional_text(company, "Company", 150)
        clean_service = validate_required_text(
            plan_or_service, "Service or Course", 2, 160
        )
        clean_status = validate_choice(status, CUSTOMER_STATUSES, "Customer status")
        clean_notes = validate_optional_text(notes, "Notes", 2000)

        updated = self.repo.update_by_id(
            customer_id,
            {
                "name": clean_name,
                "email": clean_email,
                "phone": clean_phone,
                "company": clean_company,
                "plan_or_service": clean_service,
                "status": clean_status,
                "notes": clean_notes,
            },
        )
        if updated and self.activity:
            self.activity.log(
                category="Customers",
                action="Customer Updated",
                details=f"Updated customer '{clean_name}' (Status: {clean_status}).",
                actor=actor,
                status="Success",
            )
        return updated

    def delete_customer(self, customer_id: str, actor: str = "Admin") -> bool:
        """Delete a customer record by ID."""
        existing = self.repo.get_by_id(customer_id)
        if existing is None:
            return False
        deleted = self.repo.delete_by_id(customer_id)
        if deleted and self.activity:
            self.activity.log(
                category="Customers",
                action="Customer Deleted",
                details=f"Deleted customer '{existing.get('name', customer_id)}'.",
                actor=actor,
                status="Warning",
            )
        return deleted

    def export_customers_csv(self, customers: list[dict[str, Any]]) -> str:
        """Export customer records to CSV with formula-injection neutralization."""
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "Customer ID",
                "Name",
                "Email",
                "Phone",
                "Company",
                "Service or Course",
                "Status",
                "Linked Lead ID",
                "Notes",
                "Created At",
            ]
        )
        for cust in customers:
            created = cust.get("created_at")
            created_str = (
                created.isoformat() if hasattr(created, "isoformat") else str(created or "")
            )
            writer.writerow(
                [
                    sanitize_csv_cell(cust.get("id", "")),
                    sanitize_csv_cell(cust.get("name", "")),
                    sanitize_csv_cell(cust.get("email", "")),
                    sanitize_csv_cell(cust.get("phone", "")),
                    sanitize_csv_cell(cust.get("company", "")),
                    sanitize_csv_cell(cust.get("plan_or_service", "")),
                    sanitize_csv_cell(cust.get("status", "")),
                    sanitize_csv_cell(cust.get("lead_id", "")),
                    sanitize_csv_cell(cust.get("notes", "")),
                    sanitize_csv_cell(created_str),
                ]
            )
        return buffer.getvalue()
