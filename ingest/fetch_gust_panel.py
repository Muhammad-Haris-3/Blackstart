"""Fetch and aggregate the full ERA5 gust panel, resumably.

132 monthly requests, 2015-2025. At roughly two to eight minutes each depending
on how busy the Copernicus queue is, this runs for most of a working day, so it
is built to be interrupted and restarted rather than babysat:

  - Raw monthly netCDFs are kept, and `fetch_month` skips any already on disk.
  - Each month is aggregated to counties and written to its own parquet, so a
    crash costs one month of work, not the run.
  - A failed month is logged and the run continues. Re-running picks up only
    what is missing.
  - The final concatenation is a separate step that can be run at any time on
    whatever months are present.

Monthly rather than yearly is deliberate and measured: the daily-statistics
product is derived on demand from the underlying hourly fields, so server cost
scales with the period requested. One month took 8m24s; one year was still
queued after 25 minutes. See ingest/era5.py.

    python ingest/fetch_gust_panel.py                 # fetch + aggregate all
    python ingest/fetch_gust_panel.py --combine-only  # rebuild the panel file
"""

from __future__ import annotations

import argparse
import json
import time
import traceback
from pathlib import Path

import pandas as pd

from era5 import FIELDS, INTERIM, aggregate, build_overlay, fetch_month, load_counties

ROOT = Path(__file__).resolve().parents[1]
PARTS = INTERIM / "era5_gust_parts"
PANEL = INTERIM / "era5_gust_daily.parquet"
LOG = Path(__file__).resolve().parent / "gust_panel_log.json"

YEARS = range(2015, 2026)
AREA = "conus"


def combine() -> dict:
    files = sorted(PARTS.glob("*.parquet"))
    if not files:
        return {"months": 0}
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    df = df.drop_duplicates(["fips", "day"])
    df.to_parquet(PANEL, index=False)
    return {
        "months": len(files),
        "county_days": int(len(df)),
        "counties": int(df["fips"].nunique()),
        "days": int(df["day"].nunique()),
        "first_day": str(df["day"].min()),
        "last_day": str(df["day"].max()),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--combine-only", action="store_true")
    ap.add_argument("--years", nargs="*", type=int)
    args = ap.parse_args()

    PARTS.mkdir(parents=True, exist_ok=True)

    if args.combine_only:
        print(json.dumps(combine(), indent=2))
        return 0

    weights_path = INTERIM / f"era5_weights_{AREA}.parquet"
    if weights_path.exists():
        weights = pd.read_parquet(weights_path)
    else:
        print("building county overlay ...", flush=True)
        weights = build_overlay(load_counties(), AREA)
        weights.to_parquet(weights_path, index=False)

    import cdsapi

    client = cdsapi.Client()
    variable, statistic, column = FIELDS[0]

    years = args.years or list(YEARS)
    todo = [(y, m) for y in years for m in range(1, 13)]
    done, failed = [], []
    started = time.time()

    for i, (year, month) in enumerate(todo, 1):
        part = PARTS / f"{year}{month:02d}.parquet"
        if part.exists() and part.stat().st_size > 0:
            done.append(f"{year}-{month:02d}")
            continue
        t0 = time.time()
        try:
            path = fetch_month(client, AREA, year, month, variable, statistic)
            agg = aggregate(path, weights, column)
            agg.to_parquet(part, index=False)
            done.append(f"{year}-{month:02d}")
            elapsed = time.time() - t0
            rate = (time.time() - started) / max(len(done), 1)
            remaining = (len(todo) - i) * rate / 3600
            print(
                f"  [{i:3}/{len(todo)}] {year}-{month:02d}  {len(agg):,} county-days  "
                f"{elapsed:.0f}s  (~{remaining:.1f}h left)",
                flush=True,
            )
        except Exception:
            failed.append(f"{year}-{month:02d}")
            print(f"  [{i:3}/{len(todo)}] {year}-{month:02d} FAILED", flush=True)
            traceback.print_exc()

    summary = {
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "hours": round((time.time() - started) / 3600, 2),
        "months_done": len(done),
        "months_failed": len(failed),
        "failed": failed,
        "panel": combine(),
    }
    LOG.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
