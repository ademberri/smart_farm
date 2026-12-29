"""Sample every second; publish closed JSONL files to HDFS every five seconds."""

import json
import logging
import os
import random
import signal
import time
import uuid

from common.hdfs import HDFS
from common.storage import STATE_DIR, default_control, farm_config, now_iso, read_json, write_json
from simulator.model import Sensor

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("sensors")
running = True


def stop(signum, frame):
    global running
    running = False


def main() -> None:
    config = farm_config()
    interval = float(os.environ.get("SAMPLE_INTERVAL", 1))
    batch_interval = float(os.environ.get("BATCH_INTERVAL", 5))
    if interval < 0.1 or batch_interval < 1:
        raise ValueError("SAMPLE_INTERVAL must be >= 0.1 and BATCH_INTERVAL >= 1")
    hdfs = HDFS()
    sensors = [Sensor.from_zone(zone) for zone in config["zones"]]
    rng = random.Random()
    status = read_json(STATE_DIR / "generator.json", {})
    status.update(
        {"status": "starting", "error": None, "sample_interval": interval, "batch_interval": batch_interval}
    )
    pending_path = STATE_DIR / "pending-batch.json"
    pending = read_json(pending_path)
    buffer = []
    last_publish = time.monotonic()
    next_sample = time.monotonic()
    initialized = False
    while running:
        tick = time.monotonic()
        control = read_json(STATE_DIR / "control.json", default_control())
        if not initialized:
            try:
                for path in ("/farm/raw", "/farm/staging", "/farm/checkpoints"):
                    hdfs.mkdir(path)
                initialized = True
                log.info("HDFS directories ready")
            except Exception as exc:
                status.update({"status": "waiting", "error": str(exc), "heartbeat": now_iso()})
                write_json(STATE_DIR / "generator.json", status)
                time.sleep(2)
                continue
        # Backpressure: keep one durable pending upload; never grow an unbounded queue.
        if pending:
            try:
                hdfs.publish(pending["filename"], pending["payload"].encode())
                status["files_written"] = status.get("files_written", 0) + 1
                status["records_written"] = status.get("records_written", 0) + pending["count"]
                status["last_file"] = pending["filename"]
                status["last_write_at"] = now_iso()
                status["error"] = None
                pending_path.unlink(missing_ok=True)
                log.info("Published %s (%s readings)", pending["filename"], pending["count"])
                pending = None
                last_publish = time.monotonic()
                next_sample = time.monotonic()
            except Exception as exc:
                status.update({"status": "retrying", "error": str(exc), "heartbeat": now_iso()})
                write_json(STATE_DIR / "generator.json", status)
                log.warning("Upload will retry: %s", exc)
                time.sleep(2)
                continue
        if not control["paused"] and tick >= next_sample:
            timestamp = now_iso()
            for sensor in sensors:
                reading = sensor.sample(
                    control["scenarios"].get(sensor.zone_id, "normal"), timestamp, interval, rng
                )
                buffer.append(reading)
            status["records_generated"] = status.get("records_generated", 0) + len(sensors)
            next_sample = time.monotonic() + interval
        if buffer and (time.monotonic() - last_publish >= batch_interval or control["paused"]):
            pending = {
                "filename": f"sensors-{time.time_ns()}-{uuid.uuid4().hex[:8]}.json",
                "payload": "\n".join(json.dumps(row) for row in buffer) + "\n",
                "count": len(buffer),
            }
            write_json(pending_path, pending)
            buffer = []
        status.update(
            {
                "status": "paused" if control["paused"] else "running",
                "heartbeat": now_iso(),
                "buffered_records": len(buffer),
                "scenarios": control["scenarios"],
            }
        )
        write_json(STATE_DIR / "generator.json", status)
        time.sleep(min(interval, 0.2))
    # Preserve the tail for the next start, without interrupting an existing retry.
    if buffer and not pending:
        write_json(
            pending_path,
            {
                "filename": f"sensors-{time.time_ns()}.json",
                "payload": "\n".join(json.dumps(row) for row in buffer) + "\n",
                "count": len(buffer),
            },
        )
    status.update({"status": "stopped", "heartbeat": now_iso()})
    write_json(STATE_DIR / "generator.json", status)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    main()
