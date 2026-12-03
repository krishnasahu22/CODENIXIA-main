"""Real-time analytics and report export computed from MongoDB collections."""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from codenixia.db.repositories import RepositoryRegistry, utc_now
from codenixia.services.validation import LEAD_STATUSES, sanitize_csv_cell


def _as_utc(dt: Any) -> datetime | None:
    """Normalize a datetime value to timezone-aware UTC."""
    if not isinstance(dt, datetime):
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class AnalyticsService:
    """Aggregates real database metrics for Home Dashboard and Analytics & Reports."""

    def __init__(self, repos: RepositoryRegistry) -> None:
        self.repos = repos

    def get_home_kpis(self) -> dict[str, Any]:
        """Compute core Home Dashboard KPI metrics from MongoDB."""
        total_leads = self.repos.leads.count()
        new_leads = self.repos.leads.count({"status": "New"})
        converted_leads = self.repos.leads.count({"status": "Converted"})
        total_conversations = self.repos.conversations.count()
        total_customers = self.repos.customers.count()
        conversion_rate = (
            round((converted_leads / total_leads) * 100.0, 1)
            if total_leads > 0
            else 0.0
        )
        return {
            "total_leads": total_leads,
            "new_leads": new_leads,
            "converted_leads": converted_leads,
            "total_conversations": total_conversations,
            "total_customers": total_customers,
            "conversion_rate": conversion_rate,
        }

    def get_analytics_report(self, days: int = 30) -> dict[str, Any]:
        """Build comprehensive analytics datasets from live MongoDB records."""
        all_leads = self.repos.leads.find_many(
            sort_by="created_at", ascending=True, limit=5000
        )
        total_leads = len(all_leads)

        status_counter: Counter[str] = Counter()
        service_counts: Counter[str] = Counter()
        service_converted: Counter[str] = Counter()
        source_counts: Counter[str] = Counter()
        daily_leads: defaultdict[str, int] = defaultdict(int)
        daily_converted: defaultdict[str, int] = defaultdict(int)
        monthly_leads: defaultdict[str, int] = defaultdict(int)
        monthly_converted: defaultdict[str, int] = defaultdict(int)

        now = utc_now()
        cutoff = (now - timedelta(days=max(1, days) - 1)).date()

        for lead in all_leads:
            status = str(lead.get("status") or "New")
            service = str(lead.get("service_interest") or "Unspecified")
            source = str(lead.get("source") or "Direct")
            status_counter[status] += 1
            service_counts[service] += 1
            source_counts[source] += 1
            if status == "Converted":
                service_converted[service] += 1

            created = _as_utc(lead.get("created_at"))
            if created is not None:
                day_key = created.date().isoformat()
                month_key = created.strftime("%Y-%m")
                monthly_leads[month_key] += 1
                if status == "Converted":
                    monthly_converted[month_key] += 1
                if created.date() >= cutoff:
                    daily_leads[day_key] += 1
                    if status == "Converted":
                        daily_converted[day_key] += 1

        # Build continuous daily series over the requested lookback window
        daily_trend: list[dict[str, Any]] = []
        for offset in range(max(1, days)):
            day_date = cutoff + timedelta(days=offset)
            day_str = day_date.isoformat()
            daily_trend.append(
                {
                    "date": day_str,
                    "leads": daily_leads[day_str],
                    "converted": daily_converted[day_str],
                }
            )

        monthly_trend = [
            {
                "month": month_key,
                "leads": monthly_leads[month_key],
                "converted": monthly_converted[month_key],
            }
            for month_key in sorted(monthly_leads.keys())
        ]

        status_distribution: list[dict[str, Any]] = []
        ordered_statuses = list(LEAD_STATUSES) + [
            k for k in status_counter if k not in LEAD_STATUSES
        ]
        for st_name in ordered_statuses:
            count = status_counter.get(st_name, 0)
            if count > 0 or st_name in LEAD_STATUSES:
                share = round((count / total_leads) * 100.0, 1) if total_leads else 0.0
                status_distribution.append(
                    {"status": st_name, "count": count, "share_pct": share}
                )

        service_distribution = [
            {
                "service": svc,
                "count": cnt,
                "converted": service_converted[svc],
                "conversion_rate": round((service_converted[svc] / cnt) * 100.0, 1)
                if cnt
                else 0.0,
            }
            for svc, cnt in service_counts.most_common()
        ]

        source_distribution = [
            {"source": src, "count": cnt}
            for src, cnt in source_counts.most_common()
        ]

        converted_count = status_counter.get("Converted", 0)
        new_count = status_counter.get("New", 0)
        qualified_count = status_counter.get("Qualified", 0)
        lost_count = status_counter.get("Lost", 0)
        conversion_rate = (
            round((converted_count / total_leads) * 100.0, 1)
            if total_leads > 0
            else 0.0
        )

        return {
            "total_leads": total_leads,
            "new_leads": new_count,
            "qualified_leads": qualified_count,
            "converted_leads": converted_count,
            "lost_leads": lost_count,
            "conversion_rate": conversion_rate,
            "total_customers": self.repos.customers.count(),
            "total_conversations": self.repos.conversations.count(),
            "daily_trend": daily_trend,
            "monthly_trend": monthly_trend,
            "status_distribution": status_distribution,
            "service_distribution": service_distribution,
            "source_distribution": source_distribution,
        }

    def export_analytics_csv(self, report: dict[str, Any]) -> str:
        """Create a downloadable CSV summary report of CODENIXIA analytics."""
        buffer = io.StringIO()
        writer = csv.writer(buffer)

        writer.writerow(["CODENIXIA Analytics Report"])
        writer.writerow(["Metric", "Value"])
        writer.writerow(["Total Leads", report.get("total_leads", 0)])
        writer.writerow(["New Leads", report.get("new_leads", 0)])
        writer.writerow(["Qualified Leads", report.get("qualified_leads", 0)])
        writer.writerow(["Converted Leads", report.get("converted_leads", 0)])
        writer.writerow(["Lost Leads", report.get("lost_leads", 0)])
        writer.writerow(["Conversion Rate (%)", report.get("conversion_rate", 0.0)])
        writer.writerow(["Total Customers", report.get("total_customers", 0)])
        writer.writerow(["Total AI Conversations", report.get("total_conversations", 0)])

        writer.writerow([])
        writer.writerow(["Lead Status Distribution"])
        writer.writerow(["Status", "Count", "Share (%)"])
        for row in report.get("status_distribution", []):
            writer.writerow(
                [
                    sanitize_csv_cell(row["status"]),
                    row["count"],
                    row["share_pct"],
                ]
            )

        writer.writerow([])
        writer.writerow(["Service-wise Lead Distribution"])
        writer.writerow(["Service or Course", "Total Leads", "Converted", "Conversion Rate (%)"])
        for row in report.get("service_distribution", []):
            writer.writerow(
                [
                    sanitize_csv_cell(row["service"]),
                    row["count"],
                    row["converted"],
                    row["conversion_rate"],
                ]
            )

        writer.writerow([])
        writer.writerow(["Monthly Lead Trends"])
        writer.writerow(["Month", "New Leads", "Converted Leads"])
        for row in report.get("monthly_trend", []):
            writer.writerow(
                [sanitize_csv_cell(row["month"]), row["leads"], row["converted"]]
            )

        return buffer.getvalue()
