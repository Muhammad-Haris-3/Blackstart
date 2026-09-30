"""Attach severity to the matched event table, in the form Amendment 3 requires.

Runs the moment the ERA5 fetches finish, and degrades gracefully before then:
wind alone if that is all that has landed, wind plus ice once temperature and
precipitation arrive. What it will not do is silently substitute a partial
severity measure for a complete one -- every output records which fields were
available when it was built.

Amendment 3 fixed three things about the form severity takes, and all three are
implemented here rather than left to the modelling step:

  Ordinal, county-relative.  ERA5 cannot rank intensity among reported storms
  (r = -0.054 against measured gusts) but separates storm days from ordinary
  ones well, and best in winter (AUC 0.949 in January against 0.686 in June).
  So the covariate is a *percentile of the county's own gust distribution*,
  banded. A gust of 15 m/s is routine in Wyoming and remarkable in Alabama;
  the raw value confuses the two and the percentile does not.

  Interacted with storm class.  Measurement quality differs by roughly a factor
  of three in effect size between convective and synoptic events. Treating them
  as one variable applies summer's poor measurement to winter's good one, so
  the class is carried as a column and the interaction is fitted downstream.

  Ice is not wind.  ERA5 single levels has no precipitation-type field, so the
  ice measure is a proxy -- precipitation falling on a day whose minimum
  temperature was at or below freezing -- and is named `freezing_precip_mm`
  rather than ice accretion, because that is what it is.

    python analysis/attach_severity.py
    python analysis/attach_severity.py --require-ice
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
OUT = Path(__file__).resolve().parent / "severity_attach_results.json"

# Storm classes. Convective events are a few kilometres across and are the ones
# ERA5 resolves worst; synoptic systems are hundreds and are resolved well.
CONVECTIVE = {
    "Thunderstorm Wind", "Hail", "Tornado", "Flash Flood", "Lightning",
    "Heavy Rain", "Funnel Cloud", "Dust Devil", "Waterspout",
}
SYNOPTIC = {
    "Winter Storm", "Winter Weather", "Heavy Snow", "Blizzard", "Ice Storm",
    "High Wind", "Strong Wind", "Cold/Wind Chill", "Extreme Cold/Wind Chill",
    "Frost/Freeze", "Sleet", "Lake-Effect Snow", "Freezing Fog", "Flood",
    "Coastal Flood", "Storm Surge/Tide", "Hurricane", "Tropical Storm",
    "High Surf", "Dense Fog",
}

# Bands of the county-relative percentile. Deliberately coarse: ERA5 supports
# an ordinal reading of "unusually windy for here" and does not support a
# continuous one.
BANDS = [0.0, 0.50, 0.80, 0.95, 0.99, 1.01]
BAND_LABELS = ["p0-50", "p50-80", "p80-95", "p95-99", "p99+"]


def load_severity() -> tuple[pd.DataFrame, dict]:
    """Whatever ERA5 fields have landed, keyed on county-day."""
    avail: dict[str, bool] = {}
    frames: list[pd.DataFrame] = []

    for field, cols in [
        ("gust", ["gust_max_ms", "gust_max_ms_cellmax"]),
        ("temp", ["temp_min_k", "temp_min_k_cellmax"]),
        ("precip", ["precip_m", "precip_m_cellmax"]),
    ]:
        path = INTERIM / f"era5_{field}_daily.parquet"
        avail[field] = path.exists()
        if not avail[field]:
            continue
        df = pd.read_parquet(path)
        keep = ["fips", "day"] + [c for c in cols if c in df.columns]
        frames.append(df[keep])

    if not frames:
        return pd.DataFrame(), avail

    sev = frames[0]
    for f in frames[1:]:
        sev = sev.merge(f, on=["fips", "day"], how="outer")
    sev["day"] = pd.to_datetime(sev["day"]).dt.date
    return sev, avail


def derive(sev: pd.DataFrame, avail: dict) -> pd.DataFrame:
    """County-relative percentiles, bands, and the ice proxy."""
    if "gust_max_ms" in sev:
        # Percentile within the county's own distribution across the panel.
        sev["gust_pct_in_county"] = sev.groupby("fips")["gust_max_ms"].rank(pct=True)
        sev["gust_band"] = pd.cut(
            sev["gust_pct_in_county"], BANDS, labels=BAND_LABELS, right=False
        ).astype(str)

    if avail.get("temp") and "temp_min_k" in sev:
        sev["temp_min_c"] = sev["temp_min_k"] - 273.15
    if avail.get("precip") and "precip_m" in sev:
        sev["precip_mm"] = sev["precip_m"] * 1000.0

    if {"temp_min_c", "precip_mm"} <= set(sev.columns):
        # Proxy, and named as one: ERA5 single levels carries no precipitation
        # type, so this is precipitation on a sub-freezing day, not measured
        # ice accretion.
        sev["freezing_precip_mm"] = np.where(
            sev["temp_min_c"] <= 0, sev["precip_mm"], 0.0
        )
        sev["ice_pct_in_county"] = (
            sev.groupby("fips")["freezing_precip_mm"].rank(pct=True)
        )
        sev["ice_band"] = pd.cut(
            sev["ice_pct_in_county"], BANDS, labels=BAND_LABELS, right=False
        ).astype(str)
    return sev


def attach(
    con: duckdb.DuckDBPyConnection,
    sev: pd.DataFrame,
    matched: str = "storm_matched",
) -> pd.DataFrame:
    """Join severity to matched events on the county-day of the outage peak.

    `matched` defaults to the registered primary join, so the pre-registered
    path is unchanged; analysis/robustness.py passes a variant match table.
    """
    con.register("sev", sev)
    q = f"""
    WITH typ AS (
        SELECT episode_id, event_type, count(*) AS k
        FROM storm_events WHERE episode_id IS NOT NULL
        GROUP BY ALL
    ),
    ep_class AS (
        -- Most frequent type, ties broken alphabetically (Amendment 10).
        SELECT t.episode_id,
               first(t.event_type ORDER BY t.k DESC, t.event_type) AS modal_event_type,
               any_value(g.measured_magnitude_kt) AS measured_magnitude_kt
        FROM typ t
        JOIN (
            SELECT episode_id,
                   max(CASE WHEN magnitude_type IN ('MG','MS') THEN magnitude END)
                       AS measured_magnitude_kt
            FROM storm_events WHERE episode_id IS NOT NULL
            GROUP BY episode_id
        ) g USING (episode_id)
        GROUP BY t.episode_id
    )
    SELECT
        m.*,
        CAST(m.peak_ts AS DATE)     AS peak_day,
        c.modal_event_type,
        c.measured_magnitude_kt,
        s.* EXCLUDE (fips, day)
    FROM {matched} m
    LEFT JOIN ep_class c USING (episode_id)
    LEFT JOIN sev s
      ON s.fips = m.fips AND s.day = CAST(m.peak_ts AS DATE)
    """
    d = con.execute(q).df()
    d["storm_class"] = np.where(
        d["modal_event_type"].isin(CONVECTIVE),
        "convective",
        np.where(d["modal_event_type"].isin(SYNOPTIC), "synoptic", "other"),
    )
    return d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--require-ice", action="store_true",
                    help="fail rather than proceed with wind-only severity")
    args = ap.parse_args()

    sev, avail = load_severity()
    if sev.empty:
        print("No ERA5 severity on disk yet. Run ingest/fetch_gust_panel.py first.")
        return 1
    if args.require_ice and not (avail.get("temp") and avail.get("precip")):
        print("Ice covariates not present and --require-ice was set. Stopping.")
        return 1

    sev = derive(sev, avail)

    con = duckdb.connect(str(DB))
    d = attach(con, sev)

    con.execute("DROP TABLE IF EXISTS matched_with_severity")
    con.execute("CREATE TABLE matched_with_severity AS SELECT * FROM d")
    con.close()

    d.to_parquet(INTERIM / "matched_with_severity.parquet", index=False)

    matched_sev = int(d["gust_max_ms"].notna().sum()) if "gust_max_ms" in d else 0
    results = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "fields_available": avail,
        "severity_is_complete": bool(avail.get("gust") and avail.get("temp")
                                     and avail.get("precip")),
        "severity_county_days": int(len(sev)),
        "severity_days_covered": int(sev["day"].nunique()),
        "matched_events": int(len(d)),
        "matched_with_gust": matched_sev,
        "pct_matched_with_gust": round(100 * matched_sev / max(len(d), 1), 2),
        "storm_class": d["storm_class"].value_counts().to_dict(),
        "gust_band": (
            d["gust_band"].value_counts().to_dict() if "gust_band" in d else {}
        ),
        "with_measured_magnitude": int(d["measured_magnitude_kt"].notna().sum()),
        "note": (
            "Severity is an ordinal county-relative percentile band, per "
            "Amendment 3; ERA5 supports an ordinal reading and not a continuous "
            "one. freezing_precip_mm is a proxy, not measured ice accretion."
        ),
    }
    OUT.write_text(json.dumps(results, indent=2, default=str) + "\n")

    print(json.dumps({k: results[k] for k in (
        "fields_available", "severity_is_complete", "severity_days_covered",
        "matched_events", "pct_matched_with_gust", "storm_class",
    )}, indent=2, default=str))
    if "gust_band" in d and d["gust_band"].notna().any():
        print("\ngust band (county-relative percentile of the peak day):")
        for b in BAND_LABELS:
            n = int((d["gust_band"] == b).sum())
            print(f"  {b:8} {n:>9,}")
    print(f"\nresults -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
