"""
Email Notification Service — SMTP Fallback Channel (Contract C8).

Provides fallback incident alert delivery when WhatsApp messages fail to dispatch
or are rejected by the gateway.
"""

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

from app.config import get_settings
from app.core.logging import get_logger
from app.models.engineer import Engineer
from app.models.ticket import Ticket

logger = get_logger("email_service")


class EmailService:
    """SMTP email service for incident alert delivery and fallback notifications."""

    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def is_configured(self) -> bool:
        """Check if SMTP server is configured."""
        return bool(self.settings.SMTP_HOST and self.settings.SMTP_HOST.strip())

    def _build_email_message(
        self,
        ticket: Ticket,
        engineer: Engineer,
        reason: str = "WhatsApp Notification Fallback",
    ) -> MIMEMultipart:
        """Construct structured HTML and plain-text email for incident alerting."""
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"[{ticket.priority}] NOC Alert: #{ticket.id} ({ticket.ticket_number}) - {ticket.title}"
        msg["From"] = self.settings.SMTP_FROM_EMAIL
        msg["To"] = engineer.email

        device_name = f"{ticket.device.hostname} ({ticket.device.ip_address})" if ticket.device else "Network Infrastructure"

        text_content = f"""*** NOC INCIDENT NOTIFICATION ***
Priority: {ticket.priority}
Ticket: #{ticket.id} ({ticket.ticket_number})
Title: {ticket.title}
Device: {device_name}
Assigned Engineer: {engineer.name}
Trigger Reason: {reason}

Description:
{ticket.description or 'No details provided'}

This is an automated fallback notification sent because primary WhatsApp delivery was unavailable.
Please log in to the NOC Automation Platform to acknowledge and remediate.
"""

        html_content = f"""
        <html>
        <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; color: #1e293b; line-height: 1.5; padding: 20px;">
          <div style="max-width: 600px; margin: 0 auto; border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden;">
            <div style="background-color: {'#ef4444' if ticket.priority == 'P1' else '#f59e0b'}; color: white; padding: 16px 20px;">
              <h2 style="margin: 0; font-size: 1.25rem;">NOC Incident Alert — {ticket.priority}</h2>
              <p style="margin: 4px 0 0 0; font-size: 0.875rem; opacity: 0.9;">Notice: {reason}</p>
            </div>
            <div style="padding: 20px;">
              <table style="width: 100%; border-collapse: collapse; margin-bottom: 20px;">
                <tr><td style="padding: 6px 0; color: #64748b; font-size: 0.875rem; width: 140px;"><strong>Ticket Number:</strong></td><td style="font-family: monospace; font-size: 0.95rem;">#{ticket.id} ({ticket.ticket_number})</td></tr>
                <tr><td style="padding: 6px 0; color: #64748b; font-size: 0.875rem;"><strong>Priority:</strong></td><td><strong>{ticket.priority}</strong></td></tr>
                <tr><td style="padding: 6px 0; color: #64748b; font-size: 0.875rem;"><strong>Device:</strong></td><td>{device_name}</td></tr>
                <tr><td style="padding: 6px 0; color: #64748b; font-size: 0.875rem;"><strong>Assigned To:</strong></td><td>{engineer.name}</td></tr>
              </table>
              <div style="background-color: #f8fafc; border-left: 4px solid #3b82f6; padding: 12px 16px; margin-bottom: 20px;">
                <strong style="display: block; margin-bottom: 4px; font-size: 0.875rem; color: #334155;">Description:</strong>
                <p style="margin: 0; font-size: 0.875rem; white-space: pre-wrap;">{ticket.description or 'No details provided'}</p>
              </div>
              <p style="font-size: 0.8rem; color: #94a3b8; margin-top: 24px; border-top: 1px solid #f1f5f9; padding-top: 12px;">
                This automated email was triggered because WhatsApp delivery failed or was unavailable for your mobile number.
              </p>
            </div>
          </div>
        </body>
        </html>
        """

        msg.attach(MIMEText(text_content, "plain"))
        msg.attach(MIMEText(html_content, "html"))
        return msg

    def sync_send_ticket_email_alert(
        self,
        ticket: Ticket,
        engineer: Engineer,
        reason: str = "WhatsApp Notification Fallback",
    ) -> dict[str, Any]:
        """Synchronously send email alert using standard smtplib (used in Celery workers)."""
        if not self.is_configured:
            logger.info("SMTP_HOST not configured. Email fallback skipped.")
            return {"status": "skipped", "reason": "SMTP not configured"}

        if not engineer.email or "@" not in engineer.email:
            logger.warning(f"Engineer {engineer.name} has no valid email address. Skipping email fallback.")
            return {"status": "skipped", "reason": "Invalid engineer email"}

        msg = self._build_email_message(ticket, engineer, reason)

        try:
            if self.settings.SMTP_PORT == 465:
                # SSL
                with smtplib.SMTP_SSL(self.settings.SMTP_HOST, self.settings.SMTP_PORT, timeout=10) as server:
                    if self.settings.SMTP_USER and self.settings.SMTP_PASSWORD:
                        server.login(self.settings.SMTP_USER, self.settings.SMTP_PASSWORD)
                    server.send_message(msg)
            else:
                # Standard / STARTTLS
                with smtplib.SMTP(self.settings.SMTP_HOST, self.settings.SMTP_PORT, timeout=10) as server:
                    if self.settings.SMTP_USE_TLS:
                        server.starttls()
                    if self.settings.SMTP_USER and self.settings.SMTP_PASSWORD:
                        server.login(self.settings.SMTP_USER, self.settings.SMTP_PASSWORD)
                    server.send_message(msg)

            logger.info(f"Fallback email successfully sent to {engineer.email} for Ticket {ticket.ticket_number}")
            return {"status": "sent", "recipient": engineer.email}

        except Exception as exc:
            logger.error(f"Failed to send email alert to {engineer.email}: {exc}")
            return {"status": "error", "error": str(exc)}
