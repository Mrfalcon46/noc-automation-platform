"""
Engineers, Sites, and Assignment Rules REST API Endpoints.

  GET    /api/v1/engineers            → List engineers with status/tier filters
  POST   /api/v1/engineers            → Onboard an engineer
  GET    /api/v1/engineers/{id}       → Get engineer details
  PUT    /api/v1/engineers/{id}       → Update engineer profile / on-call status
  DELETE /api/v1/engineers/{id}       → Delete engineer
  POST   /api/v1/engineers/import-csv → Bulk import engineers from CSV
  GET    /api/v1/engineers/sites      → List sites / datacenters
  POST   /api/v1/engineers/sites      → Create a new site
  GET    /api/v1/engineers/rules      → List assignment rules
  POST   /api/v1/engineers/rules      → Create an assignment rule
  PUT    /api/v1/engineers/rules/{id} → Update assignment rule
  DELETE /api/v1/engineers/rules/{id} → Delete assignment rule
"""

import csv
import io
import secrets as crypto_secrets
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_role
from app.core.security import hash_password
from app.models.engineer import AssignmentRule, Engineer, Site
from app.models.ticket import Ticket, TicketAssignment
from app.models.user import User, UserRole
from app.schemas.engineer import (
    AssignmentRuleCreate,
    AssignmentRuleResponse,
    AssignmentRuleUpdate,
    EngineerCreate,
    EngineerResponse,
    EngineerUpdate,
    SiteCreate,
    SiteResponse,
)

router = APIRouter()


def get_active_tickets_subquery():
    """Build subquery for counting active (assigned, in_progress) tickets per engineer based on latest assignment."""
    latest_assignment_subq = (
        select(
            TicketAssignment.ticket_id,
            func.max(TicketAssignment.id).label("max_id"),
        )
        .group_by(TicketAssignment.ticket_id)
        .subquery()
    )

    return (
        select(
            TicketAssignment.engineer_id,
            func.count(Ticket.id).label("active_count"),
        )
        .join(latest_assignment_subq, TicketAssignment.id == latest_assignment_subq.c.max_id)
        .join(Ticket, TicketAssignment.ticket_id == Ticket.id)
        .where(Ticket.status.in_(["assigned", "in_progress"]))
        .group_by(TicketAssignment.engineer_id)
        .subquery()
    )


# ── Sites ────────────────────────────────────────────────────────
@router.get("/sites", response_model=list[SiteResponse])
async def list_sites(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """List all registered network sites / datacenters."""
    result = await db.execute(select(Site).order_by(Site.name.asc()))
    return result.scalars().all()


@router.post("/sites", response_model=SiteResponse, status_code=status.HTTP_201_CREATED)
async def create_site(
    payload: SiteCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Create a new network site."""
    existing = await db.scalar(
        select(Site).where((Site.code == payload.code) | (Site.name == payload.name))
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Site with code '{payload.code}' or name '{payload.name}' already exists",
        )

    site = Site(name=payload.name, code=payload.code, address=payload.address)
    db.add(site)
    await db.flush()
    await db.commit()
    await db.refresh(site)
    return site


# ── Assignment Rules ─────────────────────────────────────────────
@router.get("/rules", response_model=list[AssignmentRuleResponse])
async def list_assignment_rules(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """List all automated ticket assignment rules ordered by priority."""
    result = await db.execute(
        select(AssignmentRule).order_by(AssignmentRule.priority.asc(), AssignmentRule.id.asc())
    )
    return result.scalars().all()


@router.post("/rules", response_model=AssignmentRuleResponse, status_code=status.HTTP_201_CREATED)
async def create_assignment_rule(
    payload: AssignmentRuleCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Create an automated ticket assignment rule."""
    rule = AssignmentRule(**payload.model_dump())
    db.add(rule)
    await db.flush()
    await db.commit()
    await db.refresh(rule)
    return rule


@router.put("/rules/{rule_id}", response_model=AssignmentRuleResponse)
async def update_assignment_rule(
    rule_id: int,
    payload: AssignmentRuleUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Update an assignment rule."""
    rule = await db.scalar(select(AssignmentRule).where(AssignmentRule.id == rule_id))
    if not rule:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(rule, field, value)

    await db.flush()
    await db.commit()
    await db.refresh(rule)
    return rule


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_assignment_rule(
    rule_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Delete an assignment rule."""
    rule = await db.scalar(select(AssignmentRule).where(AssignmentRule.id == rule_id))
    if not rule:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")

    await db.delete(rule)
    await db.flush()
    await db.commit()


# ── Engineers CRUD & CSV Import ──────────────────────────────────
@router.get("", response_model=list[EngineerResponse])
async def list_engineers(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    tier: int | None = Query(None, description="Filter by tier (1, 2, 3)"),
    is_active: bool | None = Query(None, description="Filter active status"),
    is_on_call: bool | None = Query(None, description="Filter on-call status"),
    site_id: int | None = Query(None, description="Filter by assigned site ID"),
):
    """List NOC engineers with filters and real-time active ticket counts."""
    active_subq = get_active_tickets_subquery()

    query = (
        select(
            Engineer,
            func.coalesce(active_subq.c.active_count, 0).label("active_tickets_count"),
        )
        .outerjoin(active_subq, Engineer.id == active_subq.c.engineer_id)
        .order_by(Engineer.name.asc())
    )

    if tier is not None:
        query = query.where(Engineer.tier == tier)
    if is_active is not None:
        query = query.where(Engineer.is_active == is_active)
    if is_on_call is not None:
        query = query.where(Engineer.is_on_call == is_on_call)
    if site_id is not None:
        query = query.where(Engineer.site_id == site_id)

    result = await db.execute(query)
    rows = result.all()

    engineers_out: list[EngineerResponse] = []
    for engineer, count in rows:
        resp = EngineerResponse.model_validate(engineer)
        resp.active_tickets_count = count
        engineers_out.append(resp)

    return engineers_out


@router.post("", response_model=EngineerResponse, status_code=status.HTTP_201_CREATED)
async def create_engineer(
    payload: EngineerCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Onboard a new engineer to the roster and automatically provision their system login credentials."""
    existing = await db.scalar(select(Engineer).where(Engineer.email == payload.email))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An engineer with email '{payload.email}' already exists",
        )

    # 1. Determine role and password
    plain_password = payload.password
    if not plain_password or not plain_password.strip():
        # Generate random secure 12-char password
        plain_password = "Noc!" + crypto_secrets.token_urlsafe(8)

    user_role = UserRole.ENGINEER
    try:
        user_role = UserRole(payload.role.lower())
    except ValueError:
        user_role = UserRole.ENGINEER

    # 2. Provision or update User login account
    user = await db.scalar(select(User).where(User.email == payload.email))
    if not user:
        user = User(
            email=payload.email,
            full_name=payload.name,
            hashed_password=hash_password(plain_password),
            role=user_role,
            is_active=True,
        )
        db.add(user)
    else:
        user.role = user_role
        user.hashed_password = hash_password(plain_password)
        user.is_active = True
        user.token_version += 1

    # 3. Create Engineer in roster
    engineer_data = payload.model_dump(exclude={"role", "password"})
    engineer = Engineer(**engineer_data)
    db.add(engineer)
    await db.flush()
    await db.commit()
    await db.refresh(engineer)

    # Prepare response with role and generated password
    response_data = EngineerResponse.model_validate(engineer)
    response_data.role = user_role.value
    response_data.generated_password = plain_password
    response_data.active_tickets_count = 0
    return response_data


@router.get("/{engineer_id}", response_model=EngineerResponse)
async def get_engineer(
    engineer_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Get single engineer details with active ticket count."""
    active_subq = get_active_tickets_subquery()
    query = (
        select(
            Engineer,
            func.coalesce(active_subq.c.active_count, 0).label("active_tickets_count"),
        )
        .outerjoin(active_subq, Engineer.id == active_subq.c.engineer_id)
        .where(Engineer.id == engineer_id)
    )
    result = await db.execute(query)
    row = result.first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engineer not found")
    engineer, count = row
    resp = EngineerResponse.model_validate(engineer)
    resp.active_tickets_count = count
    return resp


@router.put("/{engineer_id}", response_model=EngineerResponse)
async def update_engineer(
    engineer_id: int,
    payload: EngineerUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Update engineer profile or on-call status."""
    engineer = await db.scalar(select(Engineer).where(Engineer.id == engineer_id))
    if not engineer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engineer not found")

    if current_user.role != UserRole.ADMIN and engineer.email.lower() != current_user.email.lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Engineers may only update their own profile",
        )

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(engineer, field, value)

    await db.flush()
    await db.commit()
    await db.refresh(engineer)

    active_subq = get_active_tickets_subquery()
    count = await db.scalar(
        select(func.coalesce(active_subq.c.active_count, 0))
        .where(active_subq.c.engineer_id == engineer.id)
    ) or 0

    resp = EngineerResponse.model_validate(engineer)
    resp.active_tickets_count = count
    return resp


@router.delete("/{engineer_id}")
async def delete_engineer(
    engineer_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Remove an engineer from the roster and safely cleanup all relations (Admin only)."""
    engineer = await db.scalar(select(Engineer).where(Engineer.id == engineer_id))
    if not engineer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engineer not found")

    if current_user.role != UserRole.ADMIN and engineer.email.lower() != current_user.email.lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Engineers may only update their own profile",
        )

    eng_email = engineer.email
    eng_name = engineer.name

    # 1. Nullify target_engineer_id on any assignment rules referencing this engineer
    await db.execute(
        update(AssignmentRule)
        .where(AssignmentRule.target_engineer_id == engineer_id)
        .values(target_engineer_id=None)
    )

    # 2. Delete any ticket assignments pointing to this engineer
    await db.execute(
        delete(TicketAssignment).where(TicketAssignment.engineer_id == engineer_id)
    )

    # 3. Delete engineer record
    await db.delete(engineer)

    # 4. Remove associated User account (if not currently logged in user)
    associated_user = await db.scalar(select(User).where(User.email == eng_email))
    if associated_user and associated_user.id != current_user.id:
        await db.delete(associated_user)

    await db.commit()
    return {"status": "success", "message": f"Engineer '{eng_name}' ({eng_email}) removed successfully"}


@router.post("/import-csv")
async def import_engineers_csv(
    file: Annotated[UploadFile, File(...)],
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """
    Bulk import engineers from a CSV file (M-5: 2 MiB size cap enforced).
    Expected CSV columns: name, email, phone, tier, skills, is_on_call
    """
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File must be a CSV")

    content = await file.read()
    if len(content) > 2 * 1024 * 1024:  # 2 MiB
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="CSV file exceeds the 2 MiB size limit",
        )
    decoded = content.decode("utf-8")
    reader = csv.DictReader(io.StringIO(decoded))

    created_count = 0
    errors = []

    for row_num, row in enumerate(reader, start=2):
        name = row.get("name", "").strip()
        email = row.get("email", "").strip()
        phone = row.get("phone", "").strip()
        tier_str = row.get("tier", "1").strip()
        skills = row.get("skills", "").strip()
        on_call_str = row.get("is_on_call", "false").strip().lower()

        if not name or not email or not phone:
            errors.append(f"Row {row_num}: Missing name, email, or phone")
            continue

        try:
            tier = int(tier_str)
        except ValueError:
            tier = 1

        is_on_call = on_call_str in ["true", "1", "yes"]

        # Check existing
        existing = await db.scalar(select(Engineer).where(Engineer.email == email))
        if existing:
            errors.append(f"Row {row_num}: Email {email} already exists")
            continue

        engineer = Engineer(
            name=name,
            email=email,
            phone=phone,
            tier=tier,
            skills=skills or None,
            is_on_call=is_on_call,
            is_active=True,
        )
        db.add(engineer)
        created_count += 1

    await db.flush()
    await db.commit()
    return {
        "message": f"CSV import complete: {created_count} engineers created",
        "imported_count": created_count,
        "errors": errors,
    }
