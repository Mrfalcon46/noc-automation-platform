"""
Unit tests for Celery execute_config_job_task.
"""

from unittest.mock import patch

import pytest
from app.core.database import Base
from app.core.encryption import encrypt_value
from app.models.config_job import ConfigJob, ConfigTemplate
from app.models.device import Credential, Device
from app.tasks.config_tasks import execute_config_job_task
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def memory_db():
    """In-memory SQLite database fixture for task testing."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as session:
        yield session, SessionClass
    Base.metadata.drop_all(engine)


def test_execute_config_job_task_success(memory_db):
    session, SessionClass = memory_db

    # Seed credential, device, and template
    cred = Credential(name="lab-ssh", username="noc", encrypted_password=encrypt_value("Pass123!"))
    session.add(cred)
    session.flush()
    device = Device(hostname="sw-dist-01", ip_address="10.0.0.10", vendor="cisco_ios", credential_id=cred.id)
    template = ConfigTemplate(
        name="VLAN 200",
        vendor="cisco_ios",
        content="vlan {{ vlan_id }}\n name {{ vlan_name }}\n",
    )
    session.add_all([device, template])
    session.flush()

    job = ConfigJob(
        job_id="job-uuid-1234",
        template_id=template.id,
        variables={"vlan_id": 200, "vlan_name": "FINANCE"},
        status="pending",
        total_devices=1,
    )
    session.add(job)
    session.commit()

    mock_push_result = {
        "status": "success",
        "output_log": "vlan 200\nname FINANCE\n[OK]",
        "duration_ms": 120,
        "pre_change_backup": "hostname sw-dist-01\n",
        "error": None,
    }

    with (
        patch("app.tasks.config_tasks.SessionLocal", SessionClass),
        patch("app.tasks.config_tasks.NetmikoDriver.push_configuration", return_value=mock_push_result),
    ):
        result = execute_config_job_task("job-uuid-1234", [device.id])

        assert result["status"] == "completed"
        assert result["success_count"] == 1
        assert result["failed_count"] == 0

        # Verify DB state
        with SessionClass() as check_session:
            reloaded_job = check_session.execute(
                select(ConfigJob).where(ConfigJob.job_id == "job-uuid-1234")
            ).scalar_one()
            assert reloaded_job.status == "completed"
            assert reloaded_job.success_count == 1
            assert len(reloaded_job.results) == 1
            assert reloaded_job.results[0].status == "success"
            assert reloaded_job.results[0].execution_duration_ms == 120
