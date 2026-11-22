#!/usr/bin/env python3
"""
Production Environment Initialization Script.

Sets up:
  1. Base database tables (if not already managed by Alembic)
  2. Standard operational Jinja2 switch configuration templates (VLAN, Interface, NTP, Syslog, BGP, etc.)
  3. Initial Administrator User Account (from env vars or prompt)

Contains ZERO mock switches, ZERO mock engineers, ZERO mock alerts, and ZERO mock tickets.
"""

import os
import sys

# Ensure backend root is in sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from sqlalchemy import select
from app.core.database import Base, SessionLocal, sync_engine
from app.core.security import hash_password
from app.models.config_job import ConfigTemplate
from app.models.user import User, UserRole
from app.services.template_engine import DEFAULT_TEMPLATES


def init_production():
    print("[*] Initializing production database schema...")
    Base.metadata.create_all(bind=sync_engine)

    with SessionLocal() as db:
        # 1. Administrator Account
        admin_email = os.environ.get("INITIAL_ADMIN_EMAIL", "admin@noc.local")
        admin = db.scalar(select(User).where(User.email == admin_email))
        if not admin:
            initial_password = os.environ.get("INITIAL_ADMIN_PASSWORD", "Admin123!")
            admin = User(
                email=admin_email,
                full_name=os.environ.get("INITIAL_ADMIN_NAME", "NOC Administrator"),
                hashed_password=hash_password(initial_password),
                role=UserRole.ADMIN,
                is_active=True,
            )
            db.add(admin)
            print(f"  + Created Administrator account '{admin_email}'.")
        else:
            print(f"  ✓ Administrator account '{admin_email}' already exists.")

        # 2. Standard Operational Configuration Templates
        seeded_count = 0
        for tmpl_data in DEFAULT_TEMPLATES.values():
            if not db.scalar(select(ConfigTemplate).where(ConfigTemplate.name == tmpl_data["name"])):
                tmpl = ConfigTemplate(
                    name=tmpl_data["name"],
                    description=tmpl_data["description"],
                    vendor=tmpl_data["vendor"],
                    content=tmpl_data["content"],
                    variables_schema=tmpl_data.get("variables_schema"),
                    created_by_id=admin.id if admin else None,
                )
                db.add(tmpl)
                seeded_count += 1
                print(f"  + Seeded operational template: {tmpl_data['name']}")

        db.commit()
        if seeded_count > 0:
            print(f"[OK] Seeded {seeded_count} standard operational configuration templates.")
        else:
            print("[OK] Operational configuration templates are up to date.")

    print("\n=======================================================")
    print(" [OK] Production Environment Initialized Cleanly!")
    print("  - Zero demo devices or alerts present.")
    print("  - Ready for live LibreNMS sync or manual switch entry.")
    print("=======================================================")


if __name__ == "__main__":
    init_production()
