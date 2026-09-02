"""ERA5 reanalysis severity, aggregated to counties.

The pre-registration (§4) takes storm severity from reanalysis rather than from
Storm Events' own MAGNITUDE, which is populated on under half of events and is
a report rather than a measurement. This module fetches ERA5 daily statistics
over CONUS and area-weights them onto counties.

Three choices worth stating plainly:

  Daily, not hourly.  The `derived-era5-single-levels-daily-statistics` product
  returns daily maxima directly, which is roughly 1.2 GB for the panel against
  roughly 28 GB for the hourly fields it is derived from. The severity variable
  is a control for how bad the weather was on the day an outage peaked, and a
  daily maximum answers that. Hourly can be fetched for a subset later without
  changing anything else here.

  Area-weighted, not nearest-cell.  ERA5 is a 0.25 degree grid, about 28 km.
  Nearest-cell assignment is fine for a New England county and badly wrong for
  San Bernardino, which is larger than nine US states. The overlay is computed
  once and reused for every day of the panel.

  Two county vintages.  EAGLE-I reports Connecticut under the eight old
  counties until mid-2025 and the nine planning regions after, so geometry is
  loaded from both the 2020 and 2023 cartographic boundary files and a FIPS is
  resolved against whichever vintage contains it. Using one vintage silently
  drops whichever half of Connecticut it does not know about.

Requires a free Copernicus CDS account and API key in ~/.cdsapirc. Registration
is at https://cds.climate.copernicus.eu -- the ERA5 licence must be accepted on
the dataset page before any request will succeed.

    python ingest/era5.py --check          # verify credentials and geometry only
    python ingest/era5.py --years 2015     # fetch and aggregate one year
    python ingest/era5.py                  # the whole panel
"""

from __future__ import annotations

import argparse
import calendar
import json
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "era5"
GEO = ROOT / "data" / "raw" / "geo"
INTERIM = ROOT / "data" / "interim"
AUDIT = Path(__file__).resolve().parent / "era5_audit.json"

DATASET = "derived-era5-single-levels-daily-statistics"

# CONUS plus a margin. Alaska and Hawaii are fetched separately because a single
# box containing both would be mostly ocean.
AREAS = {
    "conus": [50.0, -125.0, 24.0, -66.0],   # N, W, S, E
    "alaska": [72.0, -170.0, 51.0, -129.0],
    "hawaii": [23.0, -161.0, 18.0, -154.0],
}

# (CDS variable, statistic, output column)
FIELDS = [
    ("10m_wind_gust_since_previous_post_processing", "daily_maximum", "gust_max_ms"),
    ("2m_temperature", "daily_minimum", "temp_min_k"),
    ("total_precipitation", "daily_sum", "precip_m"),
]

COUNTY_SHP = {
    2020: "https://www2.census.gov/geo/tiger/GENZ2020/shp/cb_2020_us_county_500k.zip",
    2023: "https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_us_county_500k.zip",
}

GRID = 0.25


def load_counties():
    """County polygons from both vintages, deduplicated by FIPS.

    The 2020 file is loaded first so its Connecticut counties win, and the 2023
    file contributes the planning regions the 2020 file has never heard of.
    Both appear in EAGLE-I, so both need geometry.
    """
    import geopandas as gpd

    GEO.mkdir(parents=True, exist_ok=True)
    frames = []
    for vintage, url in COUNTY_SHP.items():
        dest = GEO / f"cb_{vintage}_us_county_500k.zip"
        if not dest.exists() or dest.stat().st_size == 0:
            r = requests.get(url, timeout=(30, 300))
            r.raise_for_status()
            dest.write_bytes(r.content)
        g = gpd.read_file(f"zip://{dest.as_posix()}")
        # Rename only the id column. Uppercasing every column renames the
        # geometry column too, and a GeoDataFrame without a column literally
        # called "geometry" stops being one.
        geoid = next(c for c in g.columns if c.upper() == "GEOID")
        g = g.rename(columns={geoid: "fips"})[["fips", g.geometry.name]]
        if g.geometry.name != "geometry":
            g = g.rename_geometry("geometry")
        g["vintage"] = vintage
        frames.append(g)

    allg = pd.concat(frames, ignore_index=True)
    allg = allg.drop_duplicates("fips", keep="first")
    return allg.set_crs(frames[0].crs, allow_override=True)


def build_overlay(counties, area_key: str):
    """Grid-cell to county area weights for one fetch box.

    Weights sum to 1 within each county, so the county value is an
    area-weighted mean of the cells covering it. Computed in an equal-area
    projection: doing area arithmetic in degrees over-weights northern cells.
    """
    import geopandas as gpd
    from shapely.geometry import box

    north, west, south, east = AREAS[area_key]
    lats = np.arange(south, north + GRID / 2, GRID)
    lons = np.arange(west, east + GRID / 2, GRID)

    cells, lat_i, lon_i = [], [], []
    for la in lats:
        for lo in lons:
            cells.append(box(lo - GRID / 2, la - GRID / 2, lo + GRID / 2, la + GRID / 2))
            lat_i.append(round(float(la), 3))
            lon_i.append(round(float(lo), 3))
    grid = gpd.GeoDataFrame(
        {"lat": lat_i, "lon": lon_i}, geometry=cells, crs=counties.crs
    )

    sub = counties[counties.geometry.intersects(grid.union_all())]
    if sub.empty:
        return pd.DataFrame(columns=["fips", "lat", "lon", "weight"])

    ov = gpd.overlay(sub, grid, how="intersection", keep_geom_type=True)
    # US National Atlas equal area; areas in degrees are not areas.
    ov = ov.to_crs("EPSG:2163")
    ov["area"] = ov.geometry.area
    ov = ov[ov["area"] > 0]
    ov["weight"] = ov["area"] / ov.groupby("fips")["area"].transform("sum")
    return ov[["fips", "lat", "lon", "weight"]].reset_index(drop=True)


def fetch_year(client, area_key: str, year: int, variable: str,
               statistic: str) -> Path:
    """One request per year. Kept, but not the default -- it is slower.

    The reasoning for it was that a free CDS account is limited by queue
    position rather than bytes, so twelve months in one request should be one
    wait instead of twelve. Measured, that is wrong. This product is *derived*:
    a daily maximum is computed on demand from the 8,760 underlying hourly
    fields, so the server-side cost scales with the period requested, and the
    queue is not the binding constraint.

        one month, one variable, CONUS   succeeded in 8m 24s
        one year,  one variable, CONUS   still queued after 25 minutes

    Monthly requests are therefore the default. Retained here because a small
    multi-month request is still useful for backfilling a gap.
    """
    RAW.mkdir(parents=True, exist_ok=True)
    tag = f"{area_key}_{year}_{statistic}_{variable[:24]}"
    dest = RAW / f"{tag}.nc"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    request = {
        "product_type": "reanalysis",
        "variable": [variable],
        "year": str(year),
        "month": [f"{m:02d}" for m in range(1, 13)],
        "day": [f"{d:02d}" for d in range(1, 32)],
        "daily_statistic": statistic,
        "time_zone": "utc+00:00",
        "frequency": "1_hourly",
        "area": AREAS[area_key],
    }
    tmp = dest.with_suffix(".part")
    client.retrieve(DATASET, request).download(str(tmp))
    tmp.replace(dest)
    return dest


def fetch_month(client, area_key: str, year: int, month: int, variable: str,
                statistic: str) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    tag = f"{area_key}_{year}{month:02d}_{statistic}_{variable[:24]}"
    dest = RAW / f"{tag}.nc"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    ndays = calendar.monthrange(year, month)[1]
    request = {
        "product_type": "reanalysis",
        "variable": [variable],
        "year": str(year),
        "month": [f"{month:02d}"],
        "day": [f"{d:02d}" for d in range(1, ndays + 1)],
        "daily_statistic": statistic,
        "time_zone": "utc+00:00",
        "frequency": "1_hourly",
        "area": AREAS[area_key],
    }
    tmp = dest.with_suffix(".part")
    client.retrieve(DATASET, request).download(str(tmp))
    tmp.replace(dest)
    return dest


def aggregate(path: Path, weights: pd.DataFrame, column: str) -> pd.DataFrame:
    """Area-weighted county means for every day in one monthly file."""
    import xarray as xr

    ds = xr.open_dataset(path)
    var = list(ds.data_vars)[0]
    da = ds[var]

    lat_name = "latitude" if "latitude" in da.dims else "lat"
    lon_name = "longitude" if "longitude" in da.dims else "lon"
    time_name = [d for d in da.dims if d not in (lat_name, lon_name)][0]

    df = da.to_dataframe(name="value").reset_index()
    df = df.rename(columns={lat_name: "lat", lon_name: "lon", time_name: "day"})
    df["lat"] = df["lat"].round(3)
    df["lon"] = np.where(df["lon"] > 180, df["lon"] - 360, df["lon"]).round(3)
    df["day"] = pd.to_datetime(df["day"]).dt.date

    m = df.merge(weights, on=["lat", "lon"], how="inner")
    m["wv"] = m["value"] * m["weight"]
    out = (
        m.groupby(["fips", "day"], as_index=False)
        .agg(
            **{
                column: ("wv", "sum"),
                "_w": ("weight", "sum"),
                # The county maximum over intersecting cells, kept alongside the
                # area-weighted mean. These answer different questions and the
                # difference is not cosmetic: Storm Events records the worst
                # gust reported anywhere in a county, so validating against a
                # county *mean* measures the smoothing, not the reanalysis.
                f"{column}_cellmax": ("value", "max"),
            }
        )
    )
    # Renormalise where a county pokes outside the fetch box.
    out[column] = out[column] / out["_w"].replace(0, np.nan)
    ds.close()
    return out.drop(columns=["_w"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int)
    ap.add_argument("--areas", nargs="*", default=["conus"])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--gust-only", action="store_true",
                    help="fetch only 10m wind gust, one request per year")
    args = ap.parse_args()

    INTERIM.mkdir(parents=True, exist_ok=True)
    audit: dict = {"built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    print("loading county geometry ...", flush=True)
    counties = load_counties()
    audit["counties_with_geometry"] = int(len(counties))
    print(f"  {len(counties):,} counties across both vintages", flush=True)

    weights = {}
    for area in args.areas:
        print(f"building {area} grid overlay ...", flush=True)
        w = build_overlay(counties, area)
        weights[area] = w
        print(f"  {w['fips'].nunique():,} counties, {len(w):,} cell-county pairs",
              flush=True)
    audit["overlay"] = {
        a: {"counties": int(w["fips"].nunique()), "pairs": int(len(w))}
        for a, w in weights.items()
    }
    for a, w in weights.items():
        w.to_parquet(INTERIM / f"era5_weights_{a}.parquet", index=False)

    if args.check:
        try:
            import cdsapi

            cdsapi.Client()
            audit["cds_credentials"] = "found"
            print("\nCDS credentials found.")
        except Exception as exc:
            audit["cds_credentials"] = f"missing: {exc}"
            print(
                "\nNo usable CDS credentials. Register free at "
                "https://cds.climate.copernicus.eu, accept the ERA5 licence on "
                "the dataset page, and put your key in ~/.cdsapirc.\n"
                f"  ({exc})"
            )
        AUDIT.write_text(json.dumps(audit, indent=2, default=str) + "\n")
        return 0

    import cdsapi

    client = cdsapi.Client()
    years = args.years or list(range(2015, 2026))

    if args.gust_only:
        # The validation path: one variable, one request per year, written to
        # its own file so it cannot be mistaken for the full severity panel.
        variable, statistic, column = FIELDS[0]
        parts = []
        for area in args.areas:
            for year in years:
                for month in range(1, 13):
                    path = fetch_month(client, area, year, month, variable, statistic)
                    print(f"  aggregating {path.name} ...", flush=True)
                    parts.append(aggregate(path, weights[area], column))
        if parts:
            gust = pd.concat(parts, ignore_index=True)
            gust = gust.groupby(["fips", "day"], as_index=False).max()
            gust.to_parquet(INTERIM / "era5_gust_daily.parquet", index=False)
            audit["gust_rows"] = int(len(gust))
            audit["gust_counties"] = int(gust["fips"].nunique())
            audit["gust_days"] = int(gust["day"].nunique())
        AUDIT.write_text(json.dumps(audit, indent=2, default=str) + "\n")
        print(json.dumps(audit, indent=2, default=str))
        return 0

    frames = []
    for area in args.areas:
        for year in years:
            for month in range(1, 13):
                per_field = None
                for variable, statistic, column in FIELDS:
                    path = fetch_month(client, area, year, month, variable, statistic)
                    part = aggregate(path, weights[area], column)
                    per_field = part if per_field is None else per_field.merge(
                        part, on=["fips", "day"], how="outer"
                    )
                if per_field is not None:
                    frames.append(per_field)
                print(f"  {area} {year}-{month:02d} done", flush=True)

    if frames:
        sev = pd.concat(frames, ignore_index=True)
        sev = sev.groupby(["fips", "day"], as_index=False).first()
        sev["gust_max_kmh"] = sev["gust_max_ms"] * 3.6
        sev["temp_min_c"] = sev["temp_min_k"] - 273.15
        sev["precip_mm"] = sev["precip_m"] * 1000.0
        # Freezing-precipitation proxy: measurable precipitation on a day whose
        # minimum 2m temperature was at or below freezing. ERA5 single levels
        # carries no precipitation-type field, so this is a proxy and is named
        # as one rather than called ice accretion.
        sev["freezing_precip_mm"] = np.where(
            sev["temp_min_c"] <= 0, sev["precip_mm"], 0.0
        )
        sev.to_parquet(INTERIM / "county_severity_daily.parquet", index=False)
        audit["severity_rows"] = int(len(sev))
        audit["counties"] = int(sev["fips"].nunique())
        audit["days"] = int(sev["day"].nunique())

    AUDIT.write_text(json.dumps(audit, indent=2, default=str) + "\n")
    print(json.dumps(audit, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
