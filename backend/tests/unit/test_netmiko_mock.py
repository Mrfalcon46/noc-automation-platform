"""
Unit tests for NetmikoDriver with mocked SSH ConnectHandler and Redis locks.
"""

from unittest.mock import MagicMock, patch

from app.core.encryption import encrypt_value
from app.models.device import Credential, Device
from app.services.netmiko_driver import NetmikoDriver


def _lab_cred() -> Credential:
    return Credential(name="lab", username="noc", encrypted_password=encrypt_value("Pass123!"))


def test_push_configuration_with_mocked_ssh():
    driver = NetmikoDriver()
    device = Device(
        id=99,
        hostname="sw-core-lab",
        ip_address="192.168.1.100",
        vendor="cisco_ios",
        ssh_host_key_status="approved",
        ssh_host_key_fingerprint="SHA256:labkey",
    )

    mock_connect_instance = MagicMock()
    mock_connect_instance.send_command.return_value = "hostname sw-core-lab\ninterface Gi0/1\n"
    mock_connect_instance.send_config_set.return_value = "vlan 500\nname SECURE_MGMT\n"
    mock_connect_instance.save_config.return_value = "[OK] Configuration saved."

    # Mock ConnectHandler context manager and Redis lock
    with (
        patch("app.services.netmiko_driver.ConnectHandler") as mock_connect,
        patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=True),
        patch("app.services.netmiko_driver.sync_release_device_lock") as mock_release,
    ):
        mock_connect.return_value = mock_connect_instance
        mock_connect_instance.__enter__.return_value = mock_connect_instance

        result = driver.push_configuration(
            device=device,
            config_commands=["vlan 500", "name SECURE_MGMT"],
            credential=_lab_cred(),
        )

        assert result["status"] == "success"
        assert "vlan 500" in result["output_log"]
        assert result["pre_change_backup"] == "hostname sw-core-lab\ninterface Gi0/1"
        assert result["duration_ms"] >= 0
        mock_release.assert_called_once()


def test_push_configuration_aborts_when_device_locked():
    driver = NetmikoDriver()
    device = Device(
        id=101,
        hostname="sw-busy-01",
        ip_address="192.168.1.101",
        vendor="cisco_ios",
    )

    with patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=False):
        result = driver.push_configuration(device, ["no shutdown"])
        assert result["status"] == "failed"
        assert "locked by another active operation" in result["error"]


def test_push_configuration_fails_on_cli_syntax_error():
    """Verify that Cisco-style '% Invalid input' rejects the push and marks failed."""
    driver = NetmikoDriver()
    device = Device(
        id=102,
        hostname="sw-edge-02",
        ip_address="192.168.1.102",
        vendor="cisco_ios",
        ssh_host_key_status="approved",
        ssh_host_key_fingerprint="SHA256:labkey",
    )

    mock_connect_instance = MagicMock()
    mock_connect_instance.send_command.return_value = "hostname sw-edge-02\n"
    # CLI reports invalid command syntax
    mock_connect_instance.send_config_set.return_value = "vlan 99999\n% Invalid input detected at '^' marker.\n"

    with (
        patch("app.services.netmiko_driver.ConnectHandler") as mock_connect,
        patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=True),
        patch("app.services.netmiko_driver.sync_release_device_lock"),
    ):
        mock_connect.return_value = mock_connect_instance
        mock_connect_instance.__enter__.return_value = mock_connect_instance

        result = driver.push_configuration(
            device=device,
            config_commands=["vlan 99999"],
            credential=_lab_cred(),
        )

        assert result["status"] == "failed"
        assert "syntax/execution error" in result["error"]
        assert "% Invalid input detected" in result["error"]
        mock_connect_instance.save_config.assert_not_called()



def test_huawei_vrp_config_set_auto_confirms_yn_prompt():
    driver = NetmikoDriver()
    device = Device(
        id=103,
        hostname="sw-huawei-yn",
        ip_address="192.168.1.20",
        vendor="huawei_vrp",
        ssh_host_key_status="approved",
        ssh_host_key_fingerprint="SHA256:labkey",
    )
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.base_prompt = "HUAWEI"
    conn.send_command.side_effect = [
        "sysname sw-huawei-yn\n",
        "[HUAWEI-XGigabitEthernet0/0/4]",
        "Warning: Continue? [Y/N]:",
        "[HUAWEI-XGigabitEthernet0/0/4]",
        "[HUAWEI]",
        "sysname sw-huawei-yn\n",
    ]
    conn.save_config.return_value = "Saved"

    with (
        patch("app.services.netmiko_driver.ConnectHandler", return_value=conn),
        patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=True),
        patch("app.services.netmiko_driver.sync_release_device_lock"),
    ):
        res = driver.push_configuration(
            device=device,
            config_commands=["interface XGigabitEthernet0/0/4", "undo port link-type", "quit"],
            credential=_lab_cred(),
        )
        assert res["status"] == "success"
        # Verify "y" was sent in response to [Y/N]:
        sent_cmds = [c.args[0] for c in conn.send_command.call_args_list]
        assert "y" in sent_cmds
