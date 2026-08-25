"""
CLI Commands for switch configuration automation (`noc config ...`).
"""

import click
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.config_job import ConfigBackup, ConfigTemplate
from app.models.device import Credential, Device
from app.services.netmiko_driver import NetmikoDriver


@click.group(name="config")
def config_group():
    """Automate network device configurations and backups."""


@config_group.command(name="templates")
def list_templates():
    """List all available Jinja2 configuration templates."""
    try:
        with SessionLocal() as db:
            templates = db.execute(select(ConfigTemplate).order_by(ConfigTemplate.name.asc())).scalars().all()
            if not templates:
                click.echo("No templates found in database. Seed defaults via UI or API.")
                return

            click.echo(f"\n{'ID':<5} {'Name':<35} {'Vendor':<15} {'Description':<30}")
            click.echo("-" * 85)
            for t in templates:
                click.echo(f"{t.id:<5} {t.name[:33]:<35} {t.vendor:<15} {(t.description or '')[:28]:<30}")
            click.echo(f"\nTotal: {len(templates)} templates.")
    except Exception as exc:
        click.echo(f"Database connection error: {exc}\nTip: Ensure PostgreSQL container is running (docker compose up -d) or configure DATABASE_SYNC_URL in .env", err=True)


@config_group.command(name="backup")
@click.argument("device_id", type=int)
def backup_device_config(device_id: int):
    """Retrieve and store running-configuration from a network switch."""
    with SessionLocal() as db:
        device = db.execute(select(Device).where(Device.id == device_id)).scalar_one_or_none()
        if not device:
            click.echo(f"Error: Device with ID {device_id} not found", err=True)
            return

        credential = None
        if device.credential_id:
            credential = db.execute(select(Credential).where(Credential.id == device.credential_id)).scalar_one_or_none()

        click.echo(f"Connecting to {device.hostname} ({device.ip_address}) over SSH...")
        driver = NetmikoDriver()
        try:
            config_text = driver.backup_running_config(device, credential)
            backup = ConfigBackup(
                device_id=device.id,
                config_text=config_text,
                backup_type="manual",
            )
            db.add(backup)
            db.commit()
            click.echo(f"Successfully retrieved running-config ({len(config_text.splitlines())} lines). Saved as Backup #{backup.id}.")
        except Exception as exc:
            click.echo(f"Backup failed: {exc}", err=True)


@config_group.command(name="push-raw")
@click.option("--device-id", required=True, type=int, help="Target device ID")
@click.option("--commands", required=True, type=str, help="Configuration commands string (separated by newline or ';')")
@click.option("--dry-run", is_flag=True, help="Preview commands without applying to device")
def push_raw_commands(device_id: int, commands: str, dry_run: bool):
    """Push raw configuration commands to a device."""
    with SessionLocal() as db:
        device = db.execute(select(Device).where(Device.id == device_id)).scalar_one_or_none()
        if not device:
            click.echo(f"Error: Device with ID {device_id} not found", err=True)
            return

        credential = None
        if device.credential_id:
            credential = db.execute(select(Credential).where(Credential.id == device.credential_id)).scalar_one_or_none()

        cmd_list = [c.strip() for c in commands.replace(";", "\n").splitlines() if c.strip()]
        click.echo(f"{'[DRY RUN] ' if dry_run else ''}Pushing {len(cmd_list)} commands to {device.hostname}...")

        driver = NetmikoDriver()
        result = driver.push_configuration(device, cmd_list, credential=credential, dry_run=dry_run)

        if result["status"] == "success":
            click.echo(f"Execution completed in {result['duration_ms']}ms.")
            click.echo(f"\n--- Output Log ---\n{result['output_log']}")
        else:
            click.echo(f"Execution failed: {result['error']}", err=True)
            if result.get("output_log"):
                click.echo(f"\n--- Output Log ---\n{result['output_log']}", err=True)
