"""
Unit tests for Meta WhatsApp Cloud API Service (Graph API v20.0+).
"""

from unittest.mock import MagicMock, patch

from app.models.device import Device
from app.models.engineer import Engineer
from app.models.ticket import Ticket
from app.services.meta_whatsapp import (
    MetaWhatsAppClient,
    clean_whatsapp_number,
)


def test_clean_whatsapp_number():
    assert clean_whatsapp_number("+1 (555) 123-4567") == "15551234567"
    assert clean_whatsapp_number("+91 98765 43210") == "919876543210"
    assert clean_whatsapp_number("09876543210") == "9876543210"
    assert clean_whatsapp_number(None) == ""
    assert clean_whatsapp_number("") == ""


def test_meta_client_not_configured():
    with patch("app.services.meta_whatsapp.get_settings") as mock_settings:
        mock_settings.return_value.WHATSAPP_CLOUD_ENABLED = False
        client = MetaWhatsAppClient()
        assert not client.is_configured

        ticket = Ticket(id=1, ticket_number="NOC-0001", title="Test", priority="P1")
        engineer = Engineer(name="Alice", phone="+15551234567")

        res = client.sync_send_incident_template(ticket, engineer)
        assert res["status"] == "skipped"


def test_meta_send_incident_template_payload():
    with patch("app.services.meta_whatsapp.get_settings") as mock_settings:
        mock_settings.return_value.WHATSAPP_CLOUD_ENABLED = True
        mock_settings.return_value.WHATSAPP_PHONE_NUMBER_ID = "10987654321"
        mock_settings.return_value.WHATSAPP_API_TOKEN = "test_meta_token"
        mock_settings.return_value.WHATSAPP_TEMPLATE_NAME = "noc_incident_alert"
        mock_settings.return_value.WHATSAPP_TEMPLATE_LANG = "en"

        client = MetaWhatsAppClient()
        assert client.is_configured

        device = Device(hostname="core-rtr-01", ip_address="10.0.0.1")
        ticket = Ticket(id=42, ticket_number="NOC-2026-0042", title="BGP Peer Down", priority="P1", device=device)
        engineer = Engineer(name="Bob Lead", phone="+919876543210")

        mock_resp = MagicMock()
        mock_resp.is_success = True
        mock_resp.json.return_value = {"messages": [{"id": "wamid.HBgLMTIzNDU="}]}

        with patch("httpx.Client.post", return_value=mock_resp) as mock_post:
            res = client.sync_send_incident_template(ticket, engineer)

            assert res["status"] == "sent"
            assert res["recipient"] == "919876543210"
            assert res["message_id"] == "wamid.HBgLMTIzNDU="

            mock_post.assert_called_once()
            _, kwargs = mock_post.call_args
            payload = kwargs["json"]

            assert payload["messaging_product"] == "whatsapp"
            assert payload["type"] == "template"
            template = payload["template"]
            assert template["name"] == "noc_incident_alert"

            # Check buttons have dynamic quick-reply payloads
            buttons = [c for c in template["components"] if c["type"] == "button"]
            assert len(buttons) == 2
            assert buttons[0]["parameters"][0]["payload"] == "btn_ack_42"
            assert buttons[1]["parameters"][0]["payload"] == "btn_res_42"


def test_meta_error_classification():
    with patch("app.services.meta_whatsapp.get_settings") as mock_settings:
        mock_settings.return_value.WHATSAPP_CLOUD_ENABLED = True
        mock_settings.return_value.WHATSAPP_PHONE_NUMBER_ID = "10987654321"
        mock_settings.return_value.WHATSAPP_API_TOKEN = "test_meta_token"

        client = MetaWhatsAppClient()

        # Non-retryable error (template not found)
        mock_resp = MagicMock()
        mock_resp.is_success = False
        mock_resp.json.return_value = {"error": {"code": 131014, "message": "Template does not exist"}}

        with patch("httpx.Client.post", return_value=mock_resp):
            ticket = Ticket(id=1, ticket_number="NOC-0001", title="Test", priority="P1")
            engineer = Engineer(name="Alice", phone="+15551234567")
            res = client.sync_send_incident_template(ticket, engineer)

            assert res["status"] == "error"
            assert res["code"] == 131014
            assert res["retryable"] is False
