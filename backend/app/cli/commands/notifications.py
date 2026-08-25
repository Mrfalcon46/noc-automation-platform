"""
CLI Commands for WhatsApp notifications (`noc notify ...`).
"""

import asyncio

import click

from app.services.whatsapp import EvolutionAPIClient


@click.group(name="notify")
def notify_group():
    """Manage and inspect WhatsApp notification gateway."""


@notify_group.command(name="status")
def check_status():
    """Check Evolution API WhatsApp connection status."""
    client = EvolutionAPIClient()
    click.echo("Checking Evolution API instance status...")
    status_data = asyncio.run(client.get_connection_status())
    state = status_data.get("state", "unknown")
    instance = status_data.get("instance", "")
    click.echo(f"Instance: {instance}")
    click.echo(f"Connection State: {state.upper()}")


@notify_group.command(name="test")
@click.option("--phone", required=True, help="Recipient phone number (e.g. +15551234567)")
@click.option("--message", default="Hello from NOC Automation Platform!", help="Message body")
def send_test_message(phone: str, message: str):
    """Send a test WhatsApp message to an engineer."""
    client = EvolutionAPIClient()
    click.echo(f"Sending WhatsApp message to {phone}...")
    try:
        res = client.sync_send_text(phone, message)
        click.echo("Message successfully queued in Evolution API.")
        click.echo(f"Response: {res}")
    except Exception as exc:
        click.echo(f"Failed to send message: {exc}", err=True)
