"""
Tickets REST API Endpoints.

  GET  /api/v1/tickets/stats/summary        → Incident metrics summary for dashboard
  GET  /api/v1/tickets                      → List tickets with filtering and pagination
  POST /api/v1/tickets                      → Create a manual ticket
  GET  /api/v1/tickets/{id}                 → Get ticket details with comments & assignments
  PUT  /api/v1/tickets/{id}                 → Update ticket status/priority
  POST /api/v1/tickets/{id}/comments        → Add a work note or comment
  POST /api/v1/tickets/{id}/assign          → Assign / reassign engineer
"""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_db, require_role
from app.models.engineer import Engineer
from app.models.ticket import Ticket, TicketAssignment, TicketComment
from app.models.user import User, UserRole
from app.schemas.ticket import (
    TicketAssignmentCreate,
    TicketCommentCreate,
    TicketCommentResponse,
    TicketCreate,
    TicketResponse,
    TicketUpdate,
)

router = APIRouter()


@router.get("/stats/summary")
async def get_ticket_summary(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Aggregate ticket counts by status and priority for the dashboard (M-13: single query)."""
    row = (
        await db.execute(
            select(
                func.count(Ticket.id).label("total"),
                func.sum(case((Ticket.status == "open", 1), else_=0)).label("open"),
                func.sum(case((Ticket.status == "assigned", 1), else_=0)).label("assigned"),
                func.sum(case((Ticket.status == "in_progress", 1), else_=0)).label("in_progress"),
                func.sum(case((Ticket.status == "resolved", 1), else_=0)).label("resolved"),
                func.sum(case((Ticket.status == "closed", 1), else_=0)).label("closed"),
                func.sum(
                    case(
                        (
                            and_(
                                Ticket.priority == "P1",
                                Ticket.status.in_(["open", "assigned", "in_progress"]),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ).label("p1_active"),
            )
        )
    ).one()

    return {
        "total": row.total or 0,
        "open": row.open or 0,
        "assigned": row.assigned or 0,
        "in_progress": row.in_progress or 0,
        "resolved": row.resolved or 0,
        "closed": row.closed or 0,
        "p1_active": row.p1_active or 0,
    }


@router.get("", response_model=list[TicketResponse])
async def list_tickets(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    status: str | None = Query(None, description="Filter by status (open, assigned, in_progress, resolved, closed)"),
    priority: str | None = Query(None, description="Filter by priority (P1, P2, P3, P4)"),
    device_id: int | None = Query(None, description="Filter by device ID"),
    engineer_id: int | None = Query(None, description="Filter by assigned engineer ID"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
):
    """List tickets with filtering and eager-loaded relations."""
    query = (
        select(Ticket)
        .options(
            selectinload(Ticket.comments),
            selectinload(Ticket.assignments).selectinload(TicketAssignment.engineer),
        )
        .order_by(Ticket.created_at.desc())
    )

    if status:
        query = query.where(Ticket.status == status)
    if priority:
        query = query.where(Ticket.priority == priority)
    if device_id:
        query = query.where(Ticket.device_id == device_id)
    if engineer_id:
        query = query.join(Ticket.assignments).where(TicketAssignment.engineer_id == engineer_id).distinct()

    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    return result.scalars().all()


@router.post("", response_model=TicketResponse, status_code=status.HTTP_201_CREATED)
async def create_ticket(
    payload: TicketCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Create a new ticket manually (M-3: retries on ticket-number race)."""
    year = datetime.now(timezone.utc).year
    prefix = f"NOC-{year}-"
    now = datetime.now(timezone.utc)
    initial_status = "assigned" if payload.engineer_id else "open"

    last_error: Exception | None = None
    ticket: Ticket | None = None

    # ticket_number is UNIQUE in the DB — retry on constraint violation
    for attempt in range(5):
        count = await db.scalar(
            select(func.count(Ticket.id)).where(Ticket.ticket_number.like(f"{prefix}%"))
        ) or 0
        ticket_number = f"{prefix}{count + 1 + attempt:04d}"

        ticket = Ticket(
            ticket_number=ticket_number,
            title=payload.title,
            description=payload.description,
            priority=payload.priority,
            status=initial_status,
            notification_status="pending",
            device_id=payload.device_id,
            alert_id=payload.alert_id,
            created_by_id=current_user.id,
            created_at=now,
            updated_at=now,
        )
        db.add(ticket)
        try:
            await db.flush()  # populates ticket.id
            break
        except IntegrityError as exc:
            last_error = exc
            await db.rollback()
            ticket = None

    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Could not allocate a unique ticket number: {last_error}",
        )

    if payload.engineer_id:
        db.add(
            TicketAssignment(
                ticket_id=ticket.id,
                engineer_id=payload.engineer_id,
                assigned_by_id=current_user.id,
                assignment_reason="Manual Creation Dispatch",
                assigned_at=now,
            )
        )
        try:
            from app.tasks.notification_tasks import dispatch_incident_notification
            dispatch_incident_notification.delay(ticket.id)
        except Exception:
            pass

    db.add(
        TicketComment(
            ticket_id=ticket.id,
            author_id=current_user.id,
            comment=f"Ticket created by {current_user.full_name or current_user.email}",
            is_internal=False,
            created_at=now,
        )
    )
    await db.flush()
    await db.commit()

    reloaded = await db.execute(
        select(Ticket)
        .options(
            selectinload(Ticket.comments),
            selectinload(Ticket.assignments).selectinload(TicketAssignment.engineer),
        )
        .where(Ticket.id == ticket.id)
    )
    return reloaded.scalar_one()


@router.get("/{ticket_id}", response_model=TicketResponse)
async def get_ticket(
    ticket_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Get single ticket details with all comments and assignment records."""
    query = (
        select(Ticket)
        .options(
            selectinload(Ticket.comments),
            selectinload(Ticket.assignments).selectinload(TicketAssignment.engineer),
        )
        .where(Ticket.id == ticket_id)
    )
    result = await db.execute(query)
    ticket = result.scalar_one_or_none()

    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ticket with ID {ticket_id} not found",
        )
    return ticket


@router.put("/{ticket_id}", response_model=TicketResponse)
async def update_ticket(
    ticket_id: int,
    payload: TicketUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Update ticket status, priority, or metadata (M-4: RBAC enforced)."""
    query = select(Ticket).where(Ticket.id == ticket_id)
    result = await db.execute(query)
    ticket = result.scalar_one_or_none()

    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ticket with ID {ticket_id} not found",
        )

    now = datetime.now(timezone.utc)
    old_status = ticket.status

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(ticket, field, value)

    ticket.updated_at = now

    if payload.status and payload.status != old_status:
        if payload.status == "resolved" and not ticket.resolved_at:
            ticket.resolved_at = now
        elif payload.status == "closed" and not ticket.closed_at:
            ticket.closed_at = now

        # Add status change comment
        comment = TicketComment(
            ticket_id=ticket.id,
            author_id=current_user.id,
            comment=f"Status changed from '{old_status}' to '{payload.status}' by {current_user.full_name or current_user.email}",
            is_internal=False,
            created_at=now,
        )
        db.add(comment)

    await db.flush()
    await db.commit()
    reloaded = await db.execute(
        select(Ticket)
        .options(
            selectinload(Ticket.comments),
            selectinload(Ticket.assignments).selectinload(TicketAssignment.engineer),
        )
        .where(Ticket.id == ticket.id)
    )
    return reloaded.scalar_one()


@router.post("/{ticket_id}/comments", response_model=TicketCommentResponse, status_code=status.HTTP_201_CREATED)
async def add_ticket_comment(
    ticket_id: int,
    payload: TicketCommentCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Add a comment or work note to a ticket (M-4: RBAC enforced)."""
    ticket = await db.scalar(select(Ticket).where(Ticket.id == ticket_id))
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")

    now = datetime.now(timezone.utc)
    comment = TicketComment(
        ticket_id=ticket_id,
        author_id=current_user.id,
        comment=payload.comment,
        is_internal=payload.is_internal,
        created_at=now,
    )
    db.add(comment)
    ticket.updated_at = now
    await db.flush()
    await db.commit()
    await db.refresh(comment)
    return comment


@router.post("/{ticket_id}/assign", response_model=TicketResponse)
async def assign_ticket_engineer(
    ticket_id: int,
    payload: TicketAssignmentCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Assign or reassign an engineer to a ticket."""
    ticket = await db.scalar(select(Ticket).where(Ticket.id == ticket_id))
    if not ticket:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")

    now = datetime.now(timezone.utc)

    # Support unassigning engineer when engineer_id is None or 0
    if not payload.engineer_id or payload.engineer_id <= 0:
        ticket.status = "open"
        ticket.updated_at = now
        comment = TicketComment(
            ticket_id=ticket_id,
            author_id=current_user.id,
            comment=f"Ticket unassigned by {current_user.full_name or current_user.email}",
            is_internal=False,
            created_at=now,
        )
        db.add(comment)
        await db.flush()
        await db.commit()
        reloaded = await db.execute(
            select(Ticket)
            .options(
                selectinload(Ticket.comments),
                selectinload(Ticket.assignments).selectinload(TicketAssignment.engineer),
            )
            .where(Ticket.id == ticket_id)
        )
        return reloaded.scalar_one()

    engineer = await db.scalar(select(Engineer).where(Engineer.id == payload.engineer_id))
    if not engineer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engineer not found")

    assignment = TicketAssignment(
        ticket_id=ticket_id,
        engineer_id=engineer.id,
        assigned_by_id=current_user.id,
        assignment_reason=payload.assignment_reason or "Manual Assignment",
        assigned_at=now,
    )
    db.add(assignment)

    if ticket.status == "open":
        ticket.status = "assigned"
    ticket.updated_at = now

    comment = TicketComment(
        ticket_id=ticket_id,
        author_id=current_user.id,
        comment=f"Ticket assigned to {engineer.name} (Tier {engineer.tier}) by {current_user.full_name or current_user.email}",
        is_internal=False,
        created_at=now,
    )
    db.add(comment)
    await db.flush()
    await db.commit()

    # Dispatch notification to assigned engineer
    try:
        from app.tasks.notification_tasks import dispatch_incident_notification
        dispatch_incident_notification.delay(ticket.id)
    except Exception:
        pass

    reloaded = await db.execute(
        select(Ticket)
        .options(
            selectinload(Ticket.comments),
            selectinload(Ticket.assignments).selectinload(TicketAssignment.engineer),
        )
        .where(Ticket.id == ticket_id)
    )
    return reloaded.scalar_one()
