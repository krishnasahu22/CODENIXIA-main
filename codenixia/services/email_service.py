"""SMTP email service for admin alerts and customer confirmation messages."""

from __future__ import annotations

import html
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any, Callable

from codenixia.config.settings import AppConfig
from codenixia.services.validation import validate_email


@dataclass(frozen=True)
class EmailResult:
    """Structured result for every email delivery attempt."""

    ok: bool
    recipient: str
    subject: str
    error: str = ""


class EmailService:
    """Sends real SMTP emails with clear diagnostics and error tracking."""

    def __init__(
        self,
        config: AppConfig,
        smtp_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.config = config
        self._smtp_factory = smtp_factory

    @property
    def is_configured(self) -> bool:
        return self.config.is_smtp_configured

    def _open_smtp(self) -> Any:
        host = self.config.smtp_host.strip()
        port = self.config.smtp_port
        if self._smtp_factory is not None:
            return self._smtp_factory(host, port, timeout=15)
        if port == 465:
            return smtplib.SMTP_SSL(host, port, timeout=15)
        server = smtplib.SMTP(host, port, timeout=15)
        if self.config.smtp_use_tls:
            server.ehlo()
            server.starttls()
            server.ehlo()
        return server

    def send_email(
        self,
        to_email: str,
        subject: str,
        plain_body: str,
        html_body: str | None = None,
    ) -> EmailResult:
        """Send an email via configured SMTP settings."""
        clean_recipient = (to_email or "").strip()
        if not self.is_configured:
            return EmailResult(
                ok=False,
                recipient=clean_recipient,
                subject=subject,
                error=(
                    "SMTP is not configured. Set SMTP_HOST and SMTP_FROM_EMAIL in .env "
                    "to send real emails."
                ),
            )
        try:
            clean_recipient = validate_email(clean_recipient, "Recipient email")
        except Exception as exc:
            return EmailResult(
                ok=False,
                recipient=clean_recipient,
                subject=subject,
                error=str(exc),
            )

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"{self.config.smtp_from_name} <{self.config.smtp_from_email}>"
        msg["To"] = clean_recipient
        msg.set_content(plain_body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")

        try:
            with self._open_smtp() as server:
                if self.config.smtp_username and self.config.smtp_password:
                    server.login(self.config.smtp_username, self.config.smtp_password)
                server.send_message(msg)
            return EmailResult(ok=True, recipient=clean_recipient, subject=subject)
        except (smtplib.SMTPException, OSError, TimeoutError) as exc:
            return EmailResult(
                ok=False,
                recipient=clean_recipient,
                subject=subject,
                error=f"SMTP delivery failed: {exc}",
            )
        except Exception as exc:
            return EmailResult(
                ok=False,
                recipient=clean_recipient,
                subject=subject,
                error=f"Unexpected email error: {exc}",
            )

    def send_admin_lead_notification(
        self,
        lead: dict[str, Any],
        ai_summary: str = "",
        admin_email: str = "",
    ) -> EmailResult:
        """Notify the business administrator when a new lead is captured."""
        target = (
            (admin_email or "").strip()
            or self.config.admin_notification_email
            or self.config.smtp_from_email
        )
        name = lead.get("name", "Unknown")
        email = lead.get("email", "")
        service = lead.get("service_interest", "General Inquiry")
        company = lead.get("company") or "Not specified"
        phone = lead.get("phone") or "Not specified"
        notes = lead.get("notes") or "No additional notes provided."

        subject = f"[CODENIXIA] New Lead Captured: {name} ({service})"
        plain_body = (
            f"A new lead has been captured in CODENIXIA.\n\n"
            f"Name: {name}\n"
            f"Email: {email}\n"
            f"Phone: {phone}\n"
            f"Company: {company}\n"
            f"Service / Course: {service}\n"
            f"Source: {lead.get('source', 'Lead Capture Form')}\n"
            f"Notes: {notes}\n\n"
            f"AI Lead Summary:\n{ai_summary or 'Not generated yet.'}\n"
        )
        html_body = f"""
        <div style="font-family:Segoe UI,Arial,sans-serif;max-width:600px;margin:auto;border:1px solid #E2E8F0;border-radius:10px;overflow:hidden;">
          <div style="background:#0F274D;color:#FFFFFF;padding:18px 24px;">
            <h2 style="margin:0;font-size:18px;">CODENIXIA – New Lead Notification</h2>
            <p style="margin:4px 0 0;font-size:12px;color:#BFDBFE;">Intelligent Business. Automated Operations.</p>
          </div>
          <div style="padding:20px 24px;color:#0F172A;">
            <p style="margin-top:0;">A new prospect submitted an inquiry:</p>
            <table style="width:100%;border-collapse:collapse;font-size:14px;">
              <tr><td style="padding:6px 0;color:#64748B;">Name</td><td style="padding:6px 0;font-weight:600;">{html.escape(str(name))}</td></tr>
              <tr><td style="padding:6px 0;color:#64748B;">Email</td><td style="padding:6px 0;">{html.escape(str(email))}</td></tr>
              <tr><td style="padding:6px 0;color:#64748B;">Phone</td><td style="padding:6px 0;">{html.escape(str(phone))}</td></tr>
              <tr><td style="padding:6px 0;color:#64748B;">Company</td><td style="padding:6px 0;">{html.escape(str(company))}</td></tr>
              <tr><td style="padding:6px 0;color:#64748B;">Interest</td><td style="padding:6px 0;font-weight:600;color:#1D4ED8;">{html.escape(str(service))}</td></tr>
            </table>
            <div style="margin-top:16px;padding:12px;background:#EFF6FF;border-left:4px solid #2563EB;border-radius:4px;">
              <strong style="font-size:13px;color:#1E3A8A;">AI Lead Summary</strong>
              <p style="margin:6px 0 0;font-size:13px;">{html.escape(ai_summary or 'Not generated yet.')}</p>
            </div>
          </div>
        </div>
        """
        return self.send_email(target, subject, plain_body, html_body)

    def send_customer_confirmation(
        self,
        lead: dict[str, Any],
        business_name: str = "CODENIXIA",
    ) -> EmailResult:
        """Send an automatic submission confirmation email to the prospective customer."""
        name = lead.get("name", "Valued Prospect")
        recipient = lead.get("email", "")
        service = lead.get("service_interest", "our services")

        subject = f"Thank you for contacting {business_name}!"
        plain_body = (
            f"Hello {name},\n\n"
            f"Thank you for reaching out to {business_name} regarding '{service}'.\n"
            "We have received your details and our team will review your request shortly.\n\n"
            f"Best regards,\n{business_name} Team\nIntelligent Business. Automated Operations."
        )
        html_body = f"""
        <div style="font-family:Segoe UI,Arial,sans-serif;max-width:600px;margin:auto;border:1px solid #E2E8F0;border-radius:10px;overflow:hidden;">
          <div style="background:#0F274D;color:#FFFFFF;padding:18px 24px;">
            <h2 style="margin:0;font-size:18px;">{html.escape(business_name)}</h2>
            <p style="margin:4px 0 0;font-size:12px;color:#BFDBFE;">Intelligent Business. Automated Operations.</p>
          </div>
          <div style="padding:20px 24px;color:#0F172A;">
            <p style="margin-top:0;">Hello <strong>{html.escape(str(name))}</strong>,</p>
            <p>Thank you for submitting your inquiry regarding <strong>{html.escape(str(service))}</strong>.</p>
            <p>Our team has logged your request and will get back to you with tailored next steps shortly.</p>
            <p style="margin-bottom:0;color:#475569;font-size:13px;">Best regards,<br><strong>{html.escape(business_name)} Team</strong></p>
          </div>
        </div>
        """
        return self.send_email(recipient, subject, plain_body, html_body)

    def test_connection(self) -> tuple[bool, str]:
        """Verify SMTP server handshake and authentication without sending spam."""
        if not self.is_configured:
            return (
                False,
                "SMTP is not configured. Set SMTP_HOST and SMTP_FROM_EMAIL in .env.",
            )
        try:
            with self._open_smtp() as server:
                if self.config.smtp_username and self.config.smtp_password:
                    server.login(self.config.smtp_username, self.config.smtp_password)
                server.noop()
            return True, f"SMTP server '{self.config.smtp_host}:{self.config.smtp_port}' responded successfully."
        except Exception as exc:
            return False, f"SMTP connection check failed: {exc}"
