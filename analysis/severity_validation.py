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
        s.gust_max_ms                        AS era5_gust_ms,
        s.gust_max_ms_cellmax                AS era5_gust_cellmax_ms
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
    if "era5_gust_cellmax_ms" in df.columns:
        df["ratio_cellmax"] = df["era5_gust_cellmax_ms"] / df["mag_ms"].replace(0, np.nan)
    return df


def stats_for(g: pd.DataFrame, col: str = "era5_gust_ms") -> dict:
    from scipy import stats as st

    g = g.dropna(subset=[col, "mag_ms"])
    if len(g) < 30:
        return {"n": int(len(g)), "note": "too few to report"}
    r, p = st.pearsonr(g["mag_ms"], g[col])
    rho, prho = st.spearmanr(g["mag_ms"], g[col])
    diff = g[col] - g["mag_ms"]
    ratio = g[col] / g["mag_ms"].replace(0, np.nan)
    return {
        "era5_column": col,
        "n": int(len(g)),
        "reported_mean_ms": round(float(g["mag_ms"].mean()), 2),
        "era5_mean_ms": round(float(g[col].mean()), 2),
        "mean_bias_ms": round(float(diff.mean()), 2),
        "median_ratio_era5_over_reported": round(float(ratio.median()), 3),
        "pearson_r": round(float(r), 4),
        "pearson_p": float(p),
        "spearman_rho": round(float(rho), 4),
        "spearman_p": float(prho),
        "pct_era5_below_reported": round(100 * float((diff < 0).mean()), 1),
    }


def discrimination(con: duckdb.DuckDBPyConnection, severity: pd.DataFrame) -> dict:
    """The test that decides whether the covariate is fit for its actual job.

    The comparison against reported MAGNITUDE asks whether ERA5 can rank storms
    against other storms. That is a harsh test and a partly unfair one: every
    county-day in it already carries a damage report, so the range is
    restricted to the extreme tail and the reported value is a *point* maximum
    that a 28 km cell cannot contain by construction.

    The pre-registration does not actually ask severity to rank storms. It asks
    it to *control* for how bad the weather was. So the question that matters is
    whether ERA5 separates a county-day that produced damaging wind from one
    that did not -- and that is measured here against every county-day in the
    fetched months, storm and calm alike.
    """
    from scipy import stats as st

    con.register("sev_disc", severity)
    d = con.execute(
        """
        WITH wind_days AS (
            SELECT DISTINCT c.fips, CAST(e.begin_utc_std AS DATE) AS day
            FROM storm_events e JOIN storm_event_county c USING (event_id)
            WHERE e.begin_utc_std IS NOT NULL
              AND e.event_type IN ('Thunderstorm Wind', 'High Wind', 'Strong Wind')
        )
        SELECT s.fips, s.day, s.gust_max_ms, s.gust_max_ms_cellmax,
               month(s.day) AS mo, (wd.fips IS NOT NULL) AS wind_storm
        FROM sev_disc s
        LEFT JOIN wind_days wd ON wd.fips = s.fips AND wd.day = s.day
        """
    ).df()

    def auc_for(sub: pd.DataFrame, col: str) -> dict:
        a = sub.loc[sub["wind_storm"], col].dropna()
        b = sub.loc[~sub["wind_storm"], col].dropna()
        if len(a) < 30 or len(b) < 30:
            return {"n": int(len(sub)), "note": "too few"}
        u, p = st.mannwhitneyu(a, b, alternative="greater")
        return {
            "county_days": int(len(sub)),
            "storm_days": int(len(a)),
            "storm_mean_ms": round(float(a.mean()), 2),
            "calm_mean_ms": round(float(b.mean()), 2),
            "auc": round(float(u / (len(a) * len(b))), 4),
            "cohens_d": round(
                float((a.mean() - b.mean()) / np.sqrt((a.var() + b.var()) / 2)), 3
            ),
            "p_value": float(p),
        }

    out = {"by_month": {}, "overall": auc_for(d, "gust_max_ms")}
    for mo, sub in d.groupby("mo"):
        out["by_month"][int(mo)] = auc_for(sub, "gust_max_ms")

    # A gust of 15 m/s is routine in Wyoming and remarkable in Alabama. Ranking
    # each county-day within its own county's distribution removes that, and
    # is the form the covariate should take.
    d["pct_in_county"] = d.groupby("fips")["gust_max_ms"].rank(pct=True)
    out["county_relative_percentile"] = auc_for(d, "pct_in_county")
    return out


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
    disc = discrimination(con, severity)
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
    if "era5_gust_cellmax_ms" in pairs.columns:
        results["measured_only_by_event_type_cellmax"] = {
            et: stats_for(g, "era5_gust_cellmax_ms")
            for et, g in measured.groupby("event_type")
        }
        results["measured_overall_cellmax"] = stats_for(measured, "era5_gust_cellmax_ms")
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
                    "era5_cellmax_mean_ms": (
                        round(float(g["era5_gust_cellmax_ms"].mean()), 2)
                        if "era5_gust_cellmax_ms" in g.columns else None
                    ),
                    "median_ratio_cellmax": (
                        round(float(g["ratio_cellmax"].median()), 3)
                        if "ratio_cellmax" in g.columns else None
                    ),
                }
            )
        results["measured_by_intensity_band"] = bands

    results["discrimination"] = disc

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

    mo = results.get("measured_overall_cellmax")
    if mo and "pearson_r" in mo:
        base = results["measured_overall"]
        print("\nmeasured overall, county mean vs county cell-max:")
        print(f"  {'area-weighted mean':30}{base['n']:>9,}{base['reported_mean_ms']:>10.1f}"
              f"{base['era5_mean_ms']:>8.1f}{base['median_ratio_era5_over_reported']:>8.2f}"
              f"{base['pearson_r']:>8.3f}{base['spearman_rho']:>8.3f}")
        print(f"  {'county cell maximum':30}{mo['n']:>9,}{mo['reported_mean_ms']:>10.1f}"
              f"{mo['era5_mean_ms']:>8.1f}{mo['median_ratio_era5_over_reported']:>8.2f}"
              f"{mo['pearson_r']:>8.3f}{mo['spearman_rho']:>8.3f}")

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
