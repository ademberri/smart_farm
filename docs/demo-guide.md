# A five-minute presentation

## 1. Explain the goal

“We simulate soil sensors in three growing zones. Hadoop stores the raw readings,
Spark processes them continuously, and a small UI shows what they mean.”

Point out moisture, temperature, and pH. Explain that all readings are synthetic,
while the Hadoop and Spark services are real.

## 2. Show the data arriving

Open **Data pipeline**. The first stage shows generated samples; HDFS shows actual
stored files; Spark shows processed input counts. The counts may differ briefly
because data is buffered and processed in batches.

Open the **Hadoop NameNode** link. Use **Utilities → Browse the file system** and
inspect `/farm/raw`. These are the original JSON readings. The DataNode stores their
blocks; the NameNode tracks their filenames and block locations.

## 3. Explain Spark

Open the Spark link and look for the application **Fieldwise Soil Monitor** and
query **soil-health**. Show completed jobs or SQL query plans. Depending on the Spark
UI version, streaming progress is also visible in the Structured Streaming section.

Explain that each trigger processes new files rather than re-reading the whole
dataset. Spark groups readings by zone and event-time window, calculates means,
and applies rules to each zone's newest reading. The 60-second means and latest
values serve different purposes: trend versus immediate status.

## 4. Make a change

Return to **Farm overview**, select Zone A, and press **Simulate drought**.
Give it around 20–35 seconds to reach the alert threshold through the full pipeline.

Watch the line fall, the zone's status change, and the new observation appear.
The status changes in Spark; the browser is only displaying its result.

Press **Simulate watering**. Moisture recovers and Spark returns the zone to Normal.
Open **Sensor readings**, filter Zone A, and show both the latest measurement and
its 60-second mean. Download CSV to show that the alert and recovery are retained.

## 5. Finish with the architecture

“HDFS answers: where do we keep the raw history? Spark answers: what do the new
readings tell us? The dashboard answers: what is happening in each farm zone?”

Mention the deliberate scope: one computer, one DataNode, Spark local mode, synthetic
data, and configurable educational thresholds. No claims about real crop diagnosis
or distributed performance are needed to demonstrate the two technologies.

Press **Reset** for Zone A and **Pause sensors** or stop the stack when finished.
