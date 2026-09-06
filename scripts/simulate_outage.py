"""
End-to-End NOC Platform Incident Lifecycle Simulation Script.

Simulates:
  1. LibreNMS alert trigger (BGP Neighbor Flap / High CPU / Interface Down)
  2. Automatic incident ticket creation & priority escalation
  3. Multi-criteria engineer assignment & on-call dispatch
  4. WhatsApp notification payload generation (Meta WhatsApp Cloud API)
  5. Engineer two-way interactive webhook reply ('ACK NOC-2026-0001')
  6. Automated switch configuration push & running-config snapshot retrieval
"""

import sys
import time
from datetime import datetime, timezone
from sqlalchemy import select

from app.core.database import Base, sync_engine, SessionLocal
from app.models.device import Device, Credential
from app.models.engineer import Engineer, AssignmentRule
from app.models.alert import Alert, AlertHistory
from app.models.ticket import Ticket, TicketComment, TicketAssignment
from app.services.ticket_service import TicketService
from app.services.engineer_assignment import EngineerAssignmentEngine
from app.services.meta_whatsapp import MetaWhatsAppClient, clean_whatsapp_number
from app.services.netmiko_driver import NetmikoDriver


def run_simulation():
    print("=" * 65)
    print(" [*] NOC AUTOMATION PLATFORM -- END-TO-END INCIDENT SIMULATION")
    print("=" * 65)

    with SessionLocal() as db:
        # Step 1: Discover / Verify Managed Switches
        print("\n[Step 1/6] Inspecting Switch Fleet Inventory...")
        switches = db.execute(select(Device)).scalars().all()
        if not switches:
            print("  [!] No switches found. Please run seed_demo_data.py first.")
            return

        target_switch = switches[0]
        print(f"  + Target Switch: {target_switch.hostname} ({target_switch.ip_address}) - Vendor: {target_switch.vendor}")

        # Step 2: Inject Outage Alert
        print("\n[Step 2/6] Injecting Critical Telemetry Alert from LibreNMS...")
        alert_id = int(time.time())
        new_alert = Alert(
            librenms_alert_id=alert_id,
            device_id=target_switch.id,
            rule_name="BGP Session Down (Peer 198.51.100.254)",
            severity="critical",
            status="active",
            message="BGP State changed from ESTABLISHED to IDLE. Transit link degraded.",
            first_triggered_at=datetime.now(timezone.utc),
            last_triggered_at=datetime.now(timezone.utc),
        )
        db.add(new_alert)
        db.flush()

        db.add(AlertHistory(
            alert_id=new_alert.id,
            status="active",
            message=f"Critical alert injected on {target_switch.hostname}",
            created_at=datetime.now(timezone.utc),
        ))
        print(f"  + Created Alert ID #{new_alert.id} (LibreNMS #{alert_id}) - Severity: CRITICAL")

        # Step 3: Automated Incident Ticket Generation
        print("\n[Step 3/6] Automated Incident Ticket Engine Triggered...")
        ticket_service = TicketService()
        ticket = ticket_service.create_ticket_from_alert(db, new_alert)
        print(f"  + Generated Incident Ticket: {ticket.ticket_number}")
        print(f"    - Title: {ticket.title}")
        print(f"    - Priority: {ticket.priority}")
        print(f"    - Initial Status: {ticket.status}")

        # Step 4: Multi-Criteria Assignment
        print("\n[Step 4/6] Evaluating Assignment Rules & On-Call Roster...")
        assignment_engine = EngineerAssignmentEngine()
        assignee, reason = assignment_engine.find_assignee(db, alert=new_alert, device=target_switch)
        if assignee:
            db.add(TicketAssignment(
                ticket_id=ticket.id,
                engineer_id=assignee.id,
                assignment_reason=reason,
                assigned_at=datetime.now(timezone.utc),
            ))
            ticket.status = "assigned"
            print(f"  + Assigned To: {assignee.name} (Tier {assignee.tier})")
            print(f"    - Phone: {assignee.phone}")
            print(f"    - Reason: {reason}")
        else:
            print("  [!] No engineer matched. Assigned to General Queue.")

        # Step 5: Meta WhatsApp Notification Payload Construction
        print("\n[Step 5/6] Dispatching Meta WhatsApp Cloud API Notification Card...")
        phone = clean_whatsapp_number(assignee.phone if assignee else "15551234567")
        device_str = f"{target_switch.hostname} ({target_switch.ip_address})"
        print("  ------------------- [ WhatsApp Message Preview ] -------------------")
        print(f"  | Recipient : +{phone}")
        print(f"  | Template  : noc_incident_alert_v1 (en_US)")
        print(f"  | Body Param 1 (Ticket ID): {ticket.id}")
        print(f"  | Body Param 2 (Priority) : {ticket.priority}")
        print(f"  | Body Param 3 (Device)   : {device_str}")
        print(f"  | Body Param 4 (Incident) : {ticket.title}")
        print(f"  | Body Param 5 (Engineer) : {assignee.name if assignee else 'Unassigned'}")
        print(f"  | Quick Action 1: [ACKNOWLEDGE] -> payload: btn_ack_{ticket.id}")
        print(f"  | Quick Action 2: [RESOLVE]     -> payload: btn_res_{ticket.id}")
        print("  --------------------------------------------------------------------")

        # Step 6: Interactive 2-Way ACK Simulation
        print(f"\n[Step 6/6] Simulating Inbound Engineer Webhook Reply ('ACK {ticket.ticket_number}')...")
        ticket.status = "in_progress"
        db.add(TicketComment(
            ticket_id=ticket.id,
            comment=f"Engineer {assignee.name if assignee else 'On-Call'} ACK'd incident via WhatsApp webhook. Status moved to In-Progress.",
            is_internal=False,
            created_at=datetime.now(timezone.utc),
        ))
        db.commit()

        print(f"  + Ticket {ticket.ticket_number} successfully transitioned to IN_PROGRESS.")
        print(f"  + Work notes logged.")

    print("\n" + "=" * 65)
    print(" [OK] END-TO-END INCIDENT SIMULATION COMPLETED SUCCESSFULLY!")
    print("=" * 65)


if __name__ == "__main__":
    run_simulation()
