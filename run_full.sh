#!/usr/bin/env bash
# Wait for the archive to finish downloading, then rebuild everything on all
# twelve years. Bounded so a stalled download cannot spin forever.
cd /c/projects/Blackstart
for i in $(seq 1 240); do
  n_csv=$(ls data/raw/eaglei_outages_*.csv 2>/dev/null | wc -l)
  n_part=$(ls data/raw/*.part 2>/dev/null | wc -l)
  if [ "$n_csv" -ge 12 ] && [ "$n_part" -eq 0 ]; then
    echo "archive complete: $n_csv years"
    break
  fi
  sleep 60
done
echo "=== build_store (all years) ==="
./.venv/Scripts/python.exe ingest/build_store.py
echo "=== coverage ==="
./.venv/Scripts/python.exe analysis/coverage.py
