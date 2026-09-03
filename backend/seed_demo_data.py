"""
Initialize local SQLite database tables and seed demo data for instant UI verification.
"""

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


def init_and_seed():
    print("[*] Initializing local database schema...")
    Base.metadata.create_all(bind=sync_engine)

    with SessionLocal() as db:
        # 1. Admin User
        admin_email = os.environ.get("INITIAL_ADMIN_EMAIL", "admin@noc.local")
        admin = db.scalar(select(User).where(User.email == admin_email))
        if not admin:
            initial_password = os.environ.get("INITIAL_ADMIN_PASSWORD")
            if initial_password:
                admin = User(
                    email=admin_email,
                    full_name=os.environ.get("INITIAL_ADMIN_NAME", "NOC Administrator"),
                    hashed_password=hash_password(initial_password),
                    role=UserRole.ADMIN,
                    is_active=True,
                )
                db.add(admin)
                print(f"  + Created admin user '{admin_email}' from INITIAL_ADMIN_PASSWORD.")
            else:
                print("  [*] Notice: INITIAL_ADMIN_PASSWORD not set in environment. Provision administrator via 'python backend/scripts/create_admin.py'.")

        # 2. Device Group & Credential
        group = db.scalar(select(DeviceGroup).where(DeviceGroup.name == "Core Network"))
        if not group:
            group = DeviceGroup(name="Core Network", description="Core & Spine switches")
            db.add(group)
            db.flush()

        cred = db.scalar(select(Credential).where(Credential.name == "Global SSH"))
        if not cred:
            cred = Credential(
                name="Global SSH",
                username="admin",
                encrypted_password=encrypt_value("cisco123"),
                encrypted_enable_secret=encrypt_value("cisco123"),
            )
            db.add(cred)
            db.flush()

        # 3. Network Switches
        switches_data = [
            {"hostname": "sw-core-01", "ip_address": "10.0.0.1", "vendor": "cisco_ios", "hardware": "Catalyst 9300", "location": "Austin DC", "status": "active"},
            {"hostname": "sw-core-02", "ip_address": "10.0.0.2", "vendor": "cisco_nxos", "hardware": "Nexus 9336C", "location": "Austin DC", "status": "active"},
            {"hostname": "sw-dist-01", "ip_address": "10.0.1.1", "vendor": "arista_eos", "hardware": "DCS-7050SX", "location": "Dallas DC", "status": "active"},
            {"hostname": "sw-dist-02", "ip_address": "10.0.1.2", "vendor": "arista_eos", "hardware": "DCS-7050SX", "location": "Dallas DC", "status": "active"},
            {"hostname": "sw-edge-01", "ip_address": "10.0.2.1", "vendor": "linux", "hardware": "FRR-Virtual-Spine", "location": "Virtual Lab", "status": "active"},
        ]

        for s in switches_data:
            if not db.scalar(select(Device).where(Device.hostname == s["hostname"])):
                dev = Device(
                    hostname=s["hostname"],
                    ip_address=s["ip_address"],
                    vendor=s["vendor"],
                    hardware=s["hardware"],
                    location=s["location"],
                    status=s["status"],
                    credential_id=cred.id,
                )
                db.add(dev)
                db.flush()
                dev.groups.append(group)
                print(f"  + Registered Switch: {s['hostname']}")

        # 4. Engineers
        engineers_data = [
            {"name": "Alice Cisco", "email": "alice@noc.local", "phone": "+15551234567", "tier": 1, "is_on_call": True},
            {"name": "Bob Juniper", "email": "bob@noc.local", "phone": "+15559876543", "tier": 2, "is_on_call": False},
            {"name": "Charlie Arista", "email": "charlie@noc.local", "phone": "+15557778888", "tier": 3, "is_on_call": False},
        ]

        for e in engineers_data:
            if not db.scalar(select(Engineer).where(Engineer.email == e["email"])):
                eng = Engineer(
                    name=e["name"],
                    email=e["email"],
                    phone=e["phone"],
                    tier=e["tier"],
                    is_on_call=e["is_on_call"],
                    is_active=True,
                )
                db.add(eng)
                print(f"  + Registered Engineer: {e['name']} ({'On-Call' if e['is_on_call'] else 'Active'})")

            # Also ensure a system login account exists for each engineer
            if not db.scalar(select(User).where(User.email == e["email"])):
                usr = User(
                    email=e["email"],
                    full_name=e["name"],
                    hashed_password=hash_password("Engineer123!"),
                    role=UserRole.ENGINEER,
                    is_active=True,
                )
                db.add(usr)
                print(f"  + Provisioned User Account: {e['email']} (password: Engineer123!)")

        # 5. Config Templates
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
                print(f"  + Seeded Template: {tmpl_data['name']}")

        # 6. Active Alerts & Incident Tickets
        db.flush()
        alice = db.scalar(select(Engineer).where(Engineer.name == "Alice Cisco"))
        sw1 = db.scalar(select(Device).where(Device.hostname == "sw-core-01"))

        if not db.scalar(select(Alert).where(Alert.librenms_alert_id == 5001)):
            alert1 = Alert(
                librenms_alert_id=5001,
                device_id=sw1.id if sw1 else None,
                rule_name="BGP Session Down with ISP Transit",
                severity="critical",
                status="active",
                message="BGP Peer 198.51.100.1 state changed from Established to Idle",
                first_triggered_at=datetime.now(timezone.utc),
                last_triggered_at=datetime.now(timezone.utc),
            )
            db.add(alert1)
            db.flush()

            ticket1 = Ticket(
                ticket_number="NOC-2026-0001",
                title="Critical BGP Flap on sw-core-01",
                description="BGP Session Down with ISP Transit peer. Auto-assigned to on-call primary.",
                priority="P1",
                status="in_progress",
                alert_id=alert1.id,
                device_id=sw1.id if sw1 else None,
                notification_status="sent",
                created_at=datetime.now(timezone.utc),
            )
            db.add(ticket1)
            db.flush()

            if alice:
                db.add(TicketAssignment(ticket_id=ticket1.id, engineer_id=alice.id))
            db.add(TicketComment(ticket_id=ticket1.id, comment="Alert auto-dispatched via WhatsApp to Alice Cisco (+15551234567)"))

        if not db.scalar(select(Alert).where(Alert.librenms_alert_id == 5002)):
            alert2 = Alert(
                librenms_alert_id=5002,
                device_id=sw1.id if sw1 else None,
                rule_name="Switch Temperature Threshold High (78C)",
                severity="warning",
                status="active",
                message="Internal chassis sensor 1 above warning threshold",
                first_triggered_at=datetime.now(timezone.utc),
                last_triggered_at=datetime.now(timezone.utc),
            )
            db.add(alert2)

        db.commit()
    print("[OK] Local database successfully seeded with demo network environment!")


if __name__ == "__main__":
    init_and_seed()
