import click

from app.cli.commands.alerts import alerts_group
from app.cli.commands.config import config_group
from app.cli.commands.devices import devices_group
from app.cli.commands.notifications import notify_group
from app.cli.commands.tickets import tickets_group


@click.group()
@click.version_option(version="0.2.0", prog_name="noc")
def cli():
    """NOC Automation Platform CLI tool."""
    pass


# Register subcommands
cli.add_command(alerts_group)
cli.add_command(devices_group)
cli.add_command(tickets_group)
cli.add_command(config_group)
cli.add_command(notify_group)


if __name__ == "__main__":
    cli()
