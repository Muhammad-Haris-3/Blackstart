"""County-level covariates for the coverage model.

Blackstart's first question is not "who waits longest for power" but "who is
missing from the data at all". Answering it needs, per county: how many
electricity customers exist, who serves them and under what ownership, how
rural it is, and how poor it is.

Four keyless public sources, none of which share an identifier with the outage
data except a county FIPS code that two of them do not carry:

  SAIPE     county median household income + poverty      (Census, no API key)
  PEP       county population                             (Census, no API key)
  RUCC      rural-urban continuum code                    (USDA ERS)
  EIA-861   utility to county service territory,          (EIA, .xlsx in .zip)
            ownership class, self-reported SAIDI/SAIFI
            with and without major event days

EIA-861 names counties in free text and never gives a FIPS code, so the
utility-to-county join is a string-matching problem with roughly 3,200 targets,
50 state namespaces, and the usual traps (Louisiana parishes, Alaska boroughs,
Virginia independent cities sharing a name with an adjacent county). That
resolution is kept in one place, resolve_county(), and its failures are counted
rather than dropped.

    python ingest/covariates.py
    python ingest/covariates.py --eia-years 2018 2023
"""

from __future__ import annotations

import argparse
import io
import json
import re
import time
import unicodedata
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
AUDIT = Path(__file__).resolve().parent / "covariate_audit.json"

SAIPE = "https://www2.census.gov/programs-surveys/saipe/datasets/{y}/{y}-state-and-county/est{yy}all.txt"
PEP = "https://www2.census.gov/programs-surveys/popest/datasets/2020-2023/counties/totals/co-est2023-alldata.csv"
RUCC = "https://ers.usda.gov/sites/default/files/_laserfiche/DataFiles/53251/Ruralurbancontinuumcodes2023.csv"
EIA = "https://www.eia.gov/electricity/data/eia861/archive/zip/f861{y}.zip"


def fetch(url: str, dest: Path) -> Path:
    """Download once. These are static statistical releases; re-fetching on
    every run is rude to the publisher and makes the pipeline non-reproducible
    offline."""
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = requests.get(url, timeout=(30, 300), headers={"User-Agent": "blackstart/0.1"})
    r.raise_for_status()
    dest.write_bytes(r.content)
    return dest


# ---------------------------------------------------------------- county names

_SUFFIX = re.compile(
    r"\s+(county|parish|borough|census area|city and borough|municipality|"
    r"municipio|city|town|village|district)$"
)
_PUNCT = re.compile(r"[^a-z0-9 ]")


def norm_county(name: str) -> str:
    """Fold a county name to a comparison key.

    Deliberately aggressive: strips the type suffix, punctuation and spacing so
    that "St. Marys", "St Marys" and "Saint Marys" collide. That is wrong for
    Virginia, where Richmond County and Richmond city are different places, so
    the caller keeps a second -city key for independent cities.
    """
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    s = s.lower().strip()
    # EIA writes "St Clair", the Census writes "St. Clair", and both mean
    # Saint. Match the token with or without its period, at a word boundary, so
    # Stark and Stephens are left alone.
    s = re.sub(r"\bste\.?\b", "sainte", s)
    s = re.sub(r"\bst\.?\b", "saint", s)
    s = _PUNCT.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = _SUFFIX.sub("", s)
    return re.sub(r"\s+", "", s)


def build_gazetteer(pep: pd.DataFrame) -> dict[tuple[str, str], str]:
    """(state_abbr, normalised county name) -> 5-digit FIPS, built from PEP."""
    gaz: dict[tuple[str, str], str] = {}
    collisions = 0
    for row in pep.itertuples(index=False):
        st = row.state_abbr
        fips = row.fips
        base = norm_county(row.county_name)
        key = (st, base)
        is_city = str(row.county_name).lower().rstrip().endswith("city")
        if key in gaz and gaz[key] != fips:
            collisions += 1
            # Virginia and Maryland independent cities collide with a county of
            # the same name. Keep the county on the bare key, the city on -city.
            if is_city:
                gaz[(st, base + "city")] = fips
                continue
            gaz[(st, base + "city")] = gaz[key]
            gaz[key] = fips
            continue
        if is_city:
            gaz[(st, base + "city")] = fips
        gaz[key] = fips
    gaz["_collisions"] = collisions  # type: ignore[index]
    return gaz


def resolve_county(state: str, name: str, gaz: dict) -> str | None:
    base = norm_county(name)
    if (state, base) in gaz:
        return gaz[(state, base)]
    return gaz.get((state, base + "city"))


# ------------------------------------------------------------------- loaders


def load_pep() -> pd.DataFrame:
    path = fetch(PEP, RAW / "co-est2023-alldata.csv")
    df = pd.read_csv(path, encoding="latin-1", low_memory=False)
    df = df[df["SUMLEV"] == 50].copy()
    df["fips"] = df["STATE"].astype(int).astype(str).str.zfill(2) + df[
        "COUNTY"
    ].astype(int).astype(str).str.zfill(3)
    return df[["fips", "STNAME", "CTYNAME", "POPESTIMATE2023"]].rename(
        columns={
            "STNAME": "state_name",
            "CTYNAME": "county_name",
            "POPESTIMATE2023": "pop_2023",
        }
    )


def load_saipe(year: int = 2022) -> pd.DataFrame:
    """SAIPE ships a fixed-width text file with a documented layout."""
    path = fetch(SAIPE.format(y=year, yy=str(year)[2:]), RAW / f"saipe_{year}.txt")
    colspecs = [(0, 2), (3, 6), (34, 38), (132, 139), (193, 238), (238, 241)]
    names = ["st", "cty", "poverty_pct", "median_hh_income", "county_name", "state_abbr"]
    df = pd.read_fwf(path, colspecs=colspecs, names=names, encoding="latin-1")

    # Fixed-width offsets are a standing invitation to silent corruption, so
    # the national row is checked against a plausible range before the county
    # rows are trusted.
    national = pd.to_numeric(df.iloc[0]["median_hh_income"], errors="coerce")
    if not (30_000 < float(national) < 150_000):
        raise ValueError(
            f"SAIPE {year}: national median income parsed as {national!r}; "
            "the fixed-width layout has moved"
        )
    df["cty"] = pd.to_numeric(df["cty"], errors="coerce")
    df = df[df["cty"].notna() & (df["cty"] != 0)].copy()
    df["fips"] = df["st"].astype(int).astype(str).str.zfill(2) + df["cty"].astype(
        int
    ).astype(str).str.zfill(3)
    for c in ("poverty_pct", "median_hh_income"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["state_abbr"] = df["state_abbr"].astype(str).str.strip()
    return df[["fips", "state_abbr", "poverty_pct", "median_hh_income"]]


def load_rucc() -> pd.DataFrame:
    path = fetch(RUCC, RAW / "rucc_2023.csv")
    df = pd.read_csv(path, encoding="latin-1", low_memory=False)
    df.columns = [str(c).strip() for c in df.columns]
    fips_col = next(c for c in df.columns if c.upper().startswith("FIPS"))
    attr = next(c for c in df.columns if "attribute" in c.lower())
    val = next(c for c in df.columns if c.lower() == "value")
    rucc = df[df[attr].astype(str).str.contains("RUCC", na=False)].copy()
    rucc["fips"] = rucc[fips_col].astype(str).str.strip().str.zfill(5)
    rucc["rucc"] = pd.to_numeric(rucc[val], errors="coerce")
    return rucc[["fips", "rucc"]].drop_duplicates("fips")


def _read_sheet(blob: bytes) -> pd.DataFrame:
    """EIA-861 sheets carry a two-row banner above the real header, and finish
    with free-text footnotes pasted into the first column. Both are stripped
    here: rows are kept only where Utility Number is actually a number, which
    also drops the blank separator rows and any subtotal line.
    """
    df = None
    for skip in (2, 1, 0):
        cand = pd.read_excel(io.BytesIO(blob), skiprows=skip)
        cols = [str(c).strip().lower() for c in cand.columns]
        if "utility number" in cols:
            cand.columns = [str(c).strip() for c in cand.columns]
            df = cand
            break
    if df is None:
        df = pd.read_excel(io.BytesIO(blob), skiprows=2)
        df.columns = [str(c).strip() for c in df.columns]
        return df

    n_before = len(df)
    keep = pd.to_numeric(df["Utility Number"], errors="coerce").notna()
    df = df[keep].copy()
    df.attrs["footer_rows_dropped"] = int(n_before - len(df))
    return df


_MED_LABEL = {
    "all events (with major event days)": "with_med",
    "without major event days": "without_med",
    "loss of supply removed (with major event days)": "los_removed",
}


def load_reliability(blob: bytes, year: int) -> pd.DataFrame:
    """Flatten the Reliability sheet's three-row merged header.

    The sheet reports each utility's SAIDI/SAIFI/CAIDI three times over -- with
    major event days, without them, and with loss-of-supply removed -- under
    two different reporting standards, in merged cells that pandas cannot read.
    The banner rows are forward-filled and combined with the metric row rather
    than hardcoded by position, so a year that adds or reorders a block is
    picked up instead of silently mislabelled.

    This is the file that makes the major-event-day exclusion measurable: the
    same utility's own reliability, counted both ways, in adjacent columns.
    """
    # The layout is not stable across the panel. Up to 2020 the MED qualifier
    # lives in the metric row ("SAIDI With MED") with no standard banner; from
    # 2021 it lives in a merged banner above ("Without Major Event Days") and
    # the metric row says only "SAIDI". Keying off either geometry mislabels
    # the other era, and the two eras then concat into disjoint columns full of
    # nulls -- which is exactly what happened before this was rewritten.
    #
    # So the name is derived from all header text stacked above each column,
    # and the reporting standard from block order: the first time a given
    # (metric, MED treatment) pair appears it is the IEEE block, the second
    # time it is the Other Standard block. That holds in both eras.
    hdr = _find_header(blob)
    head = pd.read_excel(io.BytesIO(blob), header=None, nrows=hdr + 1)
    stacked = [
        " ".join(
            str(head.iloc[r].ffill().iloc[i])
            for r in range(hdr + 1)
            if str(head.iloc[r].ffill().iloc[i]).lower() not in ("nan", "")
        ).lower()
        for i in range(head.shape[1])
    ]

    def metric_of(text: str) -> str | None:
        for key in ("saidi", "saifi", "caidi"):
            if key in text:
                return key
        if "number of customers" in text:
            return "number_of_customers"
        if "highest dist" in text:
            return "highest_dist_voltage"
        if "outages recorded" in text:
            return "outages_recorded_automatically"
        if "inactive accounts" in text:
            return "inactive_accounts_included"
        if "momentary" in text:
            return "momentary_interruptions"
        return None

    def med_of(text: str) -> str:
        if "without" in text or "minus med" in text:
            return "without_med"
        if "minus los" in text or "loss of supply" in text:
            return "los_removed"
        return "with_med"

    IDENT = {
        "data year": "data_year",
        "utility number": "utility_number",
        "utility name": "utility_name",
        "state": "state",
        "ownership": "ownership",
    }

    names: list[str] = []
    seen: dict[tuple[str, str], int] = {}
    for i, text in enumerate(stacked):
        leaf = str(head.iloc[hdr].iloc[i]).strip().lower().split("\n")[0]
        if leaf in IDENT:
            names.append(IDENT[leaf])
            continue
        metric = metric_of(text)
        if metric is None:
            names.append(f"col_{i}")
            continue
        block = med_of(text) if metric in ("saidi", "saifi", "caidi") else ""
        key = (metric, block)
        seen[key] = seen.get(key, 0) + 1
        std = "ieee" if seen[key] == 1 else "other"
        names.append("__".join(p for p in (std, block, metric) if p))

    df = pd.read_excel(io.BytesIO(blob), header=None, skiprows=hdr + 1, names=names)
    if "utility_number" not in df.columns:
        return pd.DataFrame()
    df = df[pd.to_numeric(df["utility_number"], errors="coerce").notna()].copy()

    # Non-reporting utilities enter a literal "." rather than leaving the cell
    # blank, so every metric column arrives as object dtype.
    metric_cols = [c for c in df.columns if "saidi" in c or "saifi" in c or "caidi" in c]
    for c in metric_cols + [c for c in df.columns if "number_of_customers" in c]:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    for c in [c for c in df.columns if "voltage" in c]:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    df["utility_id"] = df["utility_number"].astype(int)
    df["year"] = year

    # Anything still object-typed is a free-text flag column ("Y"/"N"/".") that
    # arrives mixed with floats where the cell was blank. Stringify so the
    # frame is writable, rather than dropping columns that may matter later.
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].astype(str)
    return df


def _find_header(blob: bytes, marker: str = "Utility Number", scan: int = 6) -> int:
    """Row index of the real header. Banner depth varies between EIA-861
    sheets and between years, so it is located rather than assumed."""
    probe = pd.read_excel(io.BytesIO(blob), header=None, nrows=scan)
    for i in range(len(probe)):
        if any(str(v).strip().lower() == marker.lower() for v in probe.iloc[i]):
            return i
    return 2


def load_utility_ownership(blob: bytes, year: int) -> pd.DataFrame:
    """utility_id -> ownership class from a flat EIA-861 sheet.

    Used for Utility_Data and Short_Form. Sales_Ult_Cust covers only full-form
    filers -- 1,533 of the 2,912 utilities that appear in the service territory
    file for 2023. The 1,680 missing ones are overwhelmingly small cooperatives
    and municipals, which is precisely the population whose absence from the
    outage data this project is trying to explain. Taking ownership from sales
    alone would therefore bias the mechanism variable towards zero.
    """
    hdr = _find_header(blob)
    df = pd.read_excel(io.BytesIO(blob), skiprows=hdr)
    df.columns = [str(c).strip() for c in df.columns]
    if "Utility Number" not in df.columns or "Ownership" not in df.columns:
        return pd.DataFrame()
    df = df[pd.to_numeric(df["Utility Number"], errors="coerce").notna()].copy()
    out = pd.DataFrame(
        {
            "year": year,
            "utility_id": pd.to_numeric(df["Utility Number"]).astype(int),
            "utility_name": df.get("Utility Name", pd.Series(dtype=str)).astype(str),
            "state": df.get("State", pd.Series(dtype=str)).astype(str),
            "ownership": df["Ownership"].astype(str).str.strip(),
        }
    )
    out.loc[out["ownership"].isin(["nan", "", "."]), "ownership"] = pd.NA
    return out.dropna(subset=["ownership"]).drop_duplicates("utility_id")


def load_sales(blob: bytes, year: int) -> pd.DataFrame:
    """Utility -> ownership class and customer count, from Sales_Ult_Cust.

    Ownership is the mechanism this project suspects drives missingness:
    investor-owned utilities run public outage maps because regulators and
    customers expect one, cooperatives and municipals frequently do not, and
    EAGLE-I can only scrape what is published. Getting ownership onto a county
    requires this file (which knows ownership but not counties) joined to the
    service territory file (which knows counties but not ownership).
    """
    hdr = _find_header(blob)
    head = pd.read_excel(io.BytesIO(blob), header=None, nrows=hdr + 1)
    blank = pd.Series([np.nan] * head.shape[1])
    sector = (head.iloc[hdr - 2] if hdr >= 2 else blank).ffill()
    field = head.iloc[hdr - 1] if hdr >= 1 else blank
    metric = head.iloc[hdr]

    names: list[str] = []
    for i in range(head.shape[1]):
        m = str(metric.iloc[i]).strip()
        f = str(field.iloc[i]).strip().lower()
        sec = str(sector.iloc[i]).strip().lower().replace(" ", "_")
        base = m.split("\n")[0].strip().lower().replace(" ", "_")
        if f in ("revenues", "sales", "customers"):
            names.append(f"{sec}__{f}")
        elif base and base != "nan":
            names.append(base)
        else:
            names.append(f"col_{i}")

    df = pd.read_excel(io.BytesIO(blob), header=None, skiprows=hdr + 1, names=names)
    if "utility_number" not in df.columns:
        return pd.DataFrame()
    df = df[pd.to_numeric(df["utility_number"], errors="coerce").notna()].copy()
    df["utility_id"] = pd.to_numeric(df["utility_number"]).astype(int)
    df["year"] = year

    cust_col = next(
        (c for c in df.columns if c.startswith("total__") and c.endswith("customers")),
        None,
    )
    df["customers"] = (
        pd.to_numeric(df[cust_col], errors="coerce") if cust_col else pd.NA
    )
    keep = ["year", "utility_id", "utility_name", "state", "ownership", "customers"]
    keep = [c for c in keep if c in df.columns]
    out = df[keep].copy()
    for c in out.columns:
        if out[c].dtype == object:
            out[c] = out[c].astype(str)
    return out


def load_eia(year: int) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return (service_territory, reliability, sales, ownership) for a year."""
    path = fetch(EIA.format(y=year), RAW / f"eia861_{year}.zip")
    terr = pd.DataFrame()
    rel = pd.DataFrame()
    sales = pd.DataFrame()
    with zipfile.ZipFile(path) as z:
        names = z.namelist()

        def pick(stem: str) -> str | None:
            for n in names:
                base = n.split("/")[-1].lower()
                if base.startswith(stem.lower()) and base.endswith(".xlsx"):
                    return n
            return None

        st_name = pick("Service_Territory")
        rel_name = pick("Reliability")
        sales_name = pick("Sales_Ult_Cust_")
        if st_name:
            terr = _read_sheet(z.read(st_name))
        if rel_name:
            rel = load_reliability(z.read(rel_name), year)
        if sales_name:
            sales = load_sales(z.read(sales_name), year)

        # Ownership from the widest available filer lists, most complete first.
        owner_parts = []
        for stem in ("Utility_Data", "Short_Form", "Frame"):
            n = pick(stem)
            if n:
                owner_parts.append(load_utility_ownership(z.read(n), year))
        if not sales.empty and "ownership" in sales.columns:
            s = sales[["year", "utility_id", "utility_name", "state", "ownership"]].copy()
            s.loc[s["ownership"].isin(["nan", "", "."]), "ownership"] = pd.NA
            owner_parts.append(s.dropna(subset=["ownership"]))
        owner_parts = [p for p in owner_parts if not p.empty]
        if owner_parts:
            ownership = pd.concat(owner_parts, ignore_index=True).drop_duplicates(
                "utility_id", keep="first"
            )
        else:
            ownership = pd.DataFrame()
    return terr, rel, sales, ownership


# ---------------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--eia-years", nargs="*", type=int, default=[2023])
    ap.add_argument("--saipe-year", type=int, default=2022)
    args = ap.parse_args()

    INTERIM.mkdir(parents=True, exist_ok=True)
    audit: dict = {"built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    print("PEP county population ...", flush=True)
    pep = load_pep()
    print("SAIPE income and poverty ...", flush=True)
    saipe = load_saipe(args.saipe_year)
    pep = pep.merge(saipe[["fips", "state_abbr"]], on="fips", how="left")

    gaz = build_gazetteer(pep.dropna(subset=["state_abbr"]))
    audit["gazetteer"] = {
        "keys": len(gaz) - 1,
        "name_collisions_resolved": gaz.pop("_collisions"),
    }

    print("RUCC rurality ...", flush=True)
    rucc = load_rucc()

    counties = pep.merge(
        saipe.drop(columns=["state_abbr"]), on="fips", how="left"
    ).merge(rucc, on="fips", how="left")

    # MCC.csv ends with a "Grand Total" row. Coerced rather than trusted; a
    # spreadsheet footer that survives into a join becomes a county with 130
    # million customers.
    mcc = pd.read_csv(RAW / "MCC.csv", encoding="utf-8-sig")
    mcc.columns = [str(c).strip() for c in mcc.columns]
    mcc["fips_num"] = pd.to_numeric(mcc["County_FIPS"], errors="coerce")
    dropped = mcc["fips_num"].isna().sum()
    audit["mcc"] = {
        "rows": int(len(mcc)),
        "dropped_non_numeric_fips": int(dropped),
        "dropped_examples": mcc.loc[mcc["fips_num"].isna(), "County_FIPS"]
        .astype(str)
        .head(5)
        .tolist(),
    }
    mcc = mcc[mcc["fips_num"].notna()].copy()
    mcc["fips"] = mcc["fips_num"].astype(int).astype(str).str.zfill(5)
    counties = counties.merge(
        mcc[["fips", "Customers"]].rename(columns={"Customers": "eaglei_customers"}),
        on="fips",
        how="left",
    )

    audit["counties"] = {
        "n": int(len(counties)),
        "with_income": int(counties["median_hh_income"].notna().sum()),
        "with_rucc": int(counties["rucc"].notna().sum()),
        "with_eaglei_customer_count": int(counties["eaglei_customers"].notna().sum()),
    }

    terr_frames: list[pd.DataFrame] = []
    rel_frames: list[pd.DataFrame] = []
    sales_frames: list[pd.DataFrame] = []
    owner_frames: list[pd.DataFrame] = []
    resolution: dict[str, dict] = {}

    for y in args.eia_years:
        print(f"EIA-861 {y} ...", flush=True)
        terr, rel, sales, ownership = load_eia(y)
        if not terr.empty:
            terr = terr.rename(
                columns={
                    "Utility Number": "utility_id",
                    "Utility Name": "utility_name",
                    "State": "state_abbr",
                    "County": "county_name_eia",
                }
            )
            terr["year"] = y
            terr["fips"] = [
                resolve_county(s, c, gaz)
                for s, c in zip(terr["state_abbr"], terr["county_name_eia"])
            ]
            miss = terr["fips"].isna()
            resolution[str(y)] = {
                "rows": int(len(terr)),
                "resolved": int((~miss).sum()),
                "unresolved": int(miss.sum()),
                "resolved_pct": round(100 * float((~miss).mean()), 3),
                "unresolved_examples": (
                    terr.loc[miss, ["state_abbr", "county_name_eia"]]
                    .astype(str)
                    .drop_duplicates()
                    .head(25)
                    .agg(" / ".join, axis=1)
                    .tolist()
                ),
            }
            terr_frames.append(
                terr[
                    [
                        "year",
                        "utility_id",
                        "utility_name",
                        "state_abbr",
                        "county_name_eia",
                        "fips",
                    ]
                ]
            )
        if not rel.empty:
            rel_frames.append(rel)
        if not sales.empty:
            sales_frames.append(sales)
        if not ownership.empty:
            owner_frames.append(ownership)

    audit["eia_county_resolution"] = resolution

    territory = pd.concat(terr_frames, ignore_index=True) if terr_frames else pd.DataFrame()
    sales_all = pd.concat(sales_frames, ignore_index=True) if sales_frames else pd.DataFrame()

    owner_all = pd.concat(owner_frames, ignore_index=True) if owner_frames else pd.DataFrame()

    if not territory.empty and not owner_all.empty:
        owner = owner_all[["year", "utility_id", "ownership"]].drop_duplicates(
            ["year", "utility_id"]
        )
        mix = territory.dropna(subset=["fips"]).merge(
            owner, on=["year", "utility_id"], how="left"
        )
        audit["ownership_join"] = {
            "territory_county_rows": int(len(mix)),
            "with_ownership": int(mix["ownership"].notna().sum()),
            "matched_pct": round(100 * float(mix["ownership"].notna().mean()), 3),
        }
        mix["is_coop"] = mix["ownership"].eq("Cooperative")
        mix["is_public"] = mix["ownership"].isin(
            ["Municipal", "Political Subdivision", "State", "Federal"]
        )
        mix["is_iou"] = mix["ownership"].eq("Investor Owned")
        county_mix = mix.groupby(["year", "fips"], as_index=False).agg(
            n_utilities=("utility_id", "nunique"),
            n_coop=("is_coop", "sum"),
            n_public=("is_public", "sum"),
            n_iou=("is_iou", "sum"),
        )
        county_mix["coop_share_of_utilities"] = (
            county_mix["n_coop"] / county_mix["n_utilities"]
        )
        county_mix["noniou_share_of_utilities"] = (
            county_mix["n_coop"] + county_mix["n_public"]
        ) / county_mix["n_utilities"]
        county_mix.to_parquet(INTERIM / "county_ownership_mix.parquet", index=False)
        audit["ownership_mix"] = {
            "county_years": int(len(county_mix)),
            "counties": int(county_mix["fips"].nunique()),
        }

    counties.to_parquet(INTERIM / "county_covariates.parquet", index=False)
    if not territory.empty:
        territory.to_parquet(INTERIM / "eia_service_territory.parquet", index=False)
    if rel_frames:
        pd.concat(rel_frames, ignore_index=True).to_parquet(
            INTERIM / "eia_reliability.parquet", index=False
        )
    if not sales_all.empty:
        sales_all.to_parquet(INTERIM / "eia_sales_ult_cust.parquet", index=False)
    if not owner_all.empty:
        owner_all.to_parquet(INTERIM / "eia_utility_ownership.parquet", index=False)
        audit["ownership_source"] = {
            "utilities_with_ownership": int(owner_all["utility_id"].nunique()),
            "classes": owner_all["ownership"].value_counts().to_dict(),
        }

    AUDIT.write_text(json.dumps(audit, indent=2) + "\n")
    print(json.dumps({k: audit[k] for k in ("gazetteer", "counties")}, indent=2))
    for y, r in resolution.items():
        print(f"EIA {y}: {r['resolved']}/{r['rows']} rows resolved ({r['resolved_pct']}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
