"""
Multi-Criteria Engineer Assignment Engine.

Automates ticket dispatching by evaluating priority-ordered rules matching:
  - Severity (critical, warning)
  - Network vendor driver (cisco_ios, arista_eos, etc.)
  - Alert rule name / signature
  - Device site / datacenter
Falls back to on-call engineers or least-loaded active engineers.
"""


from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.alert import Alert
from app.models.device import Device
from app.models.engineer import AssignmentRule, Engineer
from app.models.ticket import Ticket, TicketAssignment

logger = get_logger("engineer_assignment")


class EngineerAssignmentEngine:
    """Engine for automated rule-based and load-balanced ticket assignment."""

    @staticmethod
    def _get_least_loaded_engineer(db: Session, tier: int | None = None, on_call_only: bool = False) -> Engineer | None:
        """
        Find the active engineer with the lowest number of active (assigned, in_progress) tickets.
        """
        # Subquery for latest assignment per ticket
        latest_assignment_subq = (
            select(
                TicketAssignment.ticket_id,
                func.max(TicketAssignment.id).label("max_id"),
            )
            .group_by(TicketAssignment.ticket_id)
            .subquery()
        )

        # Subquery to count active assigned tickets per engineer
        ticket_count_subq = (
            select(
                TicketAssignment.engineer_id,
                func.count(Ticket.id).label("active_ticket_count"),
            )
            .join(latest_assignment_subq, TicketAssignment.id == latest_assignment_subq.c.max_id)
            .join(Ticket, TicketAssignment.ticket_id == Ticket.id)
            .where(Ticket.status.in_(["assigned", "in_progress"]))
            .group_by(TicketAssignment.engineer_id)
            .subquery()
        )

        query = (
            select(Engineer)
            .outerjoin(ticket_count_subq, Engineer.id == ticket_count_subq.c.engineer_id)
            .where(Engineer.is_active.is_(True))
        )

        if tier is not None:
            query = query.where(Engineer.tier == tier)
        if on_call_only:
            query = query.where(Engineer.is_on_call.is_(True))

        # Order by active ticket count ascending (NULL counts as 0), then by engineer ID
        query = query.order_by(
            func.coalesce(ticket_count_subq.c.active_ticket_count, 0).asc(),
            Engineer.id.asc(),
        )

        return db.execute(query).scalars().first()

    def find_assignee(
        self,
        db: Session,
        alert: Alert | None = None,
        device: Device | None = None,
    ) -> tuple[Engineer | None, str]:
        """
        Determine the optimal engineer for an alert/ticket based on configured rules.
        Returns: (Engineer object or None, assignment_reason)
        """
        # 1. Fetch active assignment rules in priority order
        rules = db.execute(
            select(AssignmentRule)
            .where(AssignmentRule.is_active.is_(True))
            .order_by(AssignmentRule.priority.asc(), AssignmentRule.id.asc())
        ).scalars().all()

        alert_severity = alert.severity.lower() if alert and alert.severity else None
        alert_rule_name = alert.rule_name.lower() if alert and alert.rule_name else None
        device_vendor = device.vendor.lower() if device and device.vendor else None
        device_site_id = device.site_id if device else None

        for rule in rules:
            # Check match_severity
            if rule.match_severity and alert_severity and rule.match_severity.lower() != alert_severity:
                continue

            # Check match_vendor
            if rule.match_vendor and device_vendor and rule.match_vendor.lower() != device_vendor:
                continue

            # Check match_rule_name (substring or exact match)
            if rule.match_rule_name and alert_rule_name and rule.match_rule_name.lower() not in alert_rule_name:
                continue

            # Check match_site_id
            if rule.match_site_id and device_site_id and rule.match_site_id != device_site_id:
                continue

            # If all specified criteria matched:
            # Option A: Direct target engineer specified
            if rule.target_engineer_id:
                engineer = db.execute(
                    select(Engineer).where(
                        Engineer.id == rule.target_engineer_id,
                        Engineer.is_active.is_(True),
                    )
                ).scalar_one_or_none()
                if engineer:
                    logger.info(f"Assigned to {engineer.name} via Rule '{rule.name}' (Direct)")
                    return engineer, f"Rule: {rule.name}"

            # Option B: Target tier specified
            if rule.target_tier:
                engineer = self._get_least_loaded_engineer(db, tier=rule.target_tier)
                if engineer:
                    logger.info(f"Assigned to {engineer.name} via Rule '{rule.name}' (Tier {rule.target_tier} Pool)")
                    return engineer, f"Rule: {rule.name} (Tier {rule.target_tier})"

        # 2. Fallback 1: Active On-call engineer
        on_call_engineer = self._get_least_loaded_engineer(db, on_call_only=True)
        if on_call_engineer:
            logger.info(f"Assigned to {on_call_engineer.name} via On-Call Fallback")
            return on_call_engineer, "Default On-Call Dispatch"

        # 3. Fallback 2: Schedule gap — Any active engineer with least load
        fallback_engineer = self._get_least_loaded_engineer(db)
        if fallback_engineer:
            logger.warning(f"No on-call engineer found! Assigned to {fallback_engineer.name} via Schedule-Gap Fallback")
            return fallback_engineer, "Schedule-Gap Fallback (No On-Call Engineer Found)"

        logger.warning("No available active engineers found for automated assignment")
        return None, "Unassigned — No Available Engineers"
