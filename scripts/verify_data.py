#!/usr/bin/env python3
"""Compare a real dashboard snapshot with the raw HDFS inputs behind it.

Run from the project root while the Docker stack is running. Uses the HDFS CLI in
the NameNode container, and checks the newest snapshot's values and window means.
"""

import argparse
import json
import subprocess
from urllib.request import urlopen


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8000")
    args = parser.parse_args()
    with urlopen(args.url + "/api/dashboard", timeout=12) as response:
        snapshot = json.load(response)["snapshot"]
    if not snapshot.get("zones"):
        raise SystemExit("No Spark results yet. Wait for the first batch and try again.")
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "namenode", "hdfs", "dfs", "-cat", "/farm/raw/*.json"],
        capture_output=True,
        text=True,
        check=True,
    )
    raw = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    for zone in snapshot["zones"]:
        rows = [
            row
            for row in raw
            if row["zone_id"] == zone["zone_id"]
            and zone["window_start"] <= row["timestamp"] < zone["window_end"]
            and row["timestamp"] <= zone["timestamp"]
        ]
        assert len(rows) == zone["window_samples"], (zone["zone_id"], len(rows), zone["window_samples"])
        newest = max(rows, key=lambda row: row["timestamp"])
        for metric, tolerance in (("moisture", 0.006), ("temperature", 0.006), ("ph", 0.0006)):
            assert newest[metric] == zone[metric], f"Latest {metric} differs from raw data"
            mean = sum(row[metric] for row in rows) / len(rows)
            assert abs(mean - zone[f"avg_{metric}"]) < tolerance, (metric, mean, zone[f"avg_{metric}"])
        print(f"PASS {zone['zone_id']}: latest values + all three means match {len(rows)} raw HDFS samples")


if __name__ == "__main__":
    main()
