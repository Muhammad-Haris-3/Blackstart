"""Fetch and aggregate one ERA5 field over the full panel, resumably.

The generalisation of fetch_gust_panel.py to the other two fields the ice proxy
needs -- daily minimum 2m temperature and daily total precipitation.

Runs one field at a time, and by default waits for any other ERA5 fetch to
finish first. Copernicus queues per user, so two concurrent loops do not double
throughput; they split it, and risk tripping rate limits. Chaining is slower to
start and faster to finish.

    python ingest/fetch_era5_field.py --field temp
    python ingest/fetch_era5_field.py --field precip --no-wait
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
LOGDIR = Path(__file__).resolve().parent

# FIELDS is [gust, temp, precip] in era5.py.
FIELD_BY_NAME = {"gust": 0, "temp": 1, "precip": 2}

YEARS = range(2015, 2026)
AREA = "conus"


def other_fetch_running() -> bool:
    """True while any month is still being fetched by another run.

    Detected by the presence of a .part file, which fetch_month writes while a
    download is in flight and renames away on success.
    """
    raw = ROOT / "data" / "raw" / "era5"
    return any(raw.glob("*.part"))


def wait_for_quiet(poll: int = 120, max_hours: float = 24.0) -> None:
    waited = 0.0
    while other_fetch_running() and waited < max_hours * 3600:
        time.sleep(poll)
        waited += poll
    if waited:
        print(f"  waited {waited/3600:.1f}h for the other fetch to go quiet", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--field", choices=sorted(FIELD_BY_NAME), required=True)
    ap.add_argument("--no-wait", action="store_true")
    ap.add_argument("--years", nargs="*", type=int)
    args = ap.parse_args()

    variable, statistic, column = FIELDS[FIELD_BY_NAME[args.field]]
    parts = INTERIM / f"era5_{args.field}_parts"
    panel = INTERIM / f"era5_{args.field}_daily.parquet"
    log = LOGDIR / f"{args.field}_panel_log.json"
    parts.mkdir(parents=True, exist_ok=True)

    if not args.no_wait:
        print("waiting for any in-flight ERA5 fetch to finish ...", flush=True)
        wait_for_quiet()

    weights_path = INTERIM / f"era5_weights_{AREA}.parquet"
    weights = (
        pd.read_parquet(weights_path)
        if weights_path.exists()
        else build_overlay(load_counties(), AREA)
    )

    import cdsapi

    client = cdsapi.Client()
    years = args.years or list(YEARS)
    todo = [(y, m) for y in years for m in range(1, 13)]
    done, failed = [], []
    started = time.time()

    print(f"fetching {args.field} ({variable}, {statistic}) for {len(todo)} months",
          flush=True)

    for i, (year, month) in enumerate(todo, 1):
        part = parts / f"{year}{month:02d}.parquet"
        if part.exists() and part.stat().st_size > 0:
            done.append(f"{year}-{month:02d}")
            continue
        t0 = time.time()
        try:
            path = fetch_month(client, AREA, year, month, variable, statistic)
            agg = aggregate(path, weights, column)
            agg.to_parquet(part, index=False)
            done.append(f"{year}-{month:02d}")
            rate = (time.time() - started) / max(len(done), 1)
            print(
                f"  [{i:3}/{len(todo)}] {year}-{month:02d}  {len(agg):,} rows  "
                f"{time.time()-t0:.0f}s  (~{(len(todo)-i)*rate/3600:.1f}h left)",
                flush=True,
            )
        except Exception:
            failed.append(f"{year}-{month:02d}")
            print(f"  [{i:3}/{len(todo)}] {year}-{month:02d} FAILED", flush=True)
            traceback.print_exc()

    files = sorted(parts.glob("*.parquet"))
    summary = {"field": args.field, "months_done": len(done), "months_failed": len(failed),
               "failed": failed, "hours": round((time.time() - started) / 3600, 2)}
    if files:
        df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
        df = df.drop_duplicates(["fips", "day"])
        df.to_parquet(panel, index=False)
        summary["panel"] = {
            "county_days": int(len(df)),
            "counties": int(df["fips"].nunique()),
            "days": int(df["day"].nunique()),
        }
    log.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
