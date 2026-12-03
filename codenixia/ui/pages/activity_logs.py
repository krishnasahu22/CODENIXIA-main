"""Page 8: Activity Logs & Platform Audit Trail."""

from __future__ import annotations

import csv
import io

import pandas as pd
import streamlit as st

from codenixia.container import ServiceContainer
from codenixia.services.activity_service import ACTIVITY_CATEGORIES, ACTIVITY_STATUSES
from codenixia.services.validation import sanitize_csv_cell
from codenixia.ui.theme import (
    format_timestamp,
    render_empty_state,
    render_kpi_card,
    render_page_header,
)


def _export_activities_csv(logs: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Timestamp", "Category", "Action", "Status", "Actor", "Details"])
    for item in logs:
        writer.writerow(
            [
                sanitize_csv_cell(format_timestamp(item.get("created_at"))),
                sanitize_csv_cell(item.get("category", "")),
                sanitize_csv_cell(item.get("action", "")),
                sanitize_csv_cell(item.get("status", "")),
                sanitize_csv_cell(item.get("actor", "")),
                sanitize_csv_cell(item.get("details", "")),
            ]
        )
    return buffer.getvalue()


def render_activity_logs_page(container: ServiceContainer, user: dict) -> None:
    """Render searchable audit logs across auth, leads, customers, AI, and automations."""
    if user.get("role") != "admin":
        st.error(
            "Access Denied: Only authorized administrators can access Activity Logs."
        )
        return

    render_page_header(
        title="Activity Logs",
        subtitle="Audit every user action, lead update, AI response, and automation event.",
        what_it_does="Maintains a chronological record of important events across CODENIXIA.",
        why_useful="Helps teams verify who changed what and troubleshoot issues quickly.",
        how_to_use="Filter by category, status, or keyword below, or download an audit CSV.",
        next_step="Review any Warning or Error rows and verify integration health in Settings.",
    )

    f1, f2, f3, f4 = st.columns([1.8, 1.1, 1.1, 1.0])
    with f1:
        search_term = st.text_input(
            "Search Logs",
            placeholder="Search action, actor, or details...",
            key="al_search",
        )
    with f2:
        category_filter = st.selectbox(
            "Category",
            options=["All", *ACTIVITY_CATEGORIES],
            key="al_category",
        )
    with f3:
        status_filter = st.selectbox(
            "Status",
            options=["All", *ACTIVITY_STATUSES],
            key="al_status",
        )

    logs = container.activity.list_activities(
        category=category_filter,
        status=status_filter,
        search_term=search_term,
        limit=300,
    )
    with f4:
        st.write("")
        st.write("")
        st.download_button(
            label="Export Logs CSV",
            data=_export_activities_csv(logs),
            file_name="codenixia_activity_logs.csv",
            mime="text/csv",
            use_container_width=True,
            disabled=len(logs) == 0,
            key="al_export_csv",
        )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Matching Events", len(logs), "In current view", "#0F274D")
    with k2:
        render_kpi_card(
            "Success",
            sum(1 for x in logs if x.get("status") == "Success"),
            "Completed operations",
            "#10B981",
        )
    with k3:
        render_kpi_card(
            "Warnings",
            sum(1 for x in logs if x.get("status") == "Warning"),
            "Review recommended",
            "#D97706",
        )
    with k4:
        render_kpi_card(
            "Errors",
            sum(1 for x in logs if x.get("status") == "Error"),
            "Action needed",
            "#DC2626",
        )

    st.divider()
    if not logs:
        render_empty_state(
            "No Activity Logs Match Your Filters",
            "Clear your search or filters to view recorded CODENIXIA events.",
        )
        return

    rows = [
        {
            "Timestamp": format_timestamp(item.get("created_at")),
            "Category": item.get("category", "System"),
            "Action": item.get("action", ""),
            "Status": item.get("status", "Info"),
            "Actor": item.get("actor", "System"),
            "Details": item.get("details", ""),
        }
        for item in logs
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
