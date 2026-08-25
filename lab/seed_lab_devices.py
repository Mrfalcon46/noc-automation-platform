"""
Seed Lab Virtual Switches and Credentials into the NOC Automation Database.
"""

import os
import sys

# Ensure backend directory is in path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

from sqlalchemy import select
from app.core.database import SessionLocal
from app.core.encryption import encrypt_value
from app.models.device import Credential, Device, DeviceGroup
from app.models.config_job import ConfigTemplate
from app.services.template_engine import DEFAULT_TEMPLATES


def seed_lab_environment():
    print("🌱 Seeding Virtual Lab Switches and Credentials...")
    with SessionLocal() as db:
        # 1. Create or get Lab Device Group
        lab_group = db.scalar(select(DeviceGroup).where(DeviceGroup.name == "Virtual Lab Switches"))
        if not lab_group:
            lab_group = DeviceGroup(
                name="Virtual Lab Switches",
                description="Local virtual FRR/Arista test switches",
            )
            db.add(lab_group)
            db.flush()
            print(f"  + Created Device Group: {lab_group.name}")

        # 2. Create or get Lab SSH Credential
        lab_cred = db.scalar(select(Credential).where(Credential.name == "Lab SSH Admin"))
        if not lab_cred:
            lab_cred = Credential(
                name="Lab SSH Admin",
                username="admin",
                encrypted_password=encrypt_value("noc_secure_pass_2026"),
                encrypted_secret=encrypt_value("noc_secure_pass_2026"),
                credential_type="ssh",
            )
            db.add(lab_cred)
            db.flush()
            print(f"  + Created Lab Credential: {lab_cred.name}")

        # 3. Seed Virtual Switches
        lab_switches = [
            {
                "hostname": "sw-spine-01",
                "ip_address": "127.0.0.1",
                "ssh_port": 2201,
                "vendor": "linux",
                "model": "FRR-Virtual-Spine",
                "os_version": "FRRouting 9.1",
                "site": "Virtual Lab",
                "status": "online",
            },
            {
                "hostname": "sw-leaf-01",
                "ip_address": "127.0.0.1",
                "ssh_port": 2202,
                "vendor": "linux",
                "model": "FRR-Virtual-Leaf",
                "os_version": "FRRouting 9.1",
                "site": "Virtual Lab",
                "status": "online",
            },
            {
                "hostname": "sw-leaf-02",
                "ip_address": "127.0.0.1",
                "ssh_port": 2203,
                "vendor": "linux",
                "model": "FRR-Virtual-Leaf",
                "os_version": "FRRouting 9.1",
                "site": "Virtual Lab",
                "status": "online",
            },
        ]

        for sw_data in lab_switches:
            existing = db.scalar(select(Device).where(Device.hostname == sw_data["hostname"]))
            if not existing:
                device = Device(
                    hostname=sw_data["hostname"],
                    ip_address=sw_data["ip_address"],
                    ssh_port=sw_data["ssh_port"],
                    vendor=sw_data["vendor"],
                    model=sw_data["model"],
                    os_version=sw_data["os_version"],
                    site=sw_data["site"],
                    status=sw_data["status"],
                    credential_id=lab_cred.id,
                    group_id=lab_group.id,
                )
                db.add(device)
                print(f"  + Registered Switch: {sw_data['hostname']} on port {sw_data['ssh_port']}")

        # 4. Seed Default Networking Templates
        for tmpl_data in DEFAULT_TEMPLATES.values():
            existing_tmpl = db.scalar(select(ConfigTemplate).where(ConfigTemplate.name == tmpl_data["name"]))
            if not existing_tmpl:
                tmpl = ConfigTemplate(
                    name=tmpl_data["name"],
                    description=tmpl_data["description"],
                    vendor=tmpl_data["vendor"],
                    content=tmpl_data["content"],
                    variables_schema=tmpl_data.get("variables_schema"),
                )
                db.add(tmpl)
                print(f"  + Seeded Config Template: {tmpl_data['name']}")

        db.commit()
    print("✅ Lab environment successfully seeded!")


if __name__ == "__main__":
    seed_lab_environment()
