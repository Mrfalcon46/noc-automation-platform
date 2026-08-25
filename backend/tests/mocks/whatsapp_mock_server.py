"""
Mock Server for Evolution API.
"""

from fastapi import FastAPI, HTTPException

mock_evolution_app = FastAPI(title="Mock Evolution API")


@mock_evolution_app.get("/instance/connectionState/{instance}")
def get_connection_state(instance: str):
    return {
        "instance": {
            "instanceName": instance,
            "state": "open",
        }
    }


@mock_evolution_app.get("/instance/connect/{instance}")
def get_connect_qr(instance: str):
    return {
        "pairingCode": "1234-5678",
        "code": "2@mockqrcodebase64==",
        "base64": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUg==",
    }


@mock_evolution_app.post("/message/sendText/{instance}")
def send_text(instance: str, payload: dict):
    if not payload.get("number") or not payload.get("text"):
        raise HTTPException(status_code=400, detail="Missing number or text")
    return {
        "key": {
            "remoteJid": f"{payload['number']}@s.whatsapp.net",
            "fromMe": True,
            "id": "MOCK_MSG_ID_12345",
        },
        "message": {
            "conversation": payload["text"],
        },
        "messageTimestamp": 1724600000,
        "status": "PENDING",
    }
