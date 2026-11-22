"""
Production Safe Seeder.

By default, initializes clean production defaults (standard templates and admin account).
Mock and demo data will ONLY be seeded if the explicit '--demo' flag is passed.
"""

import sys
import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from scripts.init_production import init_production


def main():
    if "--demo" in sys.argv:
        print("[!] --demo flag detected: seeding mock demo network for sandbox development...")
        # Only seed demo data if explicitly requested
        _seed_mock_environment()
    else:
        print("[*] Running in Production mode. Seeding clean operational defaults...")
        init_production()


def _seed_mock_environment():
    import os
    from datetime import datetime, timezone
    from app.core.database import Base, SessionLocal, sync_engine
    from app.core.encryption import encrypt_value
    from app.core.security import hash_password
    from app.models.alert import Alert
    from app.models.config_job import ConfigTemplate
    from app.models.device import Credential, Device, DeviceGroup
    from app.models.engineer import Engineer
    from app.models.ticket import Ticket, TicketAssignment, TicketComment
    from app.models.user import User, UserRole
    from app.services.template_engine import DEFAULT_TEMPLATES
    from sqlalchemy import select

    Base.metadata.create_all(bind=sync_engine)

    with SessionLocal() as db:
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

        for tmpl_data in DEFAULT_TEMPLATES.values():
            if not db.scalar(select(ConfigTemplate).where(ConfigTemplate.name == tmpl_data["name"])):
                tmpl = ConfigTemplate(
                    name=tmpl_data["name"],
                    description=tmpl_data["description"],
                    vendor=tmpl_data["vendor"],
                    content=tmpl_data["content"],
                    variables_schema=tmpl_data.get("variables_schema"),
                )
                db.add(tmpl)

        db.commit()
    print("[OK] Demo environment initialized.")


if __name__ == "__main__":
    main()
