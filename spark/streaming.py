"""A real HDFS-backed Structured Streaming query, with event-time windows.

Run with spark-submit, not with the API's Python interpreter.
Only aggregated results reach the shared dashboard volume; raw readings stay in HDFS.
"""

import json
import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, "/app")

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.streaming import StreamingQueryListener
from pyspark.sql.types import DoubleType, StringType, StructField, StructType, TimestampType

from common.storage import STATE_DIR, farm_config, now_iso, read_json, write_json

CONFIG = farm_config()
HDFS_URI = os.environ.get("HDFS_URI", "hdfs://namenode:9000")


def iso(value: datetime) -> str:
    return value.replace(tzinfo=timezone.utc).isoformat(timespec="milliseconds")


def classify(frame):
    """Spark SQL expressions evaluate the configured demo rules, worst severity wins."""
    alerts = F.lit(False)
    warnings = F.lit(False)
    messages = []
    for metric, rule in CONFIG["rules"].items():
        value = F.col(f"latest.{metric}")
        alerts = alerts | (value < rule["alert_min"]) | (value > rule["alert_max"])
        warnings = warnings | (value < rule["normal_min"]) | (value > rule["normal_max"])
        messages.extend(
            [
                F.when(value < rule["normal_min"], F.lit(f"{rule['label']} is low")),
                F.when(value > rule["normal_max"], F.lit(f"{rule['label']} is high")),
            ]
        )
    return frame.withColumn(
        "status", F.when(alerts, "alert").when(warnings, "attention").otherwise("normal")
    ).withColumn("reason", F.concat_ws("; ", *messages))


class ProgressListener(StreamingQueryListener):
    def onQueryStarted(self, event):
        previous = read_json(STATE_DIR / "progress.json", {})
        if previous.get("query_id") != str(event.id):
            previous = {"records_processed": 0, "batches_processed": 0, "last_batch_id": -1}
        previous.update(
            {"query_id": str(event.id), "status": "running", "started_at": now_iso(), "error": None}
        )
        write_json(STATE_DIR / "progress.json", previous)

    def onQueryProgress(self, event):
        progress = json.loads(event.progress.json)
        previous = read_json(STATE_DIR / "progress.json", {})
        # A replayed foreachBatch is harmless, and progress totals are idempotent by batch ID.
        if progress["batchId"] > previous.get("last_batch_id", -1):
            previous["records_processed"] = previous.get("records_processed", 0) + progress["numInputRows"]
            if progress["numInputRows"]:
                previous["batches_processed"] = previous.get("batches_processed", 0) + 1
        previous.update(
            {
                "last_batch_id": progress["batchId"],
                "status": "running",
                "heartbeat": now_iso(),
                "batch_records": progress["numInputRows"],
                "input_rows_per_second": round(progress["inputRowsPerSecond"], 2),
                "processing_rows_per_second": round(progress["processedRowsPerSecond"], 2),
                "batch_duration_ms": progress.get("durationMs", {}).get("triggerExecution", 0),
                "watermark": progress.get("eventTime", {}).get("watermark"),
                "state_rows": sum(item.get("numRowsTotal", 0) for item in progress.get("stateOperators", [])),
            }
        )
        write_json(STATE_DIR / "progress.json", previous)

    def onQueryIdle(self, event):
        pass

    def onQueryTerminated(self, event):
        previous = read_json(STATE_DIR / "progress.json", {})
        previous.update(
            {
                "status": "failed" if event.exception else "stopped",
                "error": event.exception,
                "heartbeat": now_iso(),
            }
        )
        write_json(STATE_DIR / "progress.json", previous)


def publish_batch(frame, batch_id: int) -> None:
    # Each reading updates 12 overlapping 60-second windows. Choose the most recent
    # event per zone, then the earliest window end containing it: the trailing minute
    # aligned to a 5-second boundary, rather than a mostly-future window.
    ranking = Window.partitionBy("zone_id").orderBy(
        F.col("latest.timestamp").desc(), F.col("window.end").asc()
    )
    latest = classify(frame.withColumn("rank", F.row_number().over(ranking)).filter("rank = 1"))
    rows = latest.collect()
    if not rows:
        return
    previous = read_json(STATE_DIR / "snapshot.json", {})
    if batch_id <= previous.get("batch_id", -1):
        return
    zones = {zone["zone_id"]: zone for zone in previous.get("zones", [])}
    history = previous.get("history", [])
    alerts = previous.get("alerts", [])
    for row in rows:
        reading = row.latest
        timestamp = iso(reading.timestamp)
        if row.zone_id in zones and timestamp <= zones[row.zone_id]["timestamp"]:
            continue
        point = {
            "zone_id": row.zone_id,
            "timestamp": timestamp,
            "moisture": reading.moisture,
            "temperature": reading.temperature,
            "ph": reading.ph,
            "scenario": reading.scenario,
            "status": row.status,
            "reason": row.reason or "All readings are within the demo ranges",
            "avg_moisture": round(row.avg_moisture, 2),
            "avg_temperature": round(row.avg_temperature, 2),
            "avg_ph": round(row.avg_ph, 3),
            "window_samples": row.samples,
            "window_start": iso(row.window.start),
            "window_end": iso(row.window.end),
        }
        old = zones.get(row.zone_id)
        if (old is None and row.status != "normal") or (old and old["status"] != row.status):
            alerts.append(
                {
                    "id": f"{batch_id}-{row.zone_id}",
                    "zone_id": row.zone_id,
                    "timestamp": timestamp,
                    "status": row.status,
                    "message": point["reason"]
                    if row.status != "normal"
                    else "Readings returned to the normal range",
                }
            )
        zones[row.zone_id] = point
        history.append(point)
    # Bounded display retention. HDFS retains the complete raw history separately.
    newest = max(zone["timestamp"] for zone in zones.values())
    newest_epoch = datetime.fromisoformat(newest).timestamp()
    history = [
        point
        for point in history
        if newest_epoch - datetime.fromisoformat(point["timestamp"]).timestamp() <= 900
    ][-900:]
    write_json(
        STATE_DIR / "snapshot.json",
        {
            "batch_id": batch_id,
            "processed_at": now_iso(),
            "latest_event_at": newest,
            "zones": sorted(zones.values(), key=lambda zone: zone["zone_id"]),
            "history": history,
            "alerts": alerts[-40:],
        },
    )
    print(f"Dashboard updated: batch={batch_id}, zones={len(rows)}, latest={newest}", flush=True)


def main() -> None:
    spark = (
        SparkSession.builder.appName("Fieldwise Soil Monitor")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.sql.streaming.noDataMicroBatches.enabled", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    # Wait for the simulator to create the input directory and for HDFS safe mode to end.
    filesystem = spark._jvm.org.apache.hadoop.fs.FileSystem.get(spark._jsc.hadoopConfiguration())
    raw_path = spark._jvm.org.apache.hadoop.fs.Path(f"{HDFS_URI}/farm/raw")
    while not filesystem.exists(raw_path):
        print("Waiting for /farm/raw in HDFS...", flush=True)
        time.sleep(2)
    schema = StructType(
        [
            StructField("zone_id", StringType()),
            StructField("timestamp", TimestampType()),
            StructField("moisture", DoubleType()),
            StructField("temperature", DoubleType()),
            StructField("ph", DoubleType()),
            StructField("scenario", StringType()),
        ]
    )
    readings = (
        spark.readStream.schema(schema)
        .option("maxFilesPerTrigger", 12)
        .json(f"{HDFS_URI}/farm/raw")
        .filter(F.col("zone_id").isin([zone["id"] for zone in CONFIG["zones"]]))
    )
    for name, lower, upper in (("moisture", 0, 100), ("temperature", -10, 70), ("ph", 0, 14)):
        readings = readings.filter(F.col(name).between(lower, upper))
    readings = readings.filter(F.col("timestamp").isNotNull())
    aggregated = (
        readings.withWatermark("timestamp", "2 minutes")
        .groupBy(F.window("timestamp", "60 seconds", "5 seconds"), "zone_id")
        .agg(
            F.avg("moisture").alias("avg_moisture"),
            F.avg("temperature").alias("avg_temperature"),
            F.avg("ph").alias("avg_ph"),
            F.count("*").alias("samples"),
            F.max(F.struct("timestamp", "moisture", "temperature", "ph", "scenario")).alias("latest"),
        )
    )
    spark.streams.addListener(ProgressListener())
    query = (
        aggregated.writeStream.outputMode("update")
        .foreachBatch(publish_batch)
        .option("checkpointLocation", f"{HDFS_URI}/farm/checkpoints/soil-v1")
        .trigger(processingTime=f"{os.environ.get('SPARK_TRIGGER_SECONDS', '5')} seconds")
        .queryName("soil-health")
        .start()
    )
    query.awaitTermination()


if __name__ == "__main__":
    main()
