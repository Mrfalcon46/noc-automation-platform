"""
CLI Commands for managing incident tickets (`noc tickets ...`).
"""

import click
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.ticket import Ticket
from app.services.ticket_service import TicketService


@click.group(name="tickets")
def tickets_group():
    """Manage and inspect incident tickets."""


@tickets_group.command(name="list")
@click.option("--status", default=None, help="Filter by status (open, assigned, in_progress, resolved, closed)")
@click.option("--priority", default=None, help="Filter by priority (P1, P2, P3, P4)")
@click.option("--limit", default=20, help="Maximum number of tickets to display")
def list_tickets(status: str, priority: str, limit: int):
    """List incident tickets from the database."""
    with SessionLocal() as db:
        query = select(Ticket).order_by(Ticket.created_at.desc())
        if status:
            query = query.where(Ticket.status == status)
        if priority:
            query = query.where(Ticket.priority == priority)
        query = query.limit(limit)

        tickets = db.execute(query).scalars().all()

        if not tickets:
            click.echo("No tickets found matching criteria.")
            return

        click.echo(f"\n{'Ticket #':<16} {'Priority':<10} {'Status':<14} {'Title':<35}")
        click.echo("-" * 75)
        for t in tickets:
            click.echo(f"{t.ticket_number:<16} {t.priority:<10} {t.status:<14} {t.title[:33]:<35}")
        click.echo(f"\nTotal: {len(tickets)} tickets.")


@tickets_group.command(name="assign")
@click.argument("ticket_id", type=int)
@click.option("--engineer-id", required=True, type=int, help="Target engineer ID")
@click.option("--reason", default="CLI Reassignment", help="Reason for assignment")
def assign_ticket(ticket_id: int, engineer_id: int, reason: str):
    """Assign an engineer to a ticket."""
    with SessionLocal() as db:
        ticket = db.execute(select(Ticket).where(Ticket.id == ticket_id)).scalar_one_or_none()
        if not ticket:
            click.echo(f"Error: Ticket with ID {ticket_id} not found", err=True)
            return

        try:
            service = TicketService()
            service.assign_ticket(db, ticket, engineer_id=engineer_id, reason=reason)
            click.echo(f"Ticket {ticket.ticket_number} successfully assigned to Engineer #{engineer_id}.")
        except Exception as exc:
            click.echo(f"Assignment failed: {exc}", err=True)
