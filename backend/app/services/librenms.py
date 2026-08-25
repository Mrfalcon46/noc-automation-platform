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
        settings = get_settings()
        self.base_url = (base_url or settings.LIBRENMS_URL).rstrip("/")
        self.api_token = api_token or settings.LIBRENMS_TOKEN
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
                return data.get("alerts", [])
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
                return data.get("devices", [])
        except httpx.HTTPError as exc:
            logger.error(f"Error fetching devices from LibreNMS: {exc}")
            raise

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
                return data.get("alerts", [])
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
                return data.get("devices", [])
        except httpx.HTTPError as exc:
            logger.error(f"Error fetching devices from LibreNMS (sync): {exc}")
            raise
