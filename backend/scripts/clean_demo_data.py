"""
Production Cleaner: Remove all mock, test, and demo data from the database.
Leaves only the real users, real devices, and standard operational templates.
"""

import os
import sys

# Ensure backend root is in sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from sqlalchemy import delete, select
from app.core.database import SessionLocal, sync_engine, Base
from app.models.alert import Alert, AlertHistory
from app.models.ticket import Ticket, TicketAssignment, TicketComment
from app.models.device import Device, DeviceGroup, Credential
from app.models.engineer import Engineer
from app.models.user import User

DEMO_SWITCH_HOSTNAMES = ["sw-core-01", "sw-core-02", "sw-dist-01", "sw-dist-02", "sw-edge-01"]
DEMO_ENGINEER_EMAILS = ["alice@noc.local", "bob@noc.local", "charlie@noc.local"]
DEMO_ALERT_LIBRENMS_IDS = [5001, 5002]
DEMO_TICKET_NUMBERS = ["NOC-2026-0001"]


def clean_demo_data():
    print("[*] Inspecting database for demo and test data...")
    with SessionLocal() as db:
        # 1. Clean demo tickets and child comments/assignments
        tickets = db.execute(
            select(Ticket).where(Ticket.ticket_number.in_(DEMO_TICKET_NUMBERS))
        ).scalars().all()
        for t in tickets:
            print(f"  - Removing demo ticket: {t.ticket_number}")
            db.execute(delete(TicketComment).where(TicketComment.ticket_id == t.id))
            db.execute(delete(TicketAssignment).where(TicketAssignment.ticket_id == t.id))
            db.delete(t)
        db.commit()

        # 2. Clean demo alerts and history
        alerts = db.execute(
            select(Alert).where(Alert.librenms_alert_id.in_(DEMO_ALERT_LIBRENMS_IDS))
        ).scalars().all()
        for a in alerts:
            print(f"  - Removing demo alert: #{a.librenms_alert_id} ({a.rule_name})")
            db.execute(delete(AlertHistory).where(AlertHistory.alert_id == a.id))
            db.delete(a)
        db.commit()

        # 3. Clean demo switches
        switches = db.execute(
            select(Device).where(Device.hostname.in_(DEMO_SWITCH_HOSTNAMES))
        ).scalars().all()
        for s in switches:
            print(f"  - Removing demo switch: {s.hostname} ({s.ip_address})")
            s.groups.clear()
            db.delete(s)
        db.commit()

        # 4. Clean demo engineers
        engineers = db.execute(
            select(Engineer).where(Engineer.email.in_(DEMO_ENGINEER_EMAILS))
        ).scalars().all()
        for e in engineers:
            print(f"  - Removing demo engineer: {e.name} ({e.email})")
            db.delete(e)
        db.commit()

        # 5. Clean demo user accounts
        users = db.execute(
            select(User).where(User.email.in_(DEMO_ENGINEER_EMAILS))
        ).scalars().all()
        for u in users:
            print(f"  - Removing demo user account: {u.email}")
            db.delete(u)
        db.commit()

        # 6. Clean demo credential & group if unused
        cred = db.scalar(select(Credential).where(Credential.name == "Global SSH"))
        if cred:
            # Check if any remaining devices reference it
            device_count = db.scalar(select(Device).where(Device.credential_id == cred.id))
            if not device_count:
                print("  - Removing demo credential: 'Global SSH'")
                db.delete(cred)
                db.commit()

        group = db.scalar(select(DeviceGroup).where(DeviceGroup.name == "Core Network"))
        if group and len(group.devices) == 0:
            print("  - Removing empty demo group: 'Core Network'")
            db.delete(group)
            db.commit()

    print("[OK] Database is clean of demo/test data.")


if __name__ == "__main__":
    clean_demo_data()
