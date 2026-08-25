"""
CLI Commands for managing alerts (`noc alerts ...`).
"""

import click
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.alert import Alert


@click.group(name="alerts")
def alerts_group():
    """Manage and inspect network alerts."""


@alerts_group.command(name="list")
@click.option("--status", default="active", help="Filter by status (active, acknowledged, cleared)")
@click.option("--limit", default=20, help="Maximum number of alerts to display")
def list_alerts(status: str, limit: int):
    """List network alerts from the database."""
    with SessionLocal() as db:
        query = select(Alert).where(Alert.status == status).order_by(Alert.last_triggered_at.desc()).limit(limit)
        alerts = db.execute(query).scalars().all()

        if not alerts:
            click.echo(f"No {status} alerts found.")
            return

        click.echo(f"\n{'ID':<6} {'Severity':<10} {'Status':<12} {'Rule':<30} {'LibreNMS ID':<12}")
        click.echo("-" * 75)
        for alert in alerts:
            click.echo(
                f"{alert.id:<6} {alert.severity.upper():<10} {alert.status:<12} {alert.rule_name[:28]:<30} {alert.librenms_alert_id:<12}"
            )
        click.echo(f"\nTotal: {len(alerts)} alerts shown.")
