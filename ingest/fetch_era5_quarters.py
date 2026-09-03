"""Fetch the ERA5 panel a quarter at a time, resumably, with a time budget.

Request shape was chosen by measurement, not preference, and the measurement
changed twice:

    monthly    132 req/field   ~2 min compute, 15-46 min queue when throttled
    yearly      11 req/field   FAILED 3 of 3 -- one reached `running` and died
                               after two minutes, which is a resource limit at
                               execution rather than a queue timeout
    quarterly   44 req/field   22 s queue, 4 min compute, 5.65 MB, parses to
                               286,764 county-days across all 92 days

Monthly works but pays a queue wait 132 times. Yearly is not served at this
area and resolution. Quarterly is the largest shape Copernicus will actually
build, and it cuts the request count by two thirds.

Built for GitHub Actions as much as for a laptop: `--budget-minutes` stops the
run cleanly before a runner's six-hour ceiling, and everything already fetched
is skipped, so the next scheduled run continues from where this one stopped.

    python ingest/fetch_era5_quarters.py --field gust
    python ingest/fetch_era5_quarters.py --field gust --budget-minutes 300
    python ingest/fetch_era5_quarters.py --combine-only --field gust
"""

from __future__ import annotations

import argparse
import json
import time
import traceback
from pathlib import Path

import pandas as pd

from era5 import AREAS, DATASET, FIELDS, INTERIM, RAW, aggregate, build_overlay, load_counties

ROOT = Path(__file__).resolve().parents[1]
LOGDIR = Path(__file__).resolve().parent

FIELD_INDEX = {"gust": 0, "temp": 1, "precip": 2}
QUARTERS = {1: ["01", "02", "03"], 2: ["04", "05", "06"],
            3: ["07", "08", "09"], 4: ["10", "11", "12"]}
YEARS = range(2015, 2026)
AREA = "conus"


def fetch_quarter(client, year: int, q: int, variable: str, statistic: str) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    dest = RAW / f"{AREA}_{year}Q{q}_{statistic}_{variable[:24]}.nc"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    request = {
        "product_type": "reanalysis",
        "variable": [variable],
        "year": str(year),
        "month": QUARTERS[q],
        "day": [f"{d:02d}" for d in range(1, 32)],
        "daily_statistic": statistic,
        "time_zone": "utc+00:00",
        "frequency": "1_hourly",
        "area": AREAS[AREA],
    }
    tmp = dest.with_suffix(".part")
    client.retrieve(DATASET, request).download(str(tmp))
    tmp.replace(dest)
    return dest


def weights() -> pd.DataFrame:
    path = INTERIM / f"era5_weights_{AREA}.parquet"
    if path.exists():
        return pd.read_parquet(path)
    w = build_overlay(load_counties(), AREA)
    path.parent.mkdir(parents=True, exist_ok=True)
    w.to_parquet(path, index=False)
    return w


def combine(field: str) -> dict:
    """Merge quarterly parts with any monthly parts fetched earlier.

    The 28 gust and 26 temp months already on disk are not thrown away because
    the request shape changed. Months and quarters are deduplicated on
    (fips, day), so an overlapping quarter simply supersedes nothing.
    """
    frames = []
    for sub in (f"era5_{field}_parts", f"era5_{field}_quarters"):
        d = INTERIM / sub
        if d.exists():
            frames += [pd.read_parquet(f) for f in sorted(d.glob("*.parquet"))]
    if not frames:
        return {"parts": 0}
    df = pd.concat(frames, ignore_index=True).drop_duplicates(["fips", "day"])
    df = df.sort_values(["fips", "day"])
    df.to_parquet(INTERIM / f"era5_{field}_daily.parquet", index=False)
    return {
        "parts": len(frames),
        "county_days": int(len(df)),
        "counties": int(df["fips"].nunique()),
        "days": int(df["day"].nunique()),
        "first_day": str(df["day"].min()),
        "last_day": str(df["day"].max()),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--field", choices=sorted(FIELD_INDEX), required=True)
    ap.add_argument("--budget-minutes", type=float, default=0,
                    help="stop cleanly after this long; 0 means no limit")
    ap.add_argument("--combine-only", action="store_true")
    args = ap.parse_args()

    variable, statistic, column = FIELDS[FIELD_INDEX[args.field]]
    parts = INTERIM / f"era5_{args.field}_quarters"
    parts.mkdir(parents=True, exist_ok=True)

    if args.combine_only:
        print(json.dumps(combine(args.field), indent=2))
        return 0

    w = weights()
    import cdsapi

    client = cdsapi.Client()

    todo = [(y, q) for y in YEARS for q in (1, 2, 3, 4)]
    done, failed, skipped = [], [], 0
    started = time.time()
    budget = args.budget_minutes * 60

    print(f"{args.field}: {len(todo)} quarters, budget "
          f"{'none' if not budget else f'{args.budget_minutes:.0f} min'}", flush=True)

    # Months fetched before the shape changed still count. A quarter whose
    # three months are all present as monthly parts is already covered, and
    # re-requesting it would spend a queue slot to fetch data we have. For gust
    # that is all of 2015, all of 2016 and 2017Q1 -- nine requests not made.
    monthly = INTERIM / f"era5_{args.field}_parts"
    have_months = (
        {p.stem for p in monthly.glob("*.parquet")} if monthly.exists() else set()
    )

    for i, (year, q) in enumerate(todo, 1):
        part = parts / f"{year}Q{q}.parquet"
        if part.exists() and part.stat().st_size > 0:
            skipped += 1
            continue
        if all(f"{year}{m}" in have_months for m in QUARTERS[q]):
            print(f"  [{i:3}/{len(todo)}] {year}Q{q} already covered by monthly parts",
                  flush=True)
            skipped += 1
            continue
        if budget and (time.time() - started) > budget:
            print(f"  budget reached after {len(done)} fetched; stopping cleanly",
                  flush=True)
            break
        t0 = time.time()
        try:
            path = fetch_quarter(client, year, q, variable, statistic)
            agg = aggregate(path, w, column)
            agg.to_parquet(part, index=False)
            done.append(f"{year}Q{q}")
            print(f"  [{i:3}/{len(todo)}] {year}Q{q}  {len(agg):,} county-days  "
                  f"{time.time()-t0:.0f}s", flush=True)
        except Exception:
            failed.append(f"{year}Q{q}")
            print(f"  [{i:3}/{len(todo)}] {year}Q{q} FAILED", flush=True)
            traceback.print_exc()

    summary = {
        "field": args.field,
        "fetched_this_run": len(done),
        "already_present": skipped,
        "failed": failed,
        "minutes": round((time.time() - started) / 60, 1),
        "panel": combine(args.field),
    }
    (LOGDIR / f"{args.field}_quarters_log.json").write_text(
        json.dumps(summary, indent=2) + "\n"
    )
    print(json.dumps(summary, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
