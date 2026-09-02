"""NOAA Storm Events: the exposure side of the join.

EAGLE-I says how many customers were out in a county at a UTC instant. Storm
Events says a severe weather event happened somewhere, some time, in local
time, described in free text. There is no key between them, and three separate
things have to be reconciled before there can be:

  Geography  Events are filed against either a county (CZ_TYPE 'C') or an NWS
             forecast zone (CZ_TYPE 'Z'). Zones are not counties and do not
             nest inside them. Zone-filed events cannot be placed on a county
             without the NWS zone correlation file, so they are counted and
             set aside rather than quietly dropped.

  Time       BEGIN_DATE_TIME is local. CZ_TIMEZONE carries a standard-time
             offset ("EST-5", "CST-6"). NOAA's own documentation is not
             consistent about whether summer events are filed in local
             standard or local daylight time, which is a one-hour ambiguity on
             roughly half the year. Both readings are computed here and kept
             as separate columns so M2 can test whether anything depends on
             the choice, instead of picking one silently.

  Severity   MAGNITUDE is populated for wind and hail and empty for most other
             event types, and it is a report, not a measurement. Reanalysis
             weather replaces it as the severity variable in M2; this module
             carries it through without treating it as ground truth.

Filenames on the NCEI server carry a creation-date suffix that differs per
year and changes when NOAA reissues a file, so they are discovered from the
directory listing rather than constructed.

    python ingest/storms.py
    python ingest/storms.py --years 2014 2015
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import re
import time
from pathlib import Path

import duckdb
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "storms"
DB = ROOT / "data" / "blackstart.duckdb"
MANIFEST = Path(__file__).resolve().parent / "storm_manifest.json"
AUDIT = Path(__file__).resolve().parent / "storm_audit.json"

INDEX = "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
ZONE_FILE = "bp05mr24.dbx"
ZONE_URL = "https://www.weather.gov/source/gis/Shapefiles/County/" + ZONE_FILE
PATTERN = re.compile(
    r"StormEvents_(details|locations)-ftp_v1\.0_d(\d{4})_c(\d+)\.csv\.gz"
)

# "EST-5" -> -5. Guam files "GST10" with no sign, meaning +10.
TZ_OFFSET = re.compile(r"^([A-Z]+)(-?\d+)$")


def discover(years: range) -> dict[tuple[str, int], str]:
    r = requests.get(INDEX, timeout=(30, 120))
    r.raise_for_status()
    found: dict[tuple[str, int], str] = {}
    for m in PATTERN.finditer(r.text):
        kind, year, created = m.group(1), int(m.group(2)), m.group(3)
        if year not in years:
            continue
        key = (kind, year)
        # Keep the most recent reissue if NOAA published more than one.
        if key not in found or created > PATTERN.match(found[key]).group(3):
            found[key] = m.group(0)
    return found


def fetch(name: str) -> Path:
    dest = RAW / name
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = requests.get(INDEX + name, timeout=(30, 300))
    r.raise_for_status()
    dest.write_bytes(r.content)
    return dest


def load_zone_county() -> pd.DataFrame:
    """NWS forecast zone to county correlation.

    Zone-filed events are not a random subset. In 2015 every Winter Storm,
    Heavy Snow, High Wind and Cold/Wind Chill event was filed by zone and every
    Thunderstorm Wind, Hail and Tornado event was filed by county -- a perfect
    split along exactly the line that matters, because ice and wind are what
    take days to restore and thunderstorms are what take hours. Discarding
    zone-filed events would mean studying restoration times for only the storms
    that restore fastest.

    The mapping is many-to-many and that is correct: NWS issues a zone product
    for the whole zone, so the event applies to every county in it.

    Caveat carried forward rather than hidden: this is a current snapshot.
    Zone boundaries have been redrawn over the panel, so applying it to 2014
    events introduces error that M2 has to bound against an archived vintage.
    """
    dest = RAW / ZONE_FILE
    if not dest.exists() or dest.stat().st_size == 0:
        dest.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(ZONE_URL, timeout=(30, 120))
        r.raise_for_status()
        dest.write_bytes(r.content)
    cols = [
        "state_abbr", "zone", "wfo", "zone_name", "zone_id", "county_name",
        "fips", "time_zone", "fe_area", "lat", "lon",
    ]
    zc = pd.read_csv(dest, sep="|", names=cols, dtype=str, engine="python")
    zc["fips"] = zc["fips"].str.strip().str.zfill(5)
    zc["zone_key"] = zc["state_abbr"].str.strip() + zc["zone"].str.strip().str.zfill(3)
    return zc[["zone_key", "state_abbr", "zone", "fips", "county_name"]].dropna(
        subset=["fips"]
    )


def tz_offset_hours(tz: str) -> float | None:
    """Hours to add to a local timestamp to reach UTC.

    CZ_TIMEZONE encodes the standard-time offset from UTC, so a value of
    "EST-5" means local standard time is UTC-5 and UTC is local + 5.
    """
    if not isinstance(tz, str):
        return None
    m = TZ_OFFSET.match(tz.strip().upper())
    if not m:
        return None
    return -float(m.group(2))


def parse_details(path: Path, year: int) -> tuple[pd.DataFrame, dict]:
    with gzip.open(path, "rb") as fh:
        df = pd.read_csv(io.BytesIO(fh.read()), low_memory=False)
    df.columns = [c.strip().upper() for c in df.columns]

    audit: dict = {"rows": int(len(df))}
    audit["event_types"] = int(df["EVENT_TYPE"].nunique())
    audit["cz_type_counts"] = df["CZ_TYPE"].value_counts().to_dict()

    # Geography. Only county-filed rows get a FIPS; zone-filed rows are kept
    # with a null fips and counted, because dropping them here would silently
    # remove most winter-weather and high-wind events, which are exactly the
    # events that cause long outages.
    df["state_fips"] = pd.to_numeric(df["STATE_FIPS"], errors="coerce")
    df["cz_fips"] = pd.to_numeric(df["CZ_FIPS"], errors="coerce")
    is_county = df["CZ_TYPE"].astype(str).str.upper().eq("C")
    df["fips"] = None
    ok = is_county & df["state_fips"].notna() & df["cz_fips"].notna()
    df.loc[ok, "fips"] = (
        df.loc[ok, "state_fips"].astype(int).astype(str).str.zfill(2)
        + df.loc[ok, "cz_fips"].astype(int).astype(str).str.zfill(3)
    )
    audit["rows_with_county_fips"] = int(df["fips"].notna().sum())
    audit["pct_with_county_fips"] = round(100 * float(df["fips"].notna().mean()), 2)

    # Time. Parsed twice, deliberately.
    for side in ("BEGIN", "END"):
        local = pd.to_datetime(
            df[f"{side}_DATE_TIME"], format="%d-%b-%y %H:%M:%S", errors="coerce"
        )
        df[f"{side.lower()}_local"] = local

    df["tz_hours"] = df["CZ_TIMEZONE"].map(tz_offset_hours)
    audit["rows_without_parseable_timezone"] = int(df["tz_hours"].isna().sum())
    audit["timezone_values"] = df["CZ_TIMEZONE"].value_counts().head(20).to_dict()

    for side in ("begin", "end"):
        local = df[f"{side}_local"]
        off = pd.to_timedelta(df["tz_hours"], unit="h")
        # Reading A: the filed time is local standard time all year.
        df[f"{side}_utc_std"] = local + off
        # Reading B: the filed time follows local clocks, so summer events are
        # one hour further from UTC than the standard offset implies.
        is_dst = local.dt.month.between(4, 10)
        df[f"{side}_utc_dst"] = local + off - pd.to_timedelta(is_dst.astype(int), unit="h")

    audit["rows_with_unparsed_begin_time"] = int(df["begin_local"].isna().sum())
    bad_order = (df["end_local"] < df["begin_local"]).sum()
    audit["rows_ending_before_they_begin"] = int(bad_order)

    keep = [
        "EPISODE_ID",
        "EVENT_ID",
        "STATE",
        "CZ_TYPE",
        "CZ_NAME",
        "CZ_TIMEZONE",
        "EVENT_TYPE",
        "MAGNITUDE",
        "MAGNITUDE_TYPE",
        "BEGIN_LAT",
        "BEGIN_LON",
        "END_LAT",
        "END_LON",
        "DAMAGE_PROPERTY",
        "INJURIES_DIRECT",
        "DEATHS_DIRECT",
    ]
    keep = [c for c in keep if c in df.columns]
    out = df[
        keep
        + [
            "fips",
            "state_fips",
            "cz_fips",
            "begin_local",
            "end_local",
            "tz_hours",
            "begin_utc_std",
            "end_utc_std",
            "begin_utc_dst",
            "end_utc_dst",
        ]
    ].copy()
    out.columns = [c.lower() for c in out.columns]
    out["year"] = year

    audit["events_with_coordinates"] = int(out["begin_lat"].notna().sum()) if "begin_lat" in out else 0
    audit["pct_with_coordinates"] = (
        round(100 * float(out["begin_lat"].notna().mean()), 2) if "begin_lat" in out else 0.0
    )
    audit["magnitude_populated_pct"] = (
        round(100 * float(out["magnitude"].notna().mean()), 2) if "magnitude" in out else 0.0
    )
    top = out["event_type"].value_counts().head(12)
    audit["top_event_types"] = {str(k): int(v) for k, v in top.items()}
    return out, audit


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int)
    args = ap.parse_args()

    years = range(2014, 2026)
    wanted = set(args.years) if args.years else set(years)

    print("discovering NCEI filenames ...", flush=True)
    files = discover(years)
    manifest = {"index": INDEX, "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    manifest["files"] = {f"{k[0]}_{k[1]}": v for k, v in sorted(files.items())}
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")

    frames, audits = [], {}
    for (kind, year), name in sorted(files.items()):
        if kind != "details" or year not in wanted:
            continue
        path = fetch(name)
        print(f"  {name} ({path.stat().st_size/1e6:.1f} MB)", flush=True)
        df, audit = parse_details(path, year)
        frames.append(df)
        audits[str(year)] = audit

    # Locations are fetched but not parsed here; they carry the per-event
    # lat/lon points used in M2 for events filed without coordinates.
    for (kind, year), name in sorted(files.items()):
        if kind == "locations" and year in wanted:
            fetch(name)

    if not frames:
        print("nothing parsed")
        return 1

    events = pd.concat(frames, ignore_index=True)

    # Expand to counties. County-filed events map to themselves; zone-filed
    # events map to every county in the zone.
    zc = load_zone_county()
    cov = pd.read_parquet(ROOT / "data" / "interim" / "county_covariates.parquet")
    fips_to_abbr = (
        cov.dropna(subset=["state_abbr"])
        .assign(sf=cov["fips"].str[:2])
        .drop_duplicates("sf")
        .set_index("sf")["state_abbr"]
        .to_dict()
    )

    direct = events[events["fips"].notna()][["event_id", "episode_id", "fips"]].copy()
    direct["placement"] = "county_filed"

    zoned = events[events["fips"].isna() & events["cz_fips"].notna()].copy()
    zoned["state_abbr"] = (
        zoned["state_fips"].astype("Int64").astype(str).str.zfill(2).map(fips_to_abbr)
    )
    zoned["zone_key"] = zoned["state_abbr"].fillna("") + zoned["cz_fips"].astype(
        "Int64"
    ).astype(str).str.zfill(3)
    expanded = zoned.merge(zc[["zone_key", "fips"]], on="zone_key", how="inner")
    expanded = expanded[["event_id", "episode_id", "fips_y"]].rename(
        columns={"fips_y": "fips"}
    )
    expanded["placement"] = "zone_expanded"

    ev_county = pd.concat([direct, expanded], ignore_index=True).drop_duplicates(
        ["event_id", "fips"]
    )

    placement = {
        "events_total": int(len(events)),
        "events_county_filed": int(events["fips"].notna().sum()),
        "events_zone_filed": int(events["fips"].isna().sum()),
        "zone_events_placed": int(expanded["event_id"].nunique()),
        "zone_events_unplaceable": int(
            events.loc[events["fips"].isna(), "event_id"].nunique()
            - expanded["event_id"].nunique()
        ),
        "event_county_pairs": int(len(ev_county)),
        "pct_events_placed": round(
            100 * ev_county["event_id"].nunique() / events["event_id"].nunique(), 2
        ),
        "mean_counties_per_zone_event": round(
            float(expanded.groupby("event_id").size().mean()), 2
        )
        if len(expanded)
        else 0.0,
        "zone_snapshot": ZONE_FILE,
    }

    con = duckdb.connect(str(DB))
    con.execute("DROP TABLE IF EXISTS storm_events")
    con.execute("CREATE TABLE storm_events AS SELECT * FROM events")
    con.execute("DROP TABLE IF EXISTS storm_event_county")
    con.execute("CREATE TABLE storm_event_county AS SELECT * FROM ev_county")
    n = con.execute("SELECT count(*) FROM storm_events").fetchone()[0]
    con.close()

    total = {
        "events": int(len(events)),
        "years": sorted(audits.keys()),
        "with_county_fips": int(events["fips"].notna().sum()),
        "pct_with_county_fips": round(100 * float(events["fips"].notna().mean()), 2),
        "distinct_counties": int(events["fips"].nunique()),
        "distinct_episodes": int(events["episode_id"].nunique()),
        "dst_ambiguity_affected_rows": int(
            (events["begin_utc_std"] != events["begin_utc_dst"]).sum()
        ),
        "placement": placement,
    }
    AUDIT.write_text(json.dumps({"total": total, "per_year": audits}, indent=2, default=str) + "\n")

    print(json.dumps(total, indent=2))
    print(f"loaded {n:,} rows into storm_events")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
