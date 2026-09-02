"""Export the blue-sky vs storm comparison for the front end.

The negative control in PREREGISTRATION.md section 5 is this: income should
predict restoration time during storms and *not* during ordinary blue-sky
outages -- squirrels, vehicles, failed transformers, planned work. If income
predicts blue-sky duration too, the storm result is not about storm response
and the design has a problem.

**This script deliberately does not compute that comparison yet.**

The negative control is an income-against-duration association. Running it
before the primary analysis means knowing part of the answer before the model
that is supposed to produce it has been fitted, and then choosing how to
present the primary in light of it. That is the exact failure the
pre-registration exists to prevent, and it would be a strange thing to commit
in the course of building the chart that advertises the project's rigour.

So the export ships in two halves:

  Real now      Everything that is not an income-against-duration association:
                population sizes, the marginal duration distributions of the
                storm and blue-sky sets, censoring rates, county and episode
                counts. These are exposure-side descriptives already reported
                in the milestone summaries.

  Null until M3 Every income-stratified cell, emitted with the right keys and a
                null value, flagged `status: "pending_m3"`. The front end can be
                built against the real schema and the numbers dropped in when
                the model runs.

Passing --unlock computes the income-stratified cells as well. It exists so the
step is one deliberate command rather than an accident, and it records in the
output that it was used.

    python analysis/export_negative_control.py
    python analysis/export_negative_control.py --unlock     # after M3
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "blackstart.duckdb"
INTERIM = ROOT / "data" / "interim"
OUTDIR = ROOT / "web" / "public" / "data"

BUCKETS = [
    ("under 1h", 0, 1),
    ("1-2h", 1, 2),
    ("2-4h", 2, 4),
    ("4-8h", 4, 8),
    ("8-24h", 8, 24),
    ("1-3d", 24, 72),
    ("over 3d", 72, 1e9),
]


def populations(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Every eligible event, labelled storm or blue-sky."""
    return con.execute(
        """
        SELECT
            g.fips, g.event_seq, g.year,
            g.restore_hours_from_peak AS restore_h,
            g.peak_frac_customers,
            g.customer_hours,
            g.right_censored,
            (m.episode_id IS NOT NULL) AS is_storm
        FROM event_eligibility g
        LEFT JOIN storm_matched m
               ON m.fips = g.fips AND m.event_seq = g.event_seq
        WHERE g.eligible
        """
    ).df()


def describe(d: pd.DataFrame) -> dict:
    if d.empty:
        return {}
    return {
        "events": int(len(d)),
        "counties": int(d["fips"].nunique()),
        "median_restore_h": round(float(d["restore_h"].median()), 2),
        "p90_restore_h": round(float(d["restore_h"].quantile(0.90)), 2),
        "p99_restore_h": round(float(d["restore_h"].quantile(0.99)), 2),
        "mean_restore_h": round(float(d["restore_h"].mean()), 3),
        "pct_right_censored": round(100 * float(d["right_censored"].mean()), 3),
        "pct_at_grid_floor": round(100 * float((d["restore_h"] == 0).mean()), 2),
        "total_customer_hours": round(float(d["customer_hours"].sum()), 0),
    }


def histogram(d: pd.DataFrame) -> list[dict]:
    n = max(len(d), 1)
    out = []
    for label, lo, hi in BUCKETS:
        m = int(((d["restore_h"] >= lo) & (d["restore_h"] < hi)).sum())
        out.append({"bucket": label, "n": m, "pct": round(100 * m / n, 3)})
    return out


def income_cells(d: pd.DataFrame, cov: pd.DataFrame) -> dict:
    """The negative control itself. Only reached under --unlock."""
    q = cov["median_hh_income"].dropna().quantile([0.25, 0.5, 0.75]).tolist()
    d = d.merge(cov[["fips", "median_hh_income"]], on="fips", how="inner")
    d = d[d["median_hh_income"].notna()].copy()
    d["income_q"] = np.digitize(d["median_hh_income"], q) + 1

    out = {}
    for name, sub in (("storm", d[d["is_storm"]]), ("blue_sky", d[~d["is_storm"]])):
        rows = []
        for qi in (1, 2, 3, 4):
            g = sub[sub["income_q"] == qi]
            if g.empty:
                continue
            rows.append(
                {
                    "income_quartile": qi,
                    "events": int(len(g)),
                    "median_restore_h": round(float(g["restore_h"].median()), 3),
                    "p90_restore_h": round(float(g["restore_h"].quantile(0.90)), 3),
                    "mean_restore_h": round(float(g["restore_h"].mean()), 3),
                }
            )
        out[name] = rows
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--unlock", action="store_true",
                    help="compute the income-stratified cells (only after M3)")
    args = ap.parse_args()

    OUTDIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB), read_only=True)
    d = populations(con)
    con.close()

    storm = d[d["is_storm"]]
    blue = d[~d["is_storm"]]

    payload: dict = {
        "meta": {
            "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "panel": "2015-2025",
            "outcome": "hours from peak customers-out to restoration below the floor",
            "grid_minutes": 15,
            "definition": {
                "storm": "matched to a NOAA storm episode within -6h/+24h of the "
                         "outage peak (pre-registered primary window)",
                "blue_sky": "eligible outage with no storm episode in that window "
                            "-- equipment failure, vehicles, animals, planned work",
            },
            "scope": "investor-owned utilities, geographically widespread storms",
        },
        "populations": {"storm": describe(storm), "blue_sky": describe(blue)},
        "duration_histogram": {
            "storm": histogram(storm),
            "blue_sky": histogram(blue),
        },
    }

    if args.unlock:
        cov = pd.read_parquet(INTERIM / "county_covariates.parquet")
        payload["by_income_quartile"] = {
            "status": "computed",
            "unlocked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "income_quartile_cuts": [
                int(x) for x in
                cov["median_hh_income"].dropna().quantile([0.25, 0.5, 0.75]).round(0)
            ],
            **income_cells(d, cov),
        }
    else:
        payload["by_income_quartile"] = {
            "status": "pending_m3",
            "why": (
                "The negative control is an income-against-duration association. "
                "Computing it before the primary model has been fitted would mean "
                "knowing part of the answer while deciding how to present the "
                "rest. Schema is final; values arrive with M3."
            ),
            "income_quartile_cuts": None,
            "storm": [
                {"income_quartile": q, "events": None, "median_restore_h": None,
                 "p90_restore_h": None, "mean_restore_h": None}
                for q in (1, 2, 3, 4)
            ],
            "blue_sky": [
                {"income_quartile": q, "events": None, "median_restore_h": None,
                 "p90_restore_h": None, "mean_restore_h": None}
                for q in (1, 2, 3, 4)
            ],
        }

    out = OUTDIR / "negative_control.json"
    out.write_text(json.dumps(payload, separators=(",", ":")))

    print(json.dumps(payload["populations"], indent=2))
    print(f"\nincome cells: {payload['by_income_quartile']['status']}")
    print(f"\n{'bucket':12}{'storm %':>10}{'blue-sky %':>12}")
    for a, b in zip(payload["duration_histogram"]["storm"],
                    payload["duration_histogram"]["blue_sky"]):
        print(f"{a['bucket']:12}{a['pct']:>10.2f}{b['pct']:>12.2f}")
    print(f"\nexported -> {out.relative_to(ROOT)} ({out.stat().st_size/1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
