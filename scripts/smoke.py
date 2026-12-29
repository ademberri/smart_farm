#!/usr/bin/env python3
"""Exercise the actual running pipeline. No test doubles or extra dependencies.

Starts a temporary drought/watering scenario in Zone A and restores prior controls.
Run against the default demo with: python3 scripts/smoke.py
"""

import argparse
import csv
import io
import json
import time
from urllib.request import Request, urlopen


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()

    def request(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        with urlopen(
            Request(args.url + path, data=data, headers={"Content-Type": "application/json"}), timeout=12
        ) as response:
            return json.load(response)

    def wait_for(description, predicate):
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            try:
                result = request("/api/dashboard")
                if predicate(result):
                    print(f"PASS {description}", flush=True)
                    return result
            except Exception as exc:
                print(f"Waiting for API: {exc}", flush=True)
            time.sleep(2)
        raise AssertionError(f"Timed out: {description}")

    def zone(data):
        return next((row for row in data["snapshot"].get("zones", []) if row["zone_id"] == "zone-a"), {})

    original = request("/api/dashboard")["control"]
    try:
        request("/api/control", {"action": "resume"})
        baseline = wait_for(
            "HDFS contains files and Spark produces three zones",
            lambda data: (
                data["hdfs"]["files"] > 0
                and len(data["snapshot"].get("zones", [])) == 3
                and data["progress"].get("records_processed", 0) > 0
            ),
        )
        processed = baseline["progress"]["records_processed"]
        request("/api/control", {"action": "drought", "zone_id": "zone-a"})
        dry = wait_for(
            "drought travels through HDFS and Spark to an alert",
            lambda data: (
                zone(data).get("status") == "alert"
                and zone(data).get("scenario") == "drought"
                and data["progress"].get("records_processed", 0) > processed
            ),
        )
        assert zone(dry)["moisture"] < 20
        assert any(
            alert["zone_id"] == "zone-a" and alert["status"] == "alert" for alert in dry["snapshot"]["alerts"]
        )
        request("/api/control", {"action": "watering", "zone_id": "zone-a"})
        wet = wait_for(
            "watering restores the processed zone to normal",
            lambda data: zone(data).get("status") == "normal" and zone(data).get("scenario") == "watering",
        )
        assert zone(wet)["moisture"] >= 30
        with urlopen(args.url + "/api/export", timeout=10) as response:
            exported = list(csv.DictReader(io.StringIO(response.read().decode())))
        assert any(row["zone_id"] == "zone-a" and row["status"] == "alert" for row in exported)
        print(f"PASS CSV export includes actual alert history ({len(exported)} observations)", flush=True)
        request("/api/control", {"action": "pause"})
        # A pause drains the current buffer. Wait for acknowledgment and then verify
        # that generated counts stop, rather than expecting immediate Spark idleness.
        paused = wait_for(
            "simulator acknowledges pause", lambda data: data["generator"].get("status") == "paused"
        )
        generated = paused["generator"]["records_generated"]
        time.sleep(3)
        assert request("/api/dashboard")["generator"]["records_generated"] == generated
        print("PASS pause stops new sensor readings", flush=True)
    finally:
        for zone_id, scenario in original["scenarios"].items():
            request("/api/control", {"action": scenario, "zone_id": zone_id})
        request("/api/control", {"action": "pause" if original["paused"] else "resume"})
        print("Original simulation controls restored.", flush=True)


if __name__ == "__main__":
    main()
