"""Workflow automation orchestrator with execution status and error tracking."""

from __future__ import annotations

from typing import Any

from codenixia.db.repositories import AutomationLogRepository
from codenixia.services.activity_service import ActivityService
from codenixia.services.ai_service import AIService
from codenixia.services.email_service import EmailService
from codenixia.services.lead_service import LeadService
from codenixia.services.settings_service import SettingsService


class AutomationService:
    """Executes and tracks automated workflows across lead capture and follow-up."""

    def __init__(
        self,
        automation_logs: AutomationLogRepository,
        lead_service: LeadService,
        ai_service: AIService,
        email_service: EmailService,
        settings_service: SettingsService,
        activity: ActivityService | None = None,
    ) -> None:
        self.automation_logs = automation_logs
        self.lead_service = lead_service
        self.ai_service = ai_service
        self.email_service = email_service
        self.settings_service = settings_service
        self.activity = activity

    def _record_execution(
        self,
        lead: dict[str, Any],
        automation_type: str,
        status: str,
        message: str,
        error_details: str = "",
        recipient: str = "",
    ) -> dict[str, Any]:
        """Store an automation execution entry in MongoDB."""
        return self.automation_logs.create(
            {
                "lead_id": str(lead.get("id", "")),
                "lead_name": str(lead.get("name", "")),
                "lead_email": str(lead.get("email", "")),
                "automation_type": automation_type,
                "status": status,
                "message": message,
                "error_details": error_details,
                "recipient": recipient,
            }
        )

    def trigger_ai_summary(
        self, lead: dict[str, Any], actor: str = "Automation"
    ) -> dict[str, Any]:
        """Run AI summary generation for a lead and record execution outcome."""
        res = self.ai_service.summarize_lead(lead, actor=actor)
        if res.ok:
            self.lead_service.update_ai_summary(lead["id"], res.text)
            lead["ai_summary"] = res.text
            return self._record_execution(
                lead=lead,
                automation_type="AI Lead Summary",
                status="Success",
                message="Generated and saved Gemini lead summary.",
            )
        return self._record_execution(
            lead=lead,
            automation_type="AI Lead Summary",
            status="Failed",
            message="Could not generate AI lead summary.",
            error_details=res.error,
        )

    def trigger_admin_notification(
        self, lead: dict[str, Any], admin_email: str = ""
    ) -> dict[str, Any]:
        """Send admin lead notification email and record execution outcome."""
        biz = self.settings_service.get_business_settings()
        target_email = (admin_email or "").strip() or biz.get("support_email", "")
        result = self.email_service.send_admin_lead_notification(
            lead=lead,
            ai_summary=lead.get("ai_summary", ""),
            admin_email=target_email,
        )
        if result.ok:
            return self._record_execution(
                lead=lead,
                automation_type="Admin Email Notification",
                status="Success",
                message=f"Admin notification sent to {result.recipient}.",
                recipient=result.recipient,
            )
        return self._record_execution(
            lead=lead,
            automation_type="Admin Email Notification",
            status="Failed",
            message="Admin email notification failed.",
            error_details=result.error,
            recipient=result.recipient,
        )

    def trigger_customer_confirmation(self, lead: dict[str, Any]) -> dict[str, Any]:
        """Send customer confirmation email and record execution outcome."""
        biz = self.settings_service.get_business_settings()
        result = self.email_service.send_customer_confirmation(
            lead=lead,
            business_name=biz.get("business_name", "CODENIXIA"),
        )
        if result.ok:
            return self._record_execution(
                lead=lead,
                automation_type="Customer Confirmation Email",
                status="Success",
                message=f"Confirmation email sent to {result.recipient}.",
                recipient=result.recipient,
            )
        return self._record_execution(
            lead=lead,
            automation_type="Customer Confirmation Email",
            status="Failed",
            message="Customer confirmation email failed.",
            error_details=result.error,
            recipient=result.recipient,
        )

    def capture_lead_with_automation(
        self,
        name: str,
        email: str,
        phone: str = "",
        company: str = "",
        service_interest: str = "AI Business Automation",
        source: str = "Lead Capture Form",
        notes: str = "",
        actor: str = "Lead Capture Form",
    ) -> dict[str, Any]:
        """Create a lead and run the configured automation pipeline cleanly."""
        lead = self.lead_service.create_lead(
            name=name,
            email=email,
            phone=phone,
            company=company,
            service_interest=service_interest,
            source=source,
            status="New",
            notes=notes,
            actor=actor,
        )
        executions = self.run_lead_pipeline(lead, actor=actor)
        updated_lead = self.lead_service.get_lead(lead["id"]) or lead
        return {
            "lead": updated_lead,
            "executions": executions,
        }

    def run_lead_pipeline(
        self, lead: dict[str, Any], actor: str = "Automation"
    ) -> list[dict[str, Any]]:
        """Execute AI summary, admin alert, and customer confirmation per settings."""
        prefs = self.settings_service.get_automation_settings()
        executions: list[dict[str, Any]] = []

        if not prefs["automation_enabled"]:
            skipped = self._record_execution(
                lead=lead,
                automation_type="Lead Workflow Pipeline",
                status="Skipped",
                message="Automation pipeline is currently paused in Settings.",
            )
            executions.append(skipped)
            if self.activity:
                self.activity.log(
                    category="Automation",
                    action="Automation Pipeline Skipped",
                    details=f"Automation paused while capturing lead '{lead.get('name')}'.",
                    actor=actor,
                    status="Info",
                )
            return executions

        if prefs["auto_ai_summary"]:
            executions.append(self.trigger_ai_summary(lead, actor=actor))
        else:
            executions.append(
                self._record_execution(
                    lead=lead,
                    automation_type="AI Lead Summary",
                    status="Skipped",
                    message="AI lead summary automation disabled in Settings.",
                )
            )

        if prefs["auto_admin_email"]:
            executions.append(self.trigger_admin_notification(lead))
        else:
            executions.append(
                self._record_execution(
                    lead=lead,
                    automation_type="Admin Email Notification",
                    status="Skipped",
                    message="Admin email automation disabled in Settings.",
                )
            )

        if prefs["auto_customer_email"]:
            executions.append(self.trigger_customer_confirmation(lead))
        else:
            executions.append(
                self._record_execution(
                    lead=lead,
                    automation_type="Customer Confirmation Email",
                    status="Skipped",
                    message="Customer confirmation email disabled in Settings.",
                )
            )

        success_count = sum(1 for item in executions if item["status"] == "Success")
        failed_count = sum(1 for item in executions if item["status"] == "Failed")

        # Always record explicit Lead Activity Log entry for automation execution
        activity_log = self._record_execution(
            lead=lead,
            automation_type="Lead Activity Logging",
            status="Success",
            message=(
                f"Logged lead pipeline run ({success_count} succeeded, "
                f"{failed_count} failed)."
            ),
        )
        executions.append(activity_log)

        if self.activity:
            self.activity.log(
                category="Automation",
                action="Lead Automation Pipeline Executed",
                details=(
                    f"Lead '{lead.get('name')}': {success_count} actions succeeded, "
                    f"{failed_count} failed."
                ),
                actor=actor,
                status="Warning" if failed_count > 0 else "Success",
            )
        return executions

    def list_logs(
        self,
        status: str = "All",
        automation_type: str = "All",
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """List recorded automation execution logs."""
        return self.automation_logs.list_logs(
            status=status, automation_type=automation_type, limit=limit
        )

    def get_summary_metrics(self) -> dict[str, int]:
        """Compute counts of automation statuses for Automation Center KPIs."""
        total = self.automation_logs.count()
        success = self.automation_logs.count({"status": "Success"})
        failed = self.automation_logs.count({"status": "Failed"})
        skipped = self.automation_logs.count({"status": "Skipped"})
        return {
            "total": total,
            "success": success,
            "failed": failed,
            "skipped": skipped,
        }
