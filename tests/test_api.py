from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from api import main
from common.storage import default_control, now_iso, read_json, write_json


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "STATE_DIR", tmp_path)
    monkeypatch.setattr(main, "hdfs_status", lambda: {"status": "online", "files": 1, "bytes": 100})
    with TestClient(main.app) as test_client:
        yield test_client, tmp_path


def test_startup_is_empty_without_invented_soil_values(client):
    http, _ = client
    data = http.get("/api/dashboard").json()
    assert data["snapshot"] == {}
    assert data["ready"] is False
    assert data["stale"] is True
    assert data["generator"]["connected"] is False
    assert http.get("/api/health").json() == {"status": "ok"}


def test_scenario_changes_only_the_requested_zone(client):
    http, path = client
    response = http.post("/api/control", json={"action": "drought", "zone_id": "zone-b"})
    assert response.status_code == 200
    control = read_json(path / "control.json")
    assert control["scenarios"] == {"zone-a": "normal", "zone-b": "drought", "zone-c": "normal"}
    assert not (path / "snapshot.json").exists()


@pytest.mark.parametrize(
    "payload,status",
    [
        ({"action": "drought"}, 400),
        ({"action": "watering", "zone_id": "../other"}, 400),
        ({"action": "delete"}, 422),
        ({"action": "pause", "surprise": "value"}, 422),
    ],
)
def test_invalid_controls_do_not_write_state(client, payload, status):
    http, path = client
    assert http.post("/api/control", json=payload).status_code == status
    assert not (path / "control.json").exists()


def test_pause_resume_preserves_scenarios(client):
    http, path = client
    control = default_control()
    control["scenarios"]["zone-c"] = "watering"
    write_json(path / "control.json", control)
    assert http.post("/api/control", json={"action": "pause"}).json()["control"]["paused"]
    data = http.post("/api/control", json={"action": "resume"}).json()["control"]
    assert data["paused"] is False
    assert data["scenarios"]["zone-c"] == "watering"


def test_old_soil_readings_remain_visible_but_are_stale(client):
    http, path = client
    old = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    snapshot = {"latest_event_at": old, "zones": [{"zone_id": "zone-a", "moisture": 45}]}
    write_json(path / "snapshot.json", snapshot)
    write_json(path / "generator.json", {"heartbeat": now_iso()})
    data = http.get("/api/dashboard").json()
    assert data["ready"] and data["stale"]
    assert data["snapshot"] == snapshot
    assert data["generator"]["connected"]


def test_export_contains_actual_processed_history(client):
    http, path = client
    write_json(
        path / "snapshot.json",
        {
            "history": [
                {
                    "timestamp": "2026-01-01T12:00:00+00:00",
                    "zone_id": "zone-a",
                    "moisture": 42.5,
                    "temperature": 23,
                    "ph": 6.4,
                    "avg_moisture": 43.1,
                    "avg_temperature": 22.9,
                    "avg_ph": 6.4,
                    "status": "normal",
                }
            ]
        },
    )
    response = http.get("/api/export")
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    assert "zone-a,42.5,23,6.4,43.1,22.9,6.4,normal" in response.text


def test_dashboard_and_assets_are_served(client):
    http, _ = client
    assert "Fieldwise" in http.get("/").text
    assert http.get("/static/app.js").status_code == 200
    assert http.get("/static/assets/DM-Sans.ttf").status_code == 200
    assert http.get("/openapi.json").status_code == 200
