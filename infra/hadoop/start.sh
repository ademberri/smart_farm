#!/usr/bin/env bash
set -euo pipefail
# Named volumes are initially owned by root. Run the daemons as hadoop afterwards.
mkdir -p /data/name /data/data
chown -R hadoop:users /data
if [[ "$1" == "namenode" && ! -f /data/name/current/VERSION ]]; then
  su -s /bin/bash hadoop -c '/opt/hadoop/bin/hdfs namenode -format -nonInteractive'
fi
exec su -s /bin/bash hadoop -c "/opt/hadoop/bin/hdfs $1"
