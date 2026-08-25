"""
CLI Commands for managing network devices (`noc devices ...`).
"""

import click
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.device import Device
from app.services.device_sync import DeviceSyncService


@click.group(name="devices")
def devices_group():
    """Manage and inspect network inventory."""


@devices_group.command(name="list")
@click.option("--vendor", default=None, help="Filter by vendor (cisco_ios, arista_eos, etc.)")
@click.option("--status", default=None, help="Filter by status (active, down)")
@click.option("--limit", default=50, help="Maximum number of devices to display")
def list_devices(vendor: str, status: str, limit: int):
    """List network devices in inventory."""
    with SessionLocal() as db:
        query = select(Device).order_by(Device.hostname.asc())
        if vendor:
            query = query.where(Device.vendor == vendor)
        if status:
            query = query.where(Device.status == status)
        query = query.limit(limit)
        devices = db.execute(query).scalars().all()

        if not devices:
            click.echo("No devices found matching criteria.")
            return

        click.echo(f"\n{'ID':<5} {'Hostname':<25} {'IP Address':<18} {'Vendor':<15} {'Status':<10}")
        click.echo("-" * 75)
        for d in devices:
            click.echo(f"{d.id:<5} {d.hostname:<25} {d.ip_address:<18} {d.vendor:<15} {d.status:<10}")
        click.echo(f"\nTotal: {len(devices)} devices.")


@devices_group.command(name="sync")
def sync_devices():
    """Trigger synchronous device sync from LibreNMS."""
    click.echo("Synchronizing device inventory from LibreNMS...")
    with SessionLocal() as db:
        try:
            syncer = DeviceSyncService()
            created, updated = syncer.sync_devices(db)
            click.echo(f"Sync complete: {created} devices created, {updated} updated.")
        except Exception as exc:
            click.echo(f"Device sync failed: {exc}", err=True)
