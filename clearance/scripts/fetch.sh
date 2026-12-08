#!/bin/bash
# Sequential, resumable downloads of OSM France US regional extracts (Geofabrik is blocked by egress proxy)
C=/root/.ccr/ca-bundle.crt
B=https://download.openstreetmap.fr/extracts/north-america
for r in us-west us-south us-midwest us-northeast; do
  d=/home/claude/rigrange/raw/$r; mkdir -p "$d"; f="$d/$r-latest.osm.pbf"
  for attempt in $(seq 1 15); do
    curl -sS -L -C - --retry 3 --retry-delay 5 -m 7200 --cacert $C -o "$f" "$B/$r-latest.osm.pbf" && break
    echo "$(date -u +%T) $r retry $attempt"; sleep 10
  done
  curl -sS -m 60 --cacert $C -o "$d/$r.state.txt" "$B/$r.state.txt"
  echo "$(date -u +%T) DONE $r $(stat -c%s "$f") bytes" 
done
echo ALL_DOWNLOADS_FINISHED
