"""
Config Templates REST API Endpoints.

  GET    /api/v1/templates          → List Jinja2 configuration templates
  POST   /api/v1/templates          → Create new template
  GET    /api/v1/templates/{id}     → Get template details
  PUT    /api/v1/templates/{id}     → Update template
  DELETE /api/v1/templates/{id}     → Delete template
  POST   /api/v1/templates/preview  → Live render preview & diff analysis
  POST   /api/v1/templates/seed     → Seed default built-in templates
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_role
from app.models.config_job import ConfigTemplate
from app.models.user import User, UserRole
from app.schemas.config_job import (
    ConfigTemplateCreate,
    ConfigTemplatePreviewRequest,
    ConfigTemplatePreviewResponse,
    ConfigTemplateResponse,
    ConfigTemplateUpdate,
)
from app.services.template_engine import DEFAULT_TEMPLATES, TemplateEngine

router = APIRouter()


@router.get("", response_model=list[ConfigTemplateResponse])
async def list_templates(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    vendor: str | None = Query(None, description="Filter by vendor (cisco_ios, arista_eos)"),
):
    """List available configuration templates."""
    query = select(ConfigTemplate).order_by(ConfigTemplate.name.asc())
    if vendor:
        query = query.where(ConfigTemplate.vendor == vendor)

    result = await db.execute(query)
    return result.scalars().all()


@router.post("", response_model=ConfigTemplateResponse, status_code=status.HTTP_201_CREATED)
async def create_template(
    payload: ConfigTemplateCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Create a new Jinja2 configuration template."""
    existing = await db.scalar(
        select(ConfigTemplate).where(ConfigTemplate.name == payload.name)
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Template with name '{payload.name}' already exists",
        )

    # Validate template syntax
    engine = TemplateEngine()
    try:
        engine.render(payload.content, {})
    except ValueError as exc:
        # If it failed due to syntax (not missing variable), raise error
        if "syntax error" in str(exc).lower():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    template = ConfigTemplate(
        name=payload.name,
        description=payload.description,
        vendor=payload.vendor,
        content=payload.content,
        variables_schema=payload.variables_schema,
        created_by_id=current_user.id,
    )
    db.add(template)
    await db.flush()
    await db.commit()
    await db.refresh(template)
    return template


@router.get("/{template_id}", response_model=ConfigTemplateResponse)
async def get_template(
    template_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Get template details."""
    template = await db.scalar(select(ConfigTemplate).where(ConfigTemplate.id == template_id))
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    return template


@router.put("/{template_id}", response_model=ConfigTemplateResponse)
async def update_template(
    template_id: int,
    payload: ConfigTemplateUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Update configuration template."""
    template = await db.scalar(select(ConfigTemplate).where(ConfigTemplate.id == template_id))
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(template, field, value)

    await db.flush()
    await db.commit()
    await db.refresh(template)
    return template


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(
    template_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Delete a configuration template."""
    template = await db.scalar(select(ConfigTemplate).where(ConfigTemplate.id == template_id))
    if not template:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")

    await db.delete(template)
    await db.flush()
    await db.commit()


@router.post("/preview", response_model=ConfigTemplatePreviewResponse)
async def preview_template(
    payload: ConfigTemplatePreviewRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Render a Jinja2 template preview with variable inputs."""
    content = payload.content or payload.template_content

    if not content and payload.template_id:
        tmpl = await db.scalar(select(ConfigTemplate).where(ConfigTemplate.id == payload.template_id))
        if not tmpl:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
        content = tmpl.content

    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either template content or template_id must be provided",
        )

    engine = TemplateEngine()
    try:
        rendered = engine.render(content, payload.variables)
        return {
            "rendered_config": rendered,
            "variables_used": payload.variables,
            "errors": None,
        }
    except ValueError as exc:
        return {
            "rendered_config": "",
            "variables_used": payload.variables,
            "errors": [str(exc)],
        }


@router.post("/seed", status_code=status.HTTP_200_OK)
async def seed_default_templates(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Seed system with built-in networking templates."""
    seeded = 0
    for data in DEFAULT_TEMPLATES.values():
        existing = await db.scalar(select(ConfigTemplate).where(ConfigTemplate.name == data["name"]))
        if not existing:
            tmpl = ConfigTemplate(
                name=data["name"],
                description=data["description"],
                vendor=data["vendor"],
                content=data["content"],
                variables_schema=data["variables_schema"],
                created_by_id=current_user.id,
            )
            db.add(tmpl)
            seeded += 1

    await db.flush()
    await db.commit()
    return {"message": f"Successfully seeded {seeded} default templates", "seeded_count": seeded}
