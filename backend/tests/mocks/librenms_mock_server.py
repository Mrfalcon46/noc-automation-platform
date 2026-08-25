"""
Standalone Mock LibreNMS API Server.

Emulates the LibreNMS REST API (v0) for local development and integration testing.
"""

from fastapi import FastAPI, HTTPException

mock_librenms_app = FastAPI(title="Mock LibreNMS API")

MOCK_DEVICES = [
    {
        "device_id": 1,
        "hostname": "sw-core-01",
        "sysName": "sw-core-01",
        "ip": "10.10.10.1",
        "os": "ios",
        "hardware": "Catalyst 9300",
        "version": "17.09.01",
        "location": "Datacenter Rack A1",
        "status": 1,
    },
    {
        "device_id": 2,
        "hostname": "sw-dist-01",
        "sysName": "sw-dist-01",
        "ip": "10.10.10.2",
        "os": "eos",
        "hardware": "Arista 7050SX",
        "version": "4.28.1F",
        "location": "Datacenter Rack A2",
        "status": 1,
    },
    {
        "device_id": 3,
        "hostname": "sw-access-01",
        "sysName": "sw-access-01",
        "ip": "10.10.10.11",
        "os": "linux",
        "hardware": "FRR Virtual Switch",
        "version": "8.5.0",
        "location": "Lab Rack 1",
        "status": 1,
    },
]

MOCK_ALERTS = [
    {
        "id": 101,
        "alert_id": 101,
        "device_id": 1,
        "hostname": "sw-core-01",
        "rule": "BGP Session Down",
        "severity": "critical",
        "state": 1,  # active
        "msg": "BGP peer 192.0.2.1 state changed to DOWN",
        "time_logged": "2026-08-25 10:00:00",
    },
    {
        "id": 102,
        "alert_id": 102,
        "device_id": 2,
        "hostname": "sw-dist-01",
        "rule": "Port Utilization > 90%",
        "severity": "warning",
        "state": 1,
        "msg": "Interface Ethernet1/1 bandwidth utilization is 94%",
        "time_logged": "2026-08-25 10:05:00",
    },
]


@mock_librenms_app.get("/api/v0/devices")
def get_devices():
    return {"status": "ok", "devices": MOCK_DEVICES, "count": len(MOCK_DEVICES)}


@mock_librenms_app.get("/api/v0/devices/{device_id}")
def get_device(device_id: int):
    for d in MOCK_DEVICES:
        if d["device_id"] == device_id:
            return {"status": "ok", "devices": [d]}
    raise HTTPException(status_code=404, detail="Device not found")


@mock_librenms_app.get("/api/v0/alerts")
def get_alerts(state: int | None = None):
    if state is not None:
        filtered = [a for a in MOCK_ALERTS if a["state"] == state]
        return {"status": "ok", "alerts": filtered, "count": len(filtered)}
    return {"status": "ok", "alerts": MOCK_ALERTS, "count": len(MOCK_ALERTS)}


@mock_librenms_app.put("/api/v0/alerts/{alert_id}")
def acknowledge_alert(alert_id: int, payload: dict | None = None):
    for a in MOCK_ALERTS:
        if a["id"] == alert_id:
            a["state"] = 2  # acknowledged
            return {"status": "ok", "message": "Alert acknowledged in LibreNMS"}
    raise HTTPException(status_code=404, detail="Alert not found")
