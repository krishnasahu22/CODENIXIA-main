"""Page 6: Analytics & Exportable Business Reports."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from codenixia.container import ServiceContainer
from codenixia.ui.charts import (
    build_lead_growth_chart,
    build_monthly_trend_chart,
    build_service_distribution_chart,
    build_status_chart,
)
from codenixia.ui.theme import (
    render_empty_state,
    render_kpi_card,
    render_page_header,
)


def render_analytics_reports_page(container: ServiceContainer, user: dict) -> None:
    """Render interactive analytics charts, conversion metrics, and CSV reports."""
    render_page_header(
        title="Analytics & Reports",
        subtitle="Track lead volume, conversion rates, daily/monthly trends, and service demand.",
        what_it_does="Analyzes real MongoDB lead and conversion records with interactive charts.",
        why_useful="Shows which services and channels drive the most customers so you can plan smarter.",
        how_to_use="Pick a date range on the left, explore the interactive charts, or download a CSV report.",
        next_step="Export the report for team meetings or follow up on high-demand services.",
    )

    c_range, c_export = st.columns([2, 1])
    with c_range:
        days_choice = st.selectbox(
            "Daily Trend Window",
            options=[7, 14, 30, 90],
            index=2,
            format_func=lambda d: f"Last {d} Days",
            key="ar_days_window",
        )
    with st.spinner("Aggregating analytics from MongoDB..."):
        report = container.analytics.get_analytics_report(days=int(days_choice))
    with c_export:
        st.write("")
        st.write("")
        csv_report = container.analytics.export_analytics_csv(report)
        st.download_button(
            label="Export Analytics Report (CSV)",
            data=csv_report,
            file_name="codenixia_analytics_report.csv",
            mime="text/csv",
            type="primary",
            use_container_width=True,
            key="ar_export_csv",
        )

    # Top statistics row
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        render_kpi_card("Total Leads", report["total_leads"], "All-time captured", "#1D4ED8")
    with m2:
        render_kpi_card("Qualified Leads", report["qualified_leads"], f"{report['new_leads']} new leads", "#0EA5E9")
    with m3:
        render_kpi_card("Converted Leads", report["converted_leads"], f"{report['total_customers']} total customers", "#10B981")
    with m4:
        render_kpi_card("Conversion Rate", f"{report['conversion_rate']}%", f"{report['lost_leads']} lost leads", "#0F274D")

    if report["total_leads"] == 0:
        render_empty_state(
            "No Analytics Data Available Yet",
            "Once you capture or add leads in CODENIXIA, interactive charts and trends will populate here.",
        )
        return

    st.divider()
    ch1, ch2 = st.columns(2)
    with ch1:
        st.plotly_chart(
            build_lead_growth_chart(
                report["daily_trend"], title=f"Daily Lead Trend (Last {days_choice} Days)"
            ),
            use_container_width=True,
        )
    with ch2:
        st.plotly_chart(
            build_monthly_trend_chart(
                report["monthly_trend"], title="Monthly Lead & Conversion Trends"
            ),
            use_container_width=True,
        )

    ch3, ch4 = st.columns(2)
    with ch3:
        st.plotly_chart(
            build_service_distribution_chart(
                report["service_distribution"],
                title="Service & Course Lead Distribution",
            ),
            use_container_width=True,
        )
    with ch4:
        st.plotly_chart(
            build_status_chart(
                report["status_distribution"], title="Lead Status Distribution"
            ),
            use_container_width=True,
        )

    st.divider()
    st.markdown("#### Detailed Breakdown Tables")
    t1, t2 = st.columns(2)
    with t1:
        st.markdown("**Service-wise Lead Performance**")
        svc_df = pd.DataFrame(report["service_distribution"]).rename(
            columns={
                "service": "Service / Course",
                "count": "Leads",
                "converted": "Converted",
                "conversion_rate": "Conversion %",
            }
        )
        st.dataframe(svc_df, use_container_width=True, hide_index=True)

    with t2:
        st.markdown("**Lead Status Summary**")
        st_df = pd.DataFrame(report["status_distribution"]).rename(
            columns={
                "status": "Status",
                "count": "Leads",
                "share_pct": "Share %",
            }
        )
        st.dataframe(st_df, use_container_width=True, hide_index=True)
