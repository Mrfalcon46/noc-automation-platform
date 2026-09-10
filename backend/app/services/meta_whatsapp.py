"""
Official Meta WhatsApp Cloud API Service (Graph API v20.0+).

Provides production-grade incident alerting via Meta's Business Platform:
  - Outbound pre-approved message templates with dynamic quick-reply buttons
  - Free-form text confirmations inside the active 24-hour customer service window
  - Precise Meta error code classification for instant failover to SMTP email
"""

import re
from typing import Any

import httpx

from app.config import get_settings
from app.core.logging import get_logger
from app.models.engineer import Engineer
from app.models.ticket import Ticket

logger = get_logger("services.meta_whatsapp")

# Non-retryable Meta API error codes where immediate email fallback must be triggered
NON_RETRYABLE_META_CODES = {
    131014,  # Template does not exist or not approved
    131030,  # Recipient phone number not in allowed test list
    131048,  # Invalid phone number format or not registered on WhatsApp
    131026,  # Message undeliverable
    131047,  # Re-engagement window required
    100,     # Invalid parameter / schema error
    190,     # Access token expired / invalid
}


def clean_whatsapp_number(phone: str | None) -> str:
    """Normalize phone number to international digits without '+' or spaces (Meta standard)."""
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    return digits.lstrip("0")


class MetaWhatsAppClient:
    """Client for Meta's WhatsApp Cloud API (Graph API v20.0+)."""

    def __init__(
        self,
        phone_number_id: str | None = None,
        api_token: str | None = None,
        template_name: str | None = None,
        template_lang: str | None = None,
    ) -> None:
        import os
        self.settings = get_settings()
        self.phone_number_id = (
            phone_number_id
            or os.environ.get("WHATSAPP_PHONE_NUMBER_ID")
            or self.settings.WHATSAPP_PHONE_NUMBER_ID
            or ""
        ).strip()
        self.api_token = (
            api_token
            or os.environ.get("WHATSAPP_API_TOKEN")
            or self.settings.WHATSAPP_API_TOKEN
            or ""
        ).strip()
        self.template_name = template_name or self.settings.WHATSAPP_TEMPLATE_NAME or "noc_incident_alert"
        self.template_lang = template_lang or self.settings.WHATSAPP_TEMPLATE_LANG or "en_US"
        self.base_url = f"https://graph.facebook.com/v20.0/{self.phone_number_id}/messages"
        self.headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
            "User-Agent": "NOC-Automation-Platform/1.0",
        }

    @property
    def is_configured(self) -> bool:
        """Verify whether Meta Cloud API is enabled and configured."""
        return bool(
            self.settings.WHATSAPP_CLOUD_ENABLED
            and self.phone_number_id
            and self.api_token
        )

    def _parse_meta_error(self, response: httpx.Response) -> dict[str, Any]:
        """Extract Meta error code and determine whether the error is retryable."""
        try:
            err_data = response.json().get("error", {})
            code = err_data.get("code")
            message = err_data.get("message", response.text)
            error_subcode = err_data.get("error_subcode")
            is_retryable = code not in NON_RETRYABLE_META_CODES
            return {
                "status": "error",
                "code": code,
                "subcode": error_subcode,
                "message": message,
                "retryable": is_retryable,
            }
        except Exception:
            return {
                "status": "error",
                "code": response.status_code,
                "message": response.text,
                "retryable": response.status_code >= 500,
            }

    def sync_send_incident_template(
        self,
        ticket: Ticket,
        engineer: Engineer,
        template_name: str | None = None,
        language_code: str | None = None,
    ) -> dict[str, Any]:
        """
        Send a pre-approved incident template message with quick-reply buttons.
        """
        if not self.is_configured:
            return {"status": "skipped", "reason": "Meta WhatsApp Cloud API not configured"}

        phone = clean_whatsapp_number(engineer.phone)
        if not phone:
            return {"status": "skipped", "reason": "Engineer has no valid phone number"}

        tpl_name = template_name or self.settings.WHATSAPP_TEMPLATE_NAME
        lang = language_code or self.settings.WHATSAPP_TEMPLATE_LANG

        device_str = (
            f"{ticket.device.hostname} ({ticket.device.ip_address})"
            if ticket.device
            else "Network Infrastructure"
        )

        payload: dict[str, Any] = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": phone,
            "type": "template",
            "template": {
                "name": tpl_name,
                "language": {"code": lang},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": str(ticket.id)},
                            {"type": "text", "text": str(ticket.priority)},
                            {"type": "text", "text": device_str[:120]},
                            {"type": "text", "text": str(ticket.title)[:120]},
                            {"type": "text", "text": str(engineer.name)[:60]},
                        ],
                    },
                    {
                        "type": "button",
                        "sub_type": "quick_reply",
                        "index": "0",
                        "parameters": [{"type": "payload", "payload": f"btn_ack_{ticket.id}"}],
                    },
                    {
                        "type": "button",
                        "sub_type": "quick_reply",
                        "index": "1",
                        "parameters": [{"type": "payload", "payload": f"btn_res_{ticket.id}"}],
                    },
                ],
            },
        }

        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(self.base_url, headers=self.headers, json=payload)
                if resp.is_success:
                    data = resp.json()
                    message_id = (data.get("messages", [{}])[0]).get("id")
                    logger.info(f"Meta template '{tpl_name}' dispatched to {phone} (Message ID: {message_id})")
                    return {"status": "sent", "recipient": phone, "message_id": message_id}
                else:
                    err = self._parse_meta_error(resp)
                    logger.warning(f"Meta API template dispatch failed: {err}")
                    return err
        except Exception as exc:
            logger.error(f"Network error calling Meta Graph API: {exc}")
            return {"status": "error", "message": str(exc), "retryable": True}

    def sync_send_text_message(self, phone: str, message: str) -> dict[str, Any]:
        """
        Send a free-form text message inside the active 24-hour service window.
        """
        if not self.is_configured:
            return {"status": "skipped", "reason": "Meta WhatsApp Cloud API not configured"}

        clean_number = clean_whatsapp_number(phone)
        if not clean_number:
            return {"status": "skipped", "reason": "Invalid phone number"}

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": clean_number,
            "type": "text",
            "text": {
                "preview_url": False,
                "body": message,
            },
        }

        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(self.base_url, headers=self.headers, json=payload)
                if resp.is_success:
                    data = resp.json()
                    message_id = (data.get("messages", [{}])[0]).get("id")
                    logger.info(f"Meta text message dispatched to {clean_number} (Message ID: {message_id})")
                    return {"status": "sent", "recipient": clean_number, "message_id": message_id}
                else:
                    err = self._parse_meta_error(resp)
                    logger.warning(f"Meta API text dispatch failed: {err}")
                    return err
        except Exception as exc:
            logger.error(f"Network error calling Meta Graph API: {exc}")
            return {"status": "error", "message": str(exc), "retryable": True}
