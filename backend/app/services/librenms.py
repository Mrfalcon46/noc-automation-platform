"""
LibreNMS REST API Client.

Provides session-agnostic HTTP interaction with LibreNMS API (v0) for:
  - Polling active alerts
  - Acknowledging alerts
  - Fetching and synchronizing network device inventory
"""

from typing import Any

import httpx

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger("librenms.client")


class LibreNMSClient:
    """HTTP Client for communicating with LibreNMS API."""

    def __init__(self, base_url: str | None = None, api_token: str | None = None):
        self._explicit_url = base_url
        self._explicit_token = api_token
        self.reload_credentials()

    def reload_credentials(self) -> None:
        """Load the latest settings from environment and DB AppSetting table."""
        settings = get_settings()
        url = self._explicit_url or settings.LIBRENMS_URL
        token = self._explicit_token or settings.LIBRENMS_TOKEN

        # Check runtime AppSetting overrides from DB if not explicitly passed
        if not self._explicit_url or not self._explicit_token:
            try:
                from app.core.database import SessionLocal
                from app.models.setting import AppSetting
                from sqlalchemy import select
                with SessionLocal() as s:
                    if not self._explicit_url:
                        db_url = s.scalar(select(AppSetting.value).where(AppSetting.key == "LIBRENMS_URL"))
                        if db_url:
                            url = db_url
                    if not self._explicit_token:
                        db_token = s.scalar(select(AppSetting.value).where(AppSetting.key == "LIBRENMS_TOKEN"))
                        if db_token:
                            token = db_token
            except Exception:
                pass

        self.base_url = (url or "").rstrip("/")
        self.api_token = token or ""
        self.headers = {
            "X-Auth-Token": self.api_token,
            "Accept": "application/json",
            "User-Agent": "NOC-Automation-Platform/1.0",
        }

    async def reload_credentials_async(self, db: Any = None) -> None:
        """Asynchronously load runtime DB settings when within an AsyncSession."""
        if self._explicit_url and self._explicit_token:
            return

        settings = get_settings()
        url = self._explicit_url or settings.LIBRENMS_URL
        token = self._explicit_token or settings.LIBRENMS_TOKEN

        if db is not None:
            try:
                from app.models.setting import AppSetting
                from sqlalchemy import select
                if not self._explicit_url:
                    db_url = await db.scalar(select(AppSetting.value).where(AppSetting.key == "LIBRENMS_URL"))
                    if db_url:
                        url = db_url
                if not self._explicit_token:
                    db_token = await db.scalar(select(AppSetting.value).where(AppSetting.key == "LIBRENMS_TOKEN"))
                    if db_token:
                        token = db_token
            except Exception as exc:
                logger.debug(f"Could not load async settings: {exc}")

        self.base_url = (url or "").rstrip("/")
        self.api_token = token or ""
        self.headers = {
            "X-Auth-Token": self.api_token,
            "Accept": "application/json",
            "User-Agent": "NOC-Automation-Platform/1.0",
        }

    # ── Async Methods (FastAPI path) ─────────────────────────────
    async def get_alerts(self, state: int | None = None) -> list[dict[str, Any]]:
        """
        Fetch alerts from LibreNMS API.
        state: 0 = cleared, 1 = active, 2 = acknowledged, None = all
        """
        if not self.base_url or not self.api_token:
            logger.warning("LibreNMS URL or Token not configured, skipping alert fetch")
            return []

        url = f"{self.base_url}/api/v0/alerts"
        params = {}
        if state is not None:
            params["state"] = state

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url, headers=self.headers, params=params)
                response.raise_for_status()
                data = response.json()
                if isinstance(data, list):
                    return data
                alerts = data.get("alerts", [])
                if isinstance(alerts, dict):
                    return list(alerts.values())
                if isinstance(alerts, list):
                    return alerts
                return []
        except httpx.HTTPError as exc:
            logger.error(f"Error fetching alerts from LibreNMS: {exc}")
            raise

    async def acknowledge_alert(self, alert_id: int, message: str = "Acknowledged via NOC Automation") -> bool:
        """Acknowledge an alert in LibreNMS."""
        if not self.base_url or not self.api_token:
            logger.warning("LibreNMS URL or Token not configured, skipping ack")
            return False

        url = f"{self.base_url}/api/v0/alerts/{alert_id}"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.put(url, headers=self.headers, json={"message": message})
                response.raise_for_status()
                return True
        except httpx.HTTPError as exc:
            logger.error(f"Error acknowledging alert {alert_id} in LibreNMS: {exc}")
            return False

    async def get_devices(self) -> list[dict[str, Any]]:
        """Fetch all managed network devices from LibreNMS."""
        if not self.base_url or not self.api_token:
            logger.warning("LibreNMS URL or Token not configured, skipping device sync")
            return []

        url = f"{self.base_url}/api/v0/devices"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(url, headers=self.headers)
                response.raise_for_status()
                data = response.json()
                if isinstance(data, list):
                    return data
                devices = data.get("devices", [])
                if isinstance(devices, dict):
                    return list(devices.values())
                if isinstance(devices, list):
                    return devices
                return []
        except httpx.HTTPError as exc:
            logger.error(f"Error fetching devices from LibreNMS: {exc}")
            raise

    async def test_connection(self) -> dict[str, Any]:
        """Test live API connectivity and token authentication with LibreNMS server."""
        if not self.base_url or not self.api_token:
            return {"connected": False, "error": "LibreNMS URL or API Token is not configured."}

        url = f"{self.base_url}/api/v0/system"
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                response = await client.get(url, headers=self.headers)
                if response.status_code == 200:
                    data = response.json()
                    return {
                        "connected": True,
                        "status_code": 200,
                        "message": "Connection established successfully.",
                        "system": data.get("system") or data,
                    }
                elif response.status_code in (401, 403):
                    return {
                        "connected": False,
                        "status_code": response.status_code,
                        "error": "Authentication failed. Invalid API token.",
                    }
                # Fallback check against /api/v0/devices
                fallback = await client.get(f"{self.base_url}/api/v0/devices", headers=self.headers)
                if fallback.status_code == 200:
                    return {
                        "connected": True,
                        "status_code": 200,
                        "message": "Connected to LibreNMS device API successfully.",
                    }
                return {
                    "connected": False,
                    "status_code": response.status_code,
                    "error": f"LibreNMS returned HTTP {response.status_code}",
                }
        except httpx.ConnectError:
            return {"connected": False, "error": f"Cannot reach LibreNMS at {self.base_url} (Connection refused/unreachable)."}
        except httpx.TimeoutException:
            return {"connected": False, "error": f"Connection to {self.base_url} timed out (8s)."}
        except Exception as exc:
            return {"connected": False, "error": str(exc)}

    # ── Sync Methods (Celery Prefork Worker path) ────────────────
    def sync_get_alerts(self, state: int | None = None) -> list[dict[str, Any]]:
        """Synchronous alert fetch for Celery background tasks."""
        if not self.base_url or not self.api_token:
            logger.warning("LibreNMS URL or Token not configured, skipping alert fetch")
            return []

        url = f"{self.base_url}/api/v0/alerts"
        params = {}
        if state is not None:
            params["state"] = state

        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.get(url, headers=self.headers, params=params)
                response.raise_for_status()
                data = response.json()
                if isinstance(data, list):
                    return data
                alerts = data.get("alerts", [])
                if isinstance(alerts, dict):
                    return list(alerts.values())
                if isinstance(alerts, list):
                    return alerts
                return []
        except httpx.HTTPError as exc:
            logger.error(f"Error fetching alerts from LibreNMS (sync): {exc}")
            raise

    def sync_get_devices(self) -> list[dict[str, Any]]:
        """Synchronous device fetch for Celery background tasks."""
        if not self.base_url or not self.api_token:
            logger.warning("LibreNMS URL or Token not configured, skipping device sync")
            return []

        url = f"{self.base_url}/api/v0/devices"
        try:
            with httpx.Client(timeout=15.0) as client:
                response = client.get(url, headers=self.headers)
                response.raise_for_status()
                data = response.json()
                if isinstance(data, list):
                    return data
                devices = data.get("devices", [])
                if isinstance(devices, dict):
                    return list(devices.values())
                if isinstance(devices, list):
                    return devices
                return []
        except httpx.HTTPError as exc:
            logger.error(f"Error fetching devices from LibreNMS (sync): {exc}")
            raise

    async def get_device_ports(self, hostname_or_id: str | int) -> list[dict[str, Any]]:
        """Fetch SNMP-discovered ports/interfaces for a device from LibreNMS."""
        if not self.base_url or not self.api_token:
            return []

        url = f"{self.base_url}/api/v0/devices/{hostname_or_id}/ports"
        params = {"columns": "port_id,ifName,ifDescr,ifAlias,ifOperStatus,ifAdminStatus"}
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url, headers=self.headers, params=params)
                response.raise_for_status()
                data = response.json()
                ports = data.get("ports", []) if isinstance(data, dict) else data
                if isinstance(ports, dict):
                    return list(ports.values())
                return ports if isinstance(ports, list) else []
        except httpx.HTTPError as exc:
            logger.warning(f"Error fetching ports for '{hostname_or_id}' from LibreNMS: {exc}")
            return []
