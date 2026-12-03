"""Tests for Module 4: Lead management and Customer management services."""

from __future__ import annotations

import csv
import io

import pytest

from codenixia.db.repositories import RepositoryRegistry
from codenixia.services.activity_service import ActivityService
from codenixia.services.customer_service import CustomerService
from codenixia.services.lead_service import LeadService
from codenixia.services.validation import ValidationError


def test_lead_crud_search_conversion_and_csv(repos: RepositoryRegistry) -> None:
    activity = ActivityService(repos.activity_logs)
    customers = CustomerService(repos.customers, activity=activity)
    leads = LeadService(
        repos.leads,
        customer_service=customers,
        automation_logs=repos.automation_logs,
        activity=activity,
    )

    lead = leads.create_lead(
        name="=Rohan Sharma",
        email="ROHAN@example.com",
        phone="+91 98765 43210",
        company="Apex Retail",
        service_interest="AI Mastery Course",
        source="Lead Capture Form",
        status="New",
        notes="Looking for team training.",
        actor="admin@codenixia.ai",
    )
    assert lead["email"] == "rohan@example.com"
    assert lead["status"] == "New"

    # Search and filter
    assert len(leads.list_leads(search_term="rohan")) == 1
    assert len(leads.list_leads(status="Qualified")) == 0

    # Validation check
    with pytest.raises(ValidationError):
        leads.create_lead(name="A", email="bad-email")

    # Update lead info
    updated = leads.update_lead(
        lead["id"],
        name="Rohan Sharma",
        email="rohan@example.com",
        phone="+91 98765 43210",
        company="Apex Retail Ltd",
        service_interest="AI Business Automation",
        source="Lead Capture Form",
        status="Qualified",
        notes="Budget approved.",
        actor="admin@codenixia.ai",
    )
    assert updated is not None
    assert updated["company"] == "Apex Retail Ltd"

    # Status change to Converted automatically creates linked Customer once
    converted = leads.change_status(lead["id"], "Converted", actor="admin@codenixia.ai")
    assert converted is not None
    assert converted["status"] == "Converted"

    detail = leads.get_lead_detail(lead["id"])
    assert detail is not None
    assert detail["customer"] is not None
    assert detail["customer"]["lead_id"] == lead["id"]
    assert len(customers.list_customers()) == 1

    # Re-applying Converted does not create duplicate customer
    leads.change_status(lead["id"], "Converted", actor="admin@codenixia.ai")
    assert len(customers.list_customers()) == 1

    # CSV export neutralizes dangerous formula prefix
    lead_for_csv = leads.create_lead(
        name="=EvilName",
        email="evil@example.com",
        service_interest="AI Business Automation",
    )
    csv_text = leads.export_leads_csv([lead_for_csv])
    rows = list(csv.reader(io.StringIO(csv_text)))
    assert rows[0][1] == "Name"
    assert rows[1][1] == "'=EvilName"

    # Delete lead
    assert leads.delete_lead(lead["id"], actor="admin@codenixia.ai") is True
    assert leads.get_lead(lead["id"]) is None


def test_customer_crud_and_csv(repos: RepositoryRegistry) -> None:
    activity = ActivityService(repos.activity_logs)
    customers = CustomerService(repos.customers, activity=activity)

    cust = customers.create_customer(
        name="Neha Verma",
        email="neha@cloudops.io",
        company="CloudOps",
        plan_or_service="Enterprise AI Consulting",
        status="Onboarding",
    )
    assert cust["status"] == "Onboarding"

    updated = customers.update_customer(
        cust["id"],
        name="Neha Verma",
        email="neha@cloudops.io",
        company="CloudOps Inc",
        plan_or_service="Enterprise AI Consulting",
        status="Active",
        notes="Kickoff completed.",
    )
    assert updated is not None
    assert updated["status"] == "Active"

    csv_text = customers.export_customers_csv(customers.list_customers())
    assert "Neha Verma" in csv_text
    assert customers.delete_customer(cust["id"]) is True
    assert customers.list_customers() == []
