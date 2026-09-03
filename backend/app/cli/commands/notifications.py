"""
CLI Commands for notifications (`noc notify ...`).
"""

import click

from app.models.engineer import Engineer
from app.models.ticket import Ticket
from app.services.email_service import EmailService


@click.group(name="notify")
def notify_group():
    """Manage and inspect notification channels."""


@click.command(name="status")
def check_status():
    """Check notification service status."""
    email_service = EmailService()
    click.echo(f"SMTP Configured: {email_service.is_configured}")
    click.echo(f"SMTP Host: {email_service.settings.SMTP_HOST or '(none)'}")
    click.echo(f"SMTP Port: {email_service.settings.SMTP_PORT}")


@click.command(name="test")
@click.option("--email", required=True, help="Recipient email address")
@click.option("--message", default="Hello from NOC Automation Platform!", help="Message body")
def send_test_message(email: str, message: str):
    """Send a test notification email to an engineer."""
    email_service = EmailService()
    click.echo(f"Sending test notification email to {email}...")
    ticket = Ticket(id=0, ticket_number="NOC-TEST-0001", title="Test Incident", priority="P1", description=message)
    engineer = Engineer(name="Test Engineer", email=email)
    res = email_service.sync_send_ticket_email_alert(ticket, engineer, reason="CLI Test Dispatch")
    click.echo(f"Result: {res}")


notify_group.add_command(check_status)
notify_group.add_command(send_test_message)
