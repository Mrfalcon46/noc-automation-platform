"""
Evolution API WhatsApp Client — Dedicated Self-Hosted Gateway.

Connects to the local Evolution API container to:
  - Send formatted incident alerts to assigned engineers
  - Fetch QR code & connection state for instant Web UI pairing
  - Provide sync (Celery) and async (FastAPI) message dispatching
"""

import asyncio
import re
from typing import Any

import httpx

from app.config import get_settings
from app.core.logging import get_logger
from app.models.alert import Alert
from app.models.device import Device
from app.models.ticket import Ticket

logger = get_logger("whatsapp.evolution")


def clean_phone_number(phone: str) -> str:
    """Normalize phone number to E.164 digits without symbols (e.g. '15551234567')."""
    digits = re.sub(r"\D", "", phone)
    return digits


class EvolutionAPIClient:
    """HTTP Client for the Evolution WhatsApp API Gateway."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        instance_name: str | None = None,
    ):
        settings = get_settings()
        self.base_url = (base_url or settings.EVOLUTION_API_URL or settings.WHATSAPP_GATEWAY_URL).rstrip("/")
        self.api_key = api_key or settings.EVOLUTION_API_KEY or settings.WHATSAPP_GATEWAY_KEY
        self.instance = instance_name or settings.EVOLUTION_INSTANCE_NAME or settings.WHATSAPP_INSTANCE_NAME
        self.headers = {
            "apikey": self.api_key,
            "apiKey": self.api_key,
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": "NOC-Automation-Platform/1.0",
        }

    @staticmethod
    def format_ticket_message(
        ticket: Ticket,
        alert: Alert | None = None,
        device: Device | None = None,
        engineer_name: str | None = None,
    ) -> str:
        """Construct structured WhatsApp Markdown notification message."""
        priority_icon = "🔴" if ticket.priority == "P1" else ("🟠" if ticket.priority == "P2" else "🟡")
        device_str = f"{device.hostname} ({device.ip_address})" if device else "Network Infrastructure"
        rule_str = alert.rule_name if alert else ticket.title

        return f"""{priority_icon} *NOC INCIDENT ALERT* {priority_icon}

🎫 *Ticket:* #{ticket.id} ({ticket.ticket_number})
⚡ *Priority:* {ticket.priority}
📍 *Device:* {device_str}
⚠️ *Incident:* {rule_str}
📝 *Description:* {ticket.description or 'No details provided'}
👨‍💻 *Assigned To:* {engineer_name or 'Unassigned'}
🕒 *Created:* {ticket.created_at.strftime('%Y-%m-%d %H:%M:%S UTC')}

----------------------------------------
*Reply with an action:*
👉 *ACK {ticket.id}* (or *ACK {ticket.ticket_number}*) — Acknowledge & take ownership
👉 *PROG {ticket.id}* — Mark In-Progress
👉 *RESOLVE {ticket.id}* — Mark Resolved
"""

    # ── Async Methods (FastAPI path) ─────────────────────────────
    async def send_text(self, phone: str, message: str) -> dict[str, Any]:
        """Send plain text or markdown message via Evolution API."""
        if not self.base_url or not self.api_key:
            logger.warning("Evolution API not configured, skipping WhatsApp dispatch")
            return {"status": "skipped", "message": "Evolution API not configured"}

        clean_number = clean_phone_number(phone)
        url = f"{self.base_url}/message/sendText/{self.instance}"
        payload = {
            "number": clean_number,
            "text": message,
            "options": {
                "delay": 1200,
                "presence": "composing",
                "linkPreview": False,
            },
        }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(url, headers=self.headers, json=payload)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError as exc:
            logger.error(f"Failed to send WhatsApp message to {phone}: {exc}")
            raise

    async def get_connection_status(self) -> dict[str, Any]:
        """Check instance connection state (open, connecting, close)."""
        if not self.base_url or not self.api_key:
            return {"state": "disconnected", "instance": self.instance, "error": "Evolution API not configured"}

        url = f"{self.base_url}/instance/connectionState/{self.instance}"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(url, headers=self.headers)
                if response.status_code in (400, 404):
                    return {"state": "not_created", "instance": self.instance}
                response.raise_for_status()
                data = response.json()
                instance_info = data.get("instance", {})
                return {"state": instance_info.get("state", "disconnected"), "instance": self.instance}
        except Exception as exc:
            logger.warning(f"Error checking Evolution API state: {exc}")
            return {"state": "error", "error": str(exc), "instance": self.instance}

    async def get_qr_code(self, phone_number: str | None = None) -> dict[str, Any]:
        """Retrieve QR code string/base64 or phone pairing code to link WhatsApp session."""
        if not self.base_url or not self.api_key:
            return {
                "status": "error",
                "message": "Evolution API is not configured. Please set EVOLUTION_API_URL and EVOLUTION_API_KEY.",
            }

        connect_url = f"{self.base_url}/instance/connect/{self.instance}"
        if phone_number:
            clean_digits = clean_phone_number(phone_number)
            if clean_digits:
                connect_url = f"{connect_url}?number={clean_digits}"

        create_url = f"{self.base_url}/instance/create"

        create_payload: dict[str, Any] = {
            "instanceName": self.instance,
            "token": self.api_key,
            "qrcode": True,
            "integration": "WHATSAPP-BAILEYS",
        }
        if phone_number:
            clean_digits = clean_phone_number(phone_number)
            if clean_digits:
                create_payload["number"] = clean_digits

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(connect_url, headers=self.headers)

                # If instance does not exist (400 or 404), provision it
                if response.status_code in (400, 404):
                    logger.info(f"Instance '{self.instance}' not found. Auto-provisioning via Evolution API...")
                    create_resp = await client.post(
                        create_url,
                        headers=self.headers,
                        json=create_payload,
                    )
                    if create_resp.status_code in (200, 201):
                        data = create_resp.json()
                    elif create_resp.status_code == 400 and ("already" in create_resp.text.lower() or "in use" in create_resp.text.lower()):
                        logger.info(f"Instance '{self.instance}' already exists in DB. Deleting and recreating...")
                        try:
                            await client.delete(f"{self.base_url}/instance/delete/{self.instance}", headers=self.headers)
                            await asyncio.sleep(1.0)
                        except Exception:
                            pass
                        retry_create = await client.post(create_url, headers=self.headers, json=create_payload)
                        if retry_create.status_code in (200, 201):
                            data = retry_create.json()
                        else:
                            retry_create.raise_for_status()
                            data = retry_create.json()
                    else:
                        create_resp.raise_for_status()
                        data = create_resp.json()
                else:
                    response.raise_for_status()
                    data = response.json()

                # If create response didn't contain QR directly, fetch from connect_url
                has_qr = bool(data.get("base64") or (data.get("qrcode") or {}).get("base64") or data.get("code") or (data.get("qrcode") or {}).get("code"))
                if not has_qr:
                    try:
                        conn_resp = await client.get(connect_url, headers=self.headers)
                        if conn_resp.status_code == 200:
                            data = conn_resp.json()
                    except Exception:
                        pass

                # Extract base64, pairing code, and raw Baileys code string
                raw_base64 = None
                pairing_code = None
                code_str = None

                if isinstance(data, dict):
                    # 1. Base64 QR image
                    raw_base64 = data.get("base64")
                    if not raw_base64 and isinstance(data.get("qrcode"), dict):
                        raw_base64 = data["qrcode"].get("base64")
                    if not raw_base64 and isinstance(data.get("instance"), dict):
                        raw_base64 = data["instance"].get("qrcode")

                    # 2. Pairing code (numeric for phone pairing)
                    pairing_code = (
                        data.get("pairingCode")
                        or (data.get("qrcode", {}).get("pairingCode") if isinstance(data.get("qrcode"), dict) else None)
                    )

                    # 3. Raw WhatsApp Baileys QR code string (only if it contains @)
                    raw_code = data.get("code") or (data.get("qrcode", {}).get("code") if isinstance(data.get("qrcode"), dict) else None)
                    if raw_code and "@" in str(raw_code):
                        code_str = str(raw_code)

                # If neither base64 nor code was returned and instance is not open,
                # the instance's QR limit was reached or session was disconnected.
                # Auto-restart the instance to force Baileys to emit a fresh QR socket!
                if not raw_base64 and not code_str:
                    instance_state = (data.get("instance") or {}).get("state") if isinstance(data, dict) else None
                    if instance_state != "open":
                        logger.info(f"Instance '{self.instance}' has no active QR. Restarting instance to force fresh QR code...")
                        restart_url = f"{self.base_url}/instance/restart/{self.instance}"
                        try:
                            await client.post(restart_url, headers=self.headers)
                            await asyncio.sleep(2.0)
                            retry_resp = await client.get(connect_url, headers=self.headers)
                            if retry_resp.status_code == 200:
                                retry_data = retry_resp.json()
                                if isinstance(retry_data, dict):
                                    raw_base64 = retry_data.get("base64") or (retry_data.get("qrcode") or {}).get("base64")
                                    pairing_code = pairing_code or retry_data.get("pairingCode") or (retry_data.get("qrcode") or {}).get("pairingCode")
                                    raw_code = retry_data.get("code") or (retry_data.get("qrcode") or {}).get("code")
                                    if raw_code and "@" in str(raw_code):
                                        code_str = str(raw_code)
                        except Exception as restart_err:
                            logger.warning(f"Auto-restart instance failed: {restart_err}")

                if raw_base64 and isinstance(raw_base64, str) and not raw_base64.startswith("data:image/"):
                    raw_base64 = f"data:image/png;base64,{raw_base64}"

                return {
                    "status": "success",
                    "base64": raw_base64,
                    "pairingCode": pairing_code,
                    "code": code_str,
                    "raw": data,
                }
        except httpx.HTTPStatusError as http_err:
            resp_body = ""
            try:
                resp_body = http_err.response.text[:300]
            except Exception:
                pass
            logger.error(f"Evolution API returned HTTP {http_err.response.status_code} ({connect_url}): {resp_body}")
            detail_msg = f"Evolution API returned HTTP {http_err.response.status_code}"
            if http_err.response.status_code in (401, 403):
                detail_msg += " (Unauthorized). Check that WHATSAPP_GATEWAY_KEY matches in both backend and whatsapp-gateway."
            elif resp_body:
                detail_msg += f": {resp_body}"
            return {
                "status": "error",
                "error": f"HTTP {http_err.response.status_code}",
                "detail": detail_msg,
            }
        except httpx.ConnectError as conn_err:
            logger.error(f"Failed connecting to Evolution API ({connect_url}): {conn_err}")
            return {
                "status": "error",
                "error": str(conn_err),
                "detail": f"Could not connect to WhatsApp gateway at {self.base_url} (Connection refused). The container may still be booting or running database migrations. Check 'docker compose logs whatsapp-gateway'.",
            }
        except Exception as exc:
            logger.error(f"Failed retrieving QR code from Evolution API ({connect_url}): {exc}")
            return {
                "status": "error",
                "error": str(exc),
                "detail": f"WhatsApp gateway error ({type(exc).__name__}): {exc}",
            }

    async def reset_session(self) -> dict[str, Any]:
        """Reset or recreate the WhatsApp instance to unblock stuck sessions."""
        if not self.base_url or not self.api_key:
            return {"status": "error", "message": "Evolution API not configured"}

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                logout_url = f"{self.base_url}/instance/logout/{self.instance}"
                delete_url = f"{self.base_url}/instance/delete/{self.instance}"
                create_url = f"{self.base_url}/instance/create"

                # 1. Logout
                try:
                    await client.delete(logout_url, headers=self.headers)
                except Exception:
                    pass

                # 2. Delete
                try:
                    await client.delete(delete_url, headers=self.headers)
                except Exception:
                    pass

                await asyncio.sleep(1.0)

                # 3. Create fresh instance
                create_resp = await client.post(
                    create_url,
                    headers=self.headers,
                    json={
                        "instanceName": self.instance,
                        "token": self.api_key,
                        "qrcode": True,
                        "integration": "WHATSAPP-BAILEYS",
                    },
                )
                logger.info(f"Re-created instance '{self.instance}': status={create_resp.status_code}")
                return {"status": "success", "message": "WhatsApp session cleanly reset. Ready for fresh pairing."}
        except Exception as exc:
            logger.warning(f"Failed to reset WhatsApp session: {exc}")
            return {"status": "error", "message": str(exc)}

    # ── Sync Methods (Celery Prefork Worker path) ────────────────
    def sync_send_text(self, phone: str, message: str) -> dict[str, Any]:
        """Synchronous message dispatch for Celery background tasks."""
        if not self.base_url or not self.api_key:
            logger.warning("Evolution API not configured, skipping WhatsApp dispatch")
            return {"status": "skipped", "message": "Evolution API not configured"}

        clean_number = clean_phone_number(phone)
        url = f"{self.base_url}/message/sendText/{self.instance}"
        payload = {
            "number": clean_number,
            "text": message,
            "options": {
                "delay": 1000,
                "presence": "composing",
                "linkPreview": False,
            },
        }

        try:
            with httpx.Client(timeout=10.0) as client:
                response = client.post(url, headers=self.headers, json=payload)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError as exc:
            logger.error(f"Failed to send WhatsApp message (sync) to {phone}: {exc}")
            raise
