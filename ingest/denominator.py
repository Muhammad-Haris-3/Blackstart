"""A customer denominator that can be divided by.

Normalising an outage into "what fraction of this county lost power" needs a
customer count per county. The archive ships one -- MCC.csv -- and for most
counties it is fine: the median county has 0.51 customers per resident, which
is what households plus businesses should look like.

For 66 counties covering 6.9 million people it is not fine. Durham County,
North Carolina (population 336,892) is listed with 6,008 customers. Buena Vista
city, Virginia (population 6,566) is listed with 1, against a recorded peak of
1,420 customers out. Dividing by those produces a percentage that looks
reasonable and is wrong by two orders of magnitude.

So the denominator is rebuilt from EIA-861, which knows how many customers each
utility has but not where they live, joined to the service territory file,
which knows which counties each utility serves but not how many customers are
in each. Neither file can answer the question alone. Allocating a utility's
customers across its counties in proportion to population is an assumption, and
it is checked rather than asserted: against population, and against MCC itself
on the counties where MCC is credible.

    python ingest/denominator.py
    python ingest/denominator.py --year 2023
"""

from __future__ import annotations

import argparse
import io
import json
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from covariates import _find_header, fetch, EIA, load_sales

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
AUDIT = Path(__file__).resolve().parent / "denominator_audit.json"

# Customers per resident. Households plus small business; a county outside this
# band is not being described, it is being mis-modelled.
PLAUSIBLE_LOW = 0.15
PLAUSIBLE_HIGH = 1.20


def load_short_form(year: int) -> pd.DataFrame:
    """Short-form filers report a single Total Customers figure."""
    path = fetch(EIA.format(y=year), RAW / f"eia861_{year}.zip")
    with zipfile.ZipFile(path) as z:
        name = next(
            (n for n in z.namelist() if n.split("/")[-1].startswith("Short_Form")), None
        )
        if not name:
            return pd.DataFrame()
        blob = z.read(name)
    hdr = _find_header(blob)
    df = pd.read_excel(io.BytesIO(blob), skiprows=hdr)
    df.columns = [str(c).strip() for c in df.columns]
    col = next((c for c in df.columns if c.lower() == "total customers"), None)
    if col is None:
        return pd.DataFrame()
    df = df[pd.to_numeric(df["Utility Number"], errors="coerce").notna()].copy()
    return pd.DataFrame(
        {
            "utility_id": pd.to_numeric(df["Utility Number"]).astype(int),
            "state_abbr": df["State"].astype(str).str.strip(),
            "customers": pd.to_numeric(df[col], errors="coerce"),
        }
    ).dropna(subset=["customers"])


def load_full_form(year: int) -> pd.DataFrame:
    path = fetch(EIA.format(y=year), RAW / f"eia861_{year}.zip")
    with zipfile.ZipFile(path) as z:
        name = next(
            (n for n in z.namelist() if n.split("/")[-1].startswith("Sales_Ult_Cust_")),
            None,
        )
        if not name:
            return pd.DataFrame()
        sales = load_sales(z.read(name), year)
    if sales.empty or "customers" not in sales.columns:
        return pd.DataFrame()
    out = sales.rename(columns={"state": "state_abbr"})[
        ["utility_id", "state_abbr", "customers"]
    ].copy()
    out["customers"] = pd.to_numeric(out["customers"], errors="coerce")
    # A utility files several rows per state (bundled, delivery, energy-only).
    # Summing them double-counts a customer served under two arrangements, so
    # the maximum across a utility's rows in a state is taken instead.
    return (
        out.dropna(subset=["customers"])
        .groupby(["utility_id", "state_abbr"], as_index=False)["customers"]
        .max()
    )


def allocate(
    territory: pd.DataFrame, utility_customers: pd.DataFrame, counties: pd.DataFrame
) -> tuple[pd.DataFrame, dict]:
    """Spread each utility's customers over the counties it serves.

    Weighted by county population, which is the best available proxy and is
    stated as an assumption rather than buried. A utility whose customers are
    concentrated in one corner of its territory will be misallocated; the
    validation below is what bounds how much that matters.
    """
    terr = territory.dropna(subset=["fips"]).drop_duplicates(
        ["utility_id", "state_abbr", "fips"]
    )
    terr = terr.merge(counties[["fips", "pop_2023"]], on="fips", how="left")
    terr["pop_2023"] = terr["pop_2023"].fillna(0)

    joined = terr.merge(utility_customers, on=["utility_id", "state_abbr"], how="inner")
    denom = joined.groupby(["utility_id", "state_abbr"])["pop_2023"].transform("sum")

    # A utility serving only counties with zero recorded population would divide
    # by zero; spread those evenly instead of dropping the utility.
    n_counties = joined.groupby(["utility_id", "state_abbr"])["fips"].transform("count")
    weight = np.where(denom > 0, joined["pop_2023"] / denom.replace(0, np.nan), 1 / n_counties)
    joined["allocated"] = joined["customers"] * weight

    per_county = (
        joined.groupby("fips", as_index=False)["allocated"]
        .sum()
        .rename(columns={"allocated": "allocated_customers"})
    )

    audit = {
        "territory_rows": int(len(terr)),
        "utilities_with_customer_counts": int(len(utility_customers)),
        "territory_rows_matched_to_customers": int(len(joined)),
        "pct_territory_rows_matched": round(100 * len(joined) / max(len(terr), 1), 2),
        "counties_with_allocation": int(len(per_county)),
        "total_allocated_customers": int(per_county["allocated_customers"].sum()),
    }
    return per_county, audit


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=2023)
    args = ap.parse_args()

    counties = pd.read_parquet(INTERIM / "county_covariates.parquet")
    territory = pd.read_parquet(INTERIM / "eia_service_territory.parquet")

    short, full = load_short_form(args.year), load_full_form(args.year)
    utility_customers = pd.concat([full, short], ignore_index=True)
    utility_customers = utility_customers.drop_duplicates(
        ["utility_id", "state_abbr"], keep="first"
    )

    per_county, audit = allocate(territory, utility_customers, counties)
    audit["year"] = args.year
    audit["built_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    audit["sources"] = {
        "full_form_utility_states": int(len(full)),
        "short_form_utility_states": int(len(short)),
    }

    df = counties.merge(per_county, on="fips", how="left")
    df["mcc_per_person"] = df["eaglei_customers"] / df["pop_2023"]
    df["alloc_per_person"] = df["allocated_customers"] / df["pop_2023"]
    df["mcc_plausible"] = df["mcc_per_person"].between(PLAUSIBLE_LOW, PLAUSIBLE_HIGH)

    # Validation 1: does the allocation land in the same band as a credible MCC?
    ok = df[df["mcc_plausible"] & df["allocated_customers"].notna()]
    audit["validation"] = {
        "counties_where_mcc_plausible": int(df["mcc_plausible"].sum()),
        "counties_where_mcc_implausible": int(
            (~df["mcc_plausible"] & df["eaglei_customers"].notna()).sum()
        ),
        "population_where_mcc_implausible": int(
            df.loc[~df["mcc_plausible"] & df["eaglei_customers"].notna(), "pop_2023"].sum()
        ),
        "alloc_per_person_median": round(float(df["alloc_per_person"].median()), 4),
        "mcc_per_person_median": round(float(df["mcc_per_person"].median()), 4),
    }
    if len(ok) > 30:
        from scipy import stats

        m = ok.dropna(subset=["allocated_customers", "eaglei_customers"])
        r, p = stats.pearsonr(np.log10(m["allocated_customers"].clip(lower=1)),
                              np.log10(m["eaglei_customers"].clip(lower=1)))
        rho, prho = stats.spearmanr(m["allocated_customers"], m["eaglei_customers"])
        ratio = (m["allocated_customers"] / m["eaglei_customers"]).replace(
            [np.inf, -np.inf], np.nan
        ).dropna()
        audit["validation"]["agreement_where_mcc_credible"] = {
            "n": int(len(m)),
            "pearson_r_log10": round(float(r), 4),
            "pearson_p": float(p),
            "spearman_rho": round(float(rho), 4),
            "spearman_p": float(prho),
            "ratio_median": round(float(ratio.median()), 4),
            "ratio_p10": round(float(ratio.quantile(0.10)), 4),
            "ratio_p90": round(float(ratio.quantile(0.90)), 4),
            "within_25pct": round(100 * float(ratio.between(0.75, 1.25).mean()), 2),
        }

    # The denominator itself: MCC where it is credible, allocation where it is
    # not, population-scaled as a last resort. Source recorded per county so a
    # result can always be traced to which rule produced its denominator.
    anchor = float(df.loc[df["mcc_plausible"], "mcc_per_person"].median())

    # The allocation is not automatically better than the thing it replaces.
    # Population weighting assumes a utility's customers are spread evenly over
    # its declared service territory, and that fails where a utility nominally
    # serves a county it barely reaches. Five West Texas counties share a single
    # such utility and come out at 0.0105 customers per person -- an identical
    # ratio across all five, which is the signature of one bad total spread
    # proportionally. So the repair is checked against the same plausibility
    # band it was built to restore, and falls through when it fails.
    alloc_ok = (
        df["allocated_customers"].notna()
        & (df["allocated_customers"] > 0)
        & (df["pop_2023"] > 0)
        & df["alloc_per_person"].between(PLAUSIBLE_LOW, PLAUSIBLE_HIGH)
    )
    df["customers"] = np.where(
        df["mcc_plausible"],
        df["eaglei_customers"],
        np.where(alloc_ok, df["allocated_customers"], df["pop_2023"] * anchor),
    )
    df["customers_source"] = np.where(
        df["mcc_plausible"],
        "mcc",
        np.where(alloc_ok, "eia_allocated", "population_scaled"),
    )
    audit["allocation_rejected_as_implausible"] = int(
        (~df["mcc_plausible"] & df["allocated_customers"].notna() & ~alloc_ok).sum()
    )
    audit["anchor_customers_per_person"] = round(anchor, 4)
    audit["denominator_sources"] = df["customers_source"].value_counts().to_dict()

    out = df[
        [
            "fips",
            "county_name",
            "state_name",
            "pop_2023",
            "eaglei_customers",
            "allocated_customers",
            "customers",
            "customers_source",
            "mcc_plausible",
        ]
    ]
    out.to_parquet(INTERIM / "county_denominator.parquet", index=False)
    AUDIT.write_text(json.dumps(audit, indent=2, default=str) + "\n")

    print(json.dumps(audit, indent=2, default=str))
    print(f"\ndenominator -> data/interim/county_denominator.parquet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
