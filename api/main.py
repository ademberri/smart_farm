"""Serve the dashboard and expose read-only Spark results plus demo controls."""

import csv
import io
import os
import threading
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from common.hdfs import HDFS
from common.storage import (
    STATE_DIR,
    age_seconds,
    default_control,
    farm_config,
    now_iso,
    read_json,
    write_json,
)

app = FastAPI(title="Fieldwise · Smart farm", version="1.0.0")
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
config = farm_config()
control_lock = threading.Lock()
hdfs_lock = threading.Lock()
hdfs_cache = {"checked_at": 0, "data": {"status": "waiting", "files": 0, "bytes": 0}}


class ControlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["normal", "drought", "watering", "heat", "acidic", "pause", "resume"]
    zone_id: str | None = None


def hdfs_status() -> dict:
    with hdfs_lock:
        if time.monotonic() - hdfs_cache["checked_at"] >= 5:
            try:
                summary = HDFS().request("/farm/raw", "GETCONTENTSUMMARY")["ContentSummary"]
                data = {
                    "status": "online",
                    "files": summary["fileCount"],
                    "bytes": summary["length"],
                    "error": None,
                }
            except Exception as exc:
                data = {**hdfs_cache["data"], "status": "unavailable", "error": str(exc)}
            hdfs_cache.update({"checked_at": time.monotonic(), "data": data})
        return dict(hdfs_cache["data"])


@app.get("/api/health", summary="Check the web service")
def health() -> dict:
    """Web service liveness. Pipeline readiness is reported separately in /api/dashboard."""
    return {"status": "ok"}


@app.get("/api/dashboard", summary="Read the live farm and pipeline")
def dashboard() -> dict:
    """Return Spark-produced soil results, real pipeline counters, and active controls.

    Missing results remain empty while the pipeline starts. Old results are marked stale.
    """
    snapshot = read_json(STATE_DIR / "snapshot.json", {})
    generator = read_json(STATE_DIR / "generator.json", {})
    progress = read_json(STATE_DIR / "progress.json", {})
    control = read_json(STATE_DIR / "control.json", default_control())
    freshness = age_seconds(snapshot.get("latest_event_at"))
    generator_age = age_seconds(generator.get("heartbeat"))
    generator["connected"] = generator_age is not None and generator_age < 10
    return {
        "server_time": now_iso(),
        "config": config,
        "control": control,
        "snapshot": snapshot,
        "generator": generator,
        "progress": progress,
        "hdfs": hdfs_status(),
        "freshness_seconds": freshness,
        "stale": freshness is None or freshness > 30,
        "ready": bool(snapshot.get("zones")),
        "service_ports": {
            "hdfs": int(os.environ.get("HDFS_UI_PORT", 9870)),
            "spark": int(os.environ.get("SPARK_UI_PORT", 4040)),
        },
    }


@app.post("/api/control", summary="Change a simulated sensor scenario")
def change_control(body: ControlRequest) -> dict:
    """Pause/resume all sensors, or change the scenario for one valid zone.

    This changes future simulated readings. Only Spark produces the displayed soil status.
    Unknown zones and zone actions without a zone return HTTP 400.
    """
    if body.action not in ("pause", "resume") and body.zone_id not in {
        zone["id"] for zone in config["zones"]
    }:
        raise HTTPException(status_code=400, detail="Choose a valid farm zone.")
    with control_lock:
        control = read_json(STATE_DIR / "control.json", default_control())
        if body.action in ("pause", "resume"):
            control["paused"] = body.action == "pause"
        else:
            control["scenarios"][body.zone_id] = body.action
        control["updated_at"] = now_iso()
        write_json(STATE_DIR / "control.json", control)
    return {
        "control": control,
        "message": "Simulation updated. New readings will pass through HDFS and Spark.",
    }


@app.get("/api/export", summary="Download the retained processed history")
def export() -> Response:
    """Download Spark's retained chart history as CSV, including UTC timestamps and 60-second means."""
    snapshot = read_json(STATE_DIR / "snapshot.json", {})
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "timestamp_utc",
            "zone_id",
            "moisture_percent",
            "temperature_celsius",
            "ph",
            "mean_moisture_60s",
            "mean_temperature_60s",
            "mean_ph_60s",
            "status",
        ]
    )
    for row in snapshot.get("history", []):
        writer.writerow(
            [
                row.get(key, "")
                for key in (
                    "timestamp",
                    "zone_id",
                    "moisture",
                    "temperature",
                    "ph",
                    "avg_moisture",
                    "avg_temperature",
                    "avg_ph",
                    "status",
                )
            ]
        )
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="fieldwise-soil-history.csv"'},
    )


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
