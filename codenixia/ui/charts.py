"""Reusable Plotly chart builders for Home Dashboard and Analytics & Reports."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

CODENIXIA_PALETTE = [
    "#1D4ED8",
    "#0F274D",
    "#3B82F6",
    "#0EA5E9",
    "#10B981",
    "#64748B",
]


def _apply_clean_layout(fig: go.Figure, height: int = 320) -> go.Figure:
    """Apply clean SaaS typography and white card styling to a Plotly figure."""
    fig.update_layout(
        height=height,
        margin=dict(l=16, r=16, t=34, b=24),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(family="Inter, Segoe UI, sans-serif", color="#0F172A", size=12),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        transition=dict(duration=350, easing="cubic-in-out"),
    )
    fig.update_xaxes(showgrid=False, linecolor="#E2E8F0")
    fig.update_yaxes(gridcolor="#F1F5F9", zerolinecolor="#E2E8F0")
    return fig


def build_lead_growth_chart(
    daily_trend: list[dict[str, Any]], title: str = "Daily Lead Growth"
) -> go.Figure:
    """Build an interactive daily lead growth area/line chart."""
    df = pd.DataFrame(daily_trend)
    fig = go.Figure()
    if not df.empty:
        fig.add_trace(
            go.Scatter(
                x=df["date"],
                y=df["leads"],
                name="Total Leads",
                mode="lines+markers",
                line=dict(color="#1D4ED8", width=2.5),
                fill="tozeroy",
                fillcolor="rgba(29, 78, 216, 0.10)",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=df["date"],
                y=df["converted"],
                name="Converted",
                mode="lines+markers",
                line=dict(color="#10B981", width=2),
            )
        )
    fig.update_layout(title=dict(text=title, font=dict(size=15, color="#0F172A")))
    fig.update_yaxes(rangemode="tozero", dtick=1 if df["leads"].max() <= 10 else None)
    return _apply_clean_layout(fig)


def build_status_chart(
    status_distribution: list[dict[str, Any]], title: str = "Lead Status Distribution"
) -> go.Figure:
    """Build a clean interactive donut chart of lead statuses."""
    non_zero = [row for row in status_distribution if row.get("count", 0) > 0]
    if not non_zero:
        non_zero = status_distribution
    df = pd.DataFrame(non_zero)
    fig = px.pie(
        df,
        names="status",
        values="count",
        hole=0.52,
        color_discrete_sequence=CODENIXIA_PALETTE,
    )
    fig.update_traces(textposition="inside", textinfo="percent+label")
    fig.update_layout(title=dict(text=title, font=dict(size=15, color="#0F172A")))
    return _apply_clean_layout(fig)


def build_monthly_trend_chart(
    monthly_trend: list[dict[str, Any]], title: str = "Monthly Lead Trends"
) -> go.Figure:
    """Build a grouped bar chart of monthly new vs converted leads."""
    df = pd.DataFrame(monthly_trend)
    fig = go.Figure()
    if not df.empty:
        fig.add_trace(
            go.Bar(
                x=df["month"],
                y=df["leads"],
                name="Total Leads",
                marker_color="#1D4ED8",
            )
        )
        fig.add_trace(
            go.Bar(
                x=df["month"],
                y=df["converted"],
                name="Converted Leads",
                marker_color="#10B981",
            )
        )
    fig.update_layout(
        barmode="group",
        title=dict(text=title, font=dict(size=15, color="#0F172A")),
    )
    return _apply_clean_layout(fig)


def build_service_distribution_chart(
    service_distribution: list[dict[str, Any]],
    title: str = "Service & Course Lead Distribution",
) -> go.Figure:
    """Build a horizontal bar chart showing lead demand per service or course."""
    df = pd.DataFrame(service_distribution)
    fig = px.bar(
        df,
        x="count",
        y="service",
        orientation="h",
        color_discrete_sequence=["#0F274D"],
        labels={"count": "Leads", "service": "Service / Course"},
    )
    fig.update_layout(
        yaxis={"categoryorder": "total ascending"},
        title=dict(text=title, font=dict(size=15, color="#0F172A")),
    )
    return _apply_clean_layout(fig, height=max(280, 48 * max(3, len(df))))
