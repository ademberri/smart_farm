# Architecture and data contracts

## The five services

| Service | Responsibility | Persistent data |
| --- | --- | --- |
| `namenode` | HDFS namespace, file/block metadata, WebHDFS | `namenode-data` |
| `datanode` | HDFS blocks; actual raw readings and Spark checkpoints | `datanode-data` |
| `simulator` | Generate sensor samples; publish JSONL batches | Pending upload and counters in `dashboard-state` |
| `spark` | Stateful event-time aggregation and soil status rules | Checkpoints in HDFS; output snapshot in `dashboard-state` |
| `app` | Serve UI, results API, controls, and CSV downloads | Controls in `dashboard-state` |

```mermaid
flowchart LR
    UI[Dashboard] -->|scenario / pause| API[FastAPI]
    API -->|control.json| SIM[Sensor simulator]
    SIM -->|WebHDFS upload + rename| HDFS[(Hadoop HDFS)]
    HDFS -->|new complete JSON files| SPARK[Spark Structured Streaming]
    SPARK -->|snapshot.json + progress.json| API
    API -->|poll every 2 seconds| UI
```

Spark's computation runs in `local[2]` mode to fit on a laptop. HDFS still has separate
NameNode and DataNode services, and Spark reads it over the HDFS protocol. This is
real storage and streaming processing, with no distributed-performance claim.

## Raw sensor contract

One JSON object per line, with UTC event time:

```json
{"zone_id":"zone-a","timestamp":"2026-12-29T12:00:00.000+00:00","moisture":46.1,"temperature":23.5,"ph":6.4,"scenario":"normal"}
```

Moisture is a percentage, temperature is degrees Celsius, and pH is unitless.
Spark applies an explicit schema, discards unrecognized zones, missing timestamps,
and out-of-bounds readings. Inputs come only from the provided simulator.

## Ingestion and backpressure

1. Each zone produces samples at the configured interval using gradual movement
   toward a scenario target and small bounded noise.
2. A batch is saved as a pending upload in the shared state volume.
3. The simulator creates a file in `/farm/staging` through WebHDFS. WebHDFS redirects
   the upload to the DataNode, so both names resolve on the Compose network.
4. Once the upload is complete, HDFS atomically renames it into `/farm/raw`.
5. Spark's file source discovers only the completed, immutable file.

A stable filename lets the simulator retry if an acknowledgment is lost. A pending
batch survives a normal service restart. A failed upload pauses sampling and retries
instead of growing an unbounded queue. Sampling is approximate: upload time and
scheduler delays add small gaps. The partial in-memory sampling buffer is preserved
on SIGTERM, but an abrupt kill can lose unflushed samples. The generated-count field
is operational telemetry, not a transactional ingestion ledger.

## What Spark computes

`readStream.schema(...).json("hdfs://namenode:9000/farm/raw")` is the input source.
It reads at most 12 files per trigger and processes files in event time with:

- A two-minute watermark to bound state and tolerate modest late arrivals.
- 60-second windows sliding every five seconds, grouped by zone.
- Means for moisture, temperature, and pH; sample count; and the latest observation
  using Spark's `max(struct(timestamp, ...))` aggregation.
- Spark SQL rule expressions producing `normal`, `attention`, or `alert` from the
  latest measurements. Severity is the worst of the three measurements.

An observation belongs to 12 overlapping windows. The `foreachBatch` sink selects
the newest observation per zone and, for that observation, the earliest window end.
This gives a trailing minute aligned to five-second boundaries. The current window
is still open, so means use the samples that have actually arrived, rather than a
full 60 seconds during startup. The status uses the **latest values**, not the means,
so a rolling average cannot hide a new alert.

The complete raw stream never goes through the dashboard process. Spark collects
only at most three aggregated zone results per trigger. A small chart history and
status-transition history are derived from those aggregates.

`StreamingQueryListener` supplies actual input counts, rates, state rows, and trigger
durations. These operational counters can lag the snapshot by a moment because the
listener fires after batch completion. They are not hard-coded UI numbers.

## Output and controls

All shared-volume JSON is written to a temporary file, flushed, and atomically
replaced. The UI therefore sees a complete old snapshot or a complete new snapshot.
Each file has one writer:

| File | Writer | Purpose |
| --- | --- | --- |
| `control.json` | API | Global pause plus a scenario per zone |
| `generator.json` | Simulator | Heartbeat, upload state, counters, errors |
| `pending-batch.json` | Simulator | One durable upload waiting for acknowledgment |
| `snapshot.json` | Spark batch sink | Latest zone results, bounded history, transitions |
| `progress.json` | Spark listener | Query ID, batch IDs, input counts and durations |

The dashboard polls `/api/dashboard` every two seconds, with a five-second cache on
the actual HDFS content-summary request. Soil values come only from the Spark
snapshot; posting a scenario never modifies it. The API reports event-time freshness
separately from API liveness, marks readings stale after 30 seconds, and keeps old
values available for diagnosis.

The plain HTML/CSS/JavaScript frontend serves locally bundled assets. It has no
external chart, font, map, or JavaScript runtime dependency.

## Recovery and limitations

Spark checkpoints source offsets, window state, and query progress in
`/farm/checkpoints/soil-v1`. Restarting the stack with its volumes intact resumes the
query. The sink checks batch IDs to keep a replayed batch from duplicating display
history or status transitions; it still consumes the replayed stateful batch fully.
Progress totals also deduplicate batch IDs. The snapshot handoff and progress
listener are separate files, not a distributed transaction; an abrupt crash at a
commit boundary can leave operational counters briefly behind. Do not treat this
demo as an exactly-once billing or audit system.

The API uses a single Uvicorn process. Its control-file lock is process-local. Multiple
API replicas would require a proper shared control store. A single DataNode and
replication factor 1 provide persistence across container restarts, not resilience
to disk loss. Five-second tiny files are suitable for a short demonstration, and
need compaction for a long-running installation.

If the query's stateful schema or window definitions change, use a new checkpoint
path and a compatible fresh display state, or intentionally reset all project
volumes. Editing just thresholds or scenario targets does not change the query state
schema.
