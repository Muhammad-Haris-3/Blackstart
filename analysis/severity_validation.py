"""Does ERA5 measure the wind that knocks the power out?

The pre-registration takes storm severity from reanalysis rather than from
Storm Events' own MAGNITUDE field, on the grounds that MAGNITUDE is populated
on under half of events and is a report rather than a measurement. That
reasoning is sound and it is also not a licence to use ERA5 unchecked.

A probe over Iowa on 2020-08-10 -- the Midwest derecho -- returned an ERA5
daily maximum gust of 53 km/h against measured gusts above 200 km/h. A 0.25
degree cell is roughly 28 km across and physically cannot resolve a derecho
core. If that understatement is systematic and correlated with event type,
then severity is under-controlled for exactly the storms that matter, and the
residual gets attributed to whatever else is in the model -- which in this
project is income.

So this module asks three questions, in order:

  1. Does ERA5 track wind that was actually *measured*? Storm Events records
     MAGNITUDE_TYPE: MG is a measured gust from an anemometer, EG is somebody's
     estimate. 176,658 of the wind reports are estimates and only about 69,000
     are measurements. Validating a physical model against an eyeball is a test
     of the eyeball, so the two are never pooled here.

  2. Does the agreement depend on the kind of storm? The hypothesis is that
     ERA5 handles High Wind -- synoptic, hundreds of kilometres wide -- well,
     and Thunderstorm Wind -- convective, a few kilometres wide -- badly.
     If so, the bias is not noise; it is a function of a variable that is
     itself correlated with restoration time.

  3. Is the disagreement large enough to change the design? Reported as a
     recommendation, with the amendment written if the answer is yes.

    python analysis/severity_validation.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "blackstart.duckdb"
INTERIM = ROOT / "data" / "interim"
OUT = Path(__file__).resolve().parent / "severity_validation_results.json"

KT_TO_MS = 0.514444

# Land wind events that report a gust. Marine categories are excluded: they
# have no land customers and their anemometers sit over water.
WIND_TYPES = ("Thunderstorm Wind", "High Wind", "Strong Wind")

MAG_TYPE_LABEL = {
    "MG": "measured gust",
    "EG": "estimated gust",
    "MS": "measured sustained",
    "ES": "estimated sustained",
}


def load_pairs(con: duckdb.DuckDBPyConnection, severity: pd.DataFrame) -> pd.DataFrame:
    """One row per (storm wind report, county, day) with ERA5 beside it."""
    con.execute("DROP TABLE IF EXISTS tmp_severity")
    con.register("severity_df", severity)
    con.execute("CREATE TEMP TABLE tmp_severity AS SELECT * FROM severity_df")

    q = f"""
    SELECT
        e.event_id, e.event_type, e.magnitude_type,
        e.magnitude                          AS mag_kt,
        c.fips,
        CAST(e.begin_utc_std AS DATE)        AS day,
        s.gust_max_ms                        AS era5_gust_ms
    FROM storm_events e
    JOIN storm_event_county c USING (event_id)
    JOIN tmp_severity s
      ON s.fips = c.fips AND s.day = CAST(e.begin_utc_std AS DATE)
    WHERE e.magnitude IS NOT NULL
      AND e.event_type IN {WIND_TYPES}
      AND e.begin_utc_std IS NOT NULL
    """
    df = con.execute(q).df()
    df["mag_ms"] = df["mag_kt"] * KT_TO_MS
    df["ratio"] = df["era5_gust_ms"] / df["mag_ms"].replace(0, np.nan)
    df["diff_ms"] = df["era5_gust_ms"] - df["mag_ms"]
    return df


def stats_for(g: pd.DataFrame) -> dict:
    from scipy import stats as st

    g = g.dropna(subset=["era5_gust_ms", "mag_ms"])
    if len(g) < 30:
        return {"n": int(len(g)), "note": "too few to report"}
    r, p = st.pearsonr(g["mag_ms"], g["era5_gust_ms"])
    rho, prho = st.spearmanr(g["mag_ms"], g["era5_gust_ms"])
    return {
        "n": int(len(g)),
        "reported_mean_ms": round(float(g["mag_ms"].mean()), 2),
        "era5_mean_ms": round(float(g["era5_gust_ms"].mean()), 2),
        "mean_bias_ms": round(float(g["diff_ms"].mean()), 2),
        "median_ratio_era5_over_reported": round(float(g["ratio"].median()), 3),
        "pearson_r": round(float(r), 4),
        "pearson_p": float(p),
        "spearman_rho": round(float(rho), 4),
        "spearman_p": float(prho),
        "pct_era5_below_reported": round(100 * float((g["diff_ms"] < 0).mean()), 1),
    }


def main() -> int:
    sev_path = INTERIM / "county_severity_daily.parquet"
    gust_only = INTERIM / "era5_gust_daily.parquet"
    src = sev_path if sev_path.exists() else gust_only
    if not src.exists():
        print(
            "No ERA5 severity on disk yet. Run ingest/era5.py (or the gust-only "
            "fetch) first -- validation cannot run without it."
        )
        return 1
    severity = pd.read_parquet(src)
    severity["day"] = pd.to_datetime(severity["day"]).dt.date

    con = duckdb.connect(str(DB), read_only=True)
    pairs = load_pairs(con, severity)
    con.close()

    if pairs.empty:
        print("No overlapping county-days between ERA5 and Storm Events.")
        return 1

    results: dict = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "pairs": int(len(pairs)),
        "years": sorted({d.year for d in pairs["day"]}),
        "note": (
            "ERA5 daily maximum 10m wind gust against Storm Events reported "
            "gust for the same county and day. Measured and estimated reports "
            "are never pooled: validating a physical model against an eyeball "
            "estimate tests the eyeball."
        ),
    }

    # 1. By how the report was obtained.
    by_type = {}
    for mt, g in pairs.groupby("magnitude_type"):
        by_type[f"{mt} ({MAG_TYPE_LABEL.get(mt, 'unknown')})"] = stats_for(g)
    results["by_magnitude_type"] = by_type

    # 2. By storm kind, measured reports only. This is the test that matters:
    #    if agreement depends on convective vs synoptic, the bias is a function
    #    of a variable correlated with restoration time.
    measured = pairs[pairs["magnitude_type"].isin(["MG", "MS"])]
    by_event = {}
    for et, g in measured.groupby("event_type"):
        by_event[et] = stats_for(g)
    results["measured_only_by_event_type"] = by_event
    results["measured_overall"] = stats_for(measured)
    results["estimated_overall"] = stats_for(
        pairs[pairs["magnitude_type"].isin(["EG", "ES"])]
    )

    # 3. Does ERA5 fail worse at the top end? An average that looks fine while
    #    the extremes are flattened is the failure mode that matters, because
    #    the extremes are the outages that last days.
    m = measured.dropna(subset=["era5_gust_ms", "mag_ms"]).copy()
    if len(m) >= 200:
        m["band"] = pd.cut(
            m["mag_kt"],
            [0, 40, 50, 60, 70, 200],
            labels=["<40kt", "40-50kt", "50-60kt", "60-70kt", "70kt+"],
        )
        bands = []
        for b, g in m.groupby("band", observed=True):
            if len(g) < 30:
                continue
            bands.append(
                {
                    "band": str(b),
                    "n": int(len(g)),
                    "reported_mean_ms": round(float(g["mag_ms"].mean()), 2),
                    "era5_mean_ms": round(float(g["era5_gust_ms"].mean()), 2),
                    "median_ratio": round(float(g["ratio"].median()), 3),
                }
            )
        results["measured_by_intensity_band"] = bands

    OUT.write_text(json.dumps(results, indent=2, default=str) + "\n")

    print(f"{results['pairs']:,} report-county-days, years {results['years']}\n")
    print(f"{'how the gust was obtained':32}{'n':>9}{'reported':>10}{'ERA5':>8}"
          f"{'ratio':>8}{'r':>8}{'rho':>8}")
    for k, v in results["by_magnitude_type"].items():
        if "n" in v and "pearson_r" in v:
            print(f"  {k:30}{v['n']:>9,}{v['reported_mean_ms']:>10.1f}"
                  f"{v['era5_mean_ms']:>8.1f}{v['median_ratio_era5_over_reported']:>8.2f}"
                  f"{v['pearson_r']:>8.3f}{v['spearman_rho']:>8.3f}")

    print(f"\n{'measured reports, by storm kind':32}{'n':>9}{'reported':>10}{'ERA5':>8}"
          f"{'ratio':>8}{'r':>8}{'rho':>8}")
    for k, v in results["measured_only_by_event_type"].items():
        if "pearson_r" in v:
            print(f"  {k:30}{v['n']:>9,}{v['reported_mean_ms']:>10.1f}"
                  f"{v['era5_mean_ms']:>8.1f}{v['median_ratio_era5_over_reported']:>8.2f}"
                  f"{v['pearson_r']:>8.3f}{v['spearman_rho']:>8.3f}")

    if "measured_by_intensity_band" in results:
        print(f"\n{'measured, by reported intensity':32}{'n':>9}{'reported':>10}"
              f"{'ERA5':>8}{'ratio':>8}")
        for b in results["measured_by_intensity_band"]:
            print(f"  {b['band']:30}{b['n']:>9,}{b['reported_mean_ms']:>10.1f}"
                  f"{b['era5_mean_ms']:>8.1f}{b['median_ratio']:>8.2f}")

    print(f"\nresults -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
