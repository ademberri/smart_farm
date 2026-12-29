# Fieldwise · Smart farm

A small, working demonstration of **Hadoop HDFS + Spark Structured Streaming**, with
simulated soil sensors and a live farm dashboard. No Kafka, database, or frontend
build tool is required.

```text
Three simulated zones
       │  soil moisture, temperature, pH (approximately every second)
       ▼
Hadoop HDFS   /farm/raw/*.json
       │  complete files published approximately every five seconds
       ▼
Spark Structured Streaming
       │  latest values, 60-second means, rule-based soil status
       ▼
Atomic result snapshot → FastAPI → Live dashboard
```

## Start the project

Requirements: Docker Engine or Docker Desktop with Compose, approximately **3 GB of
available RAM**, and several GB of disk space for the images. The first run downloads
the real Hadoop and Spark images and builds the small Python application.

From this directory:

```bash
docker compose up -d --build
```

Open **[the dashboard](http://localhost:8000)**. Allow around 30–90 seconds for HDFS and
the first Spark batch after the images have downloaded. Empty startup states are
intentional: the UI never substitutes mock results for Spark output.

| Service | Address | What to see |
| --- | --- | --- |
| Dashboard | http://localhost:8000 | Zones, soil measurements, charts, simulation controls |
| Hadoop NameNode | http://localhost:9870 | HDFS files, blocks, and the DataNode |
| Spark UI | http://localhost:4040 | Streaming query, completed jobs, SQL plans |
| API docs | http://localhost:8000/docs | Interactive API documentation |

All published ports bind to localhost. This is a local educational demo without
authentication, TLS, or Hadoop security configuration.

## Try it

1. Select **Zone A**, **Zone B**, or **Zone C** under the field illustration.
2. Press **Simulate drought**. Moisture falls gradually; the selected zone moves from
   Normal to Needs attention and eventually Alert.
3. Press **Simulate watering**. Moisture recovers, and Spark returns the zone to Normal.
4. Open **Data pipeline** to watch generated readings, actual HDFS file counts, and
   Spark's processed input counters. The service links open the real Hadoop and Spark UIs.
5. Open **Sensor readings**, filter by zone/status, and download the retained history
   with **Export CSV**.
6. **Pause sensors** stops new samples. Spark finishes any queued files. Resume to
   continue, or **Reset** to return a selected zone to its default conditions.

Readings usually reach the UI in 5–15 seconds. The first batch and an overloaded
computer can take longer. A scenario changes the simulator first; the soil status
changes only after those readings pass through HDFS and Spark.

The field illustration is an original diagram of the three zones, not a geographic map.

## Keep the files understandable

```text
smart farm/
├── compose.yaml              # Five services, startup checks, persistent volumes
├── .env.example              # Optional port and timing overrides
├── Makefile                  # Common run, development, and verification commands
├── common/
│   ├── farm.json              # Zone definitions and demo thresholds
│   ├── hdfs.py                # Minimal WebHDFS upload client
│   └── storage.py             # Atomic JSON snapshots and shared helpers
├── simulator/
│   ├── model.py               # Gradual synthetic sensor changes
│   └── main.py                # Sampling, buffering, retries, HDFS publishing
├── spark/
│   └── streaming.py           # The actual PySpark streaming job
├── api/
│   └── main.py                # Results API, scenario controls, CSV, static UI
├── frontend/
│   ├── index.html             # Accessible dashboard structure and SVG field plan
│   ├── styles.css             # Responsive layout and visual system
│   ├── app.js                 # Polling, chart, filters, navigation, controls
│   └── assets/                # Local font, its license, and favicon
├── infra/
│   ├── Dockerfile            # Shared Python image for API and simulator
│   └── hadoop/               # HDFS configuration and safe startup script
├── scripts/
│   ├── smoke.py               # Real drought → alert → watering integration check
│   └── verify_data.py         # Compare Spark results against raw HDFS readings
├── tests/                     # Sensor, storage, and API regression tests
└── docs/
    ├── architecture.md        # Pipeline, calculations, state, and tradeoffs
    ├── demo-guide.md          # A short presentation walkthrough
    └── design.md              # UI design decisions
```

## Configuration

The main place to change the farm is **[`common/farm.json`](common/farm.json)**.
It defines the three zones, initial values, colors, and normal/alert limits. Values
outside a normal limit need attention; values strictly beyond an alert limit trigger
an alert. The most severe measurement sets a zone's status. These are **demo rules**,
not crop-specific agronomic advice.

After changing Python, frontend files, or farm configuration:

```bash
docker compose up -d --build
docker compose restart spark
```

For timing or port changes, copy `.env.example` to `.env`, edit it, and run
`docker compose up -d --build` again. For example:

```dotenv
APP_PORT=8000
SAMPLE_INTERVAL=0.5
BATCH_INTERVAL=5
SPARK_TRIGGER_SECONDS=5
```

`SAMPLE_INTERVAL` accepts values of at least 0.1 seconds. Sampling pauses during a
failed upload rather than accumulating unlimited data in memory. Faster input does
not make the dashboard refresh faster than Spark's batch interval.

HDFS uses a single DataNode with replication set to 1. Spark uses **`local[2]`**, two
threads inside the real Spark container. YARN, MapReduce, and a separate Spark master
are intentionally omitted to keep the project small.

## Stop, inspect, and resume

```bash
docker compose ps
docker compose logs -f --tail=50 simulator spark app
docker compose down
docker compose up -d
```

`down` preserves all three named volumes: NameNode metadata, DataNode blocks, and
dashboard/control state. Spark recovers its query from the HDFS checkpoint on restart.
Sensor values themselves restart near their configured baselines; active scenarios
remain saved.

Inspect HDFS from the command line:

```bash
docker compose exec namenode hdfs dfs -ls /farm/raw
docker compose exec namenode hdfs dfs -ls /farm/checkpoints/soil-v1
docker compose exec namenode hdfs dfs -du -h /farm/raw
```

To intentionally erase **this project's** collected data and start from zero, run
`docker compose down -v`, then start again. This removes its three named volumes.
Keep raw data and checkpoint volumes together; deleting only one can make recovery fail.

## Verify the implementation

Python 3.10+ and Node.js are needed only for local development checks; the Docker
runtime contains its own Python installations.

```bash
make setup        # Create .venv and install development dependencies
make check        # Ruff, formatting, unit tests, JavaScript syntax, Compose validation
make smoke        # Test the actual running pipeline; restores previous controls
make verify-data  # Check Spark's latest values and all means against raw HDFS data
```

The smoke check deliberately simulates drought and watering in Zone A and checks
CSV output and sensor pause. It requires the Docker stack to be running. It restores
the original controls but leaves those observations in the demo's history.

`make dev` serves a local API/UI at http://localhost:8001 with reload and uses
`runtime/` for state. It is an isolated empty UI until it is given Spark snapshots;
the normal full-pipeline development workflow is `make up`.

## If something is not updating

- **The dashboard is starting:** check `docker compose ps` and
  `docker compose logs --tail=80 spark simulator`. The first JVM startup takes time.
- **HDFS has files but Spark is waiting:** inspect the Spark logs and UI at port 4040.
  The application name is `Fieldwise Soil Monitor`; the query is `soil-health`.
- **A zone stays unchanged:** check that sensors are resumed, then allow one upload
  and one Spark trigger. Controls affect the selected zone only.
- **A service restarts repeatedly:** check Docker memory availability and that ports
  8000, 9870, and 4040 are free. Customize ports in `.env` if needed.
- **Readings say delayed:** old values remain visible, but are marked stale after
  30 seconds. Check simulator errors and Spark logs before restarting the services.

## Scope and references

The dashboard retains up to 15 minutes of processed chart observations and the last
40 status transitions. HDFS keeps the complete raw history. Five-second files make
the short demo responsive; a long-running system would need larger batches and file
compaction. Stop the stack when you finish the demonstration.

Implementation references:
[Spark 3.5.8 Structured Streaming](https://spark.apache.org/docs/3.5.8/structured-streaming-programming-guide.html),
[Hadoop 3.4.2 WebHDFS](https://hadoop.apache.org/docs/r3.4.2/hadoop-project-dist/hadoop-hdfs/WebHDFS.html),
[official Hadoop images](https://hub.docker.com/r/apache/hadoop/tags), and
[official Spark images](https://hub.docker.com/_/spark).

The locally bundled [DM Sans](https://github.com/google/fonts/tree/main/ofl/dmsans)
font uses the SIL Open Font License, included alongside the font.
