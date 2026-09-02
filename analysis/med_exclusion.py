"""How much outage time the major-event-day exclusion removes from the record.

Utilities report reliability to EIA on Form 861 under IEEE Standard 1366, which
defines a "major event day" -- a day whose outage minutes exceed a statistical
threshold -- and permits reporting that excludes them. The stated reason is
sound: a hurricane should not swamp a metric meant to track routine
performance.

The consequence is that the headline reliability number for an American utility
is, by construction, its performance on the days when nothing much happened.
The days that empty the fridge of insulin are the excluded ones.

This is measurable without any modelling and without EAGLE-I, because Form 861
asks for the number **both ways, in adjacent columns**, and the utilities fill
both in. Nothing here is estimated. It is arithmetic on the filings.

    python analysis/med_exclusion.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
INTERIM = ROOT / "data" / "interim"
OUT = Path(__file__).resolve().parent / "med_results.json"

PUBLIC = ("Municipal", "Political Subdivision", "State", "Federal")


def tidy(df: pd.DataFrame, standard: str) -> pd.DataFrame:
    """One row per utility-year for a given reporting standard."""
    cols = {
        "saidi_with": f"{standard}__with_med__saidi",
        "saidi_without": f"{standard}__without_med__saidi",
        "saifi_with": f"{standard}__with_med__saifi",
        "customers": f"{standard}__number_of_customers",
    }
    missing = [c for c in cols.values() if c not in df.columns]
    if missing:
        return pd.DataFrame()
    out = df[["year", "utility_id", "utility_name", "state", "ownership"]].copy()
    for k, c in cols.items():
        out[k] = pd.to_numeric(df[c], errors="coerce")
    out["standard"] = standard
    return out


def main() -> int:
    rel = pd.read_parquet(INTERIM / "eia_reliability.parquet")
    frames = [t for t in (tidy(rel, "ieee"), tidy(rel, "other")) if not t.empty]
    d = pd.concat(frames, ignore_index=True)

    # A utility is usable here only if it filed both numbers and they are
    # coherent. Excluding major event days cannot *increase* outage time, so a
    # row where it does is a filing error, not a finding.
    d = d[d["saidi_with"].notna() & d["saidi_without"].notna() & (d["customers"] > 0)].copy()
    incoherent = int((d["saidi_without"] > d["saidi_with"] + 1e-9).sum())
    d = d[d["saidi_without"] <= d["saidi_with"] + 1e-9].copy()

    d["hidden_minutes"] = d["saidi_with"] - d["saidi_without"]
    d["hidden_share"] = np.where(d["saidi_with"] > 0, d["hidden_minutes"] / d["saidi_with"], np.nan)
    d["customer_minutes_hidden"] = d["hidden_minutes"] * d["customers"]

    results: dict = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "note": (
            "Arithmetic on EIA-861 filings. SAIDI is minutes of interruption per "
            "customer per year. 'Hidden' means reported under the with-major-event-days "
            "column and absent from the without column -- the number the exclusion removes."
        ),
        "rows_usable": int(len(d)),
        "rows_dropped_incoherent": incoherent,
        "utilities": int(d["utility_id"].nunique()),
        "years": sorted(int(y) for y in d["year"].unique()),
        "standards": d["standard"].value_counts().to_dict(),
    }

    # National picture, customer-weighted, per year. An unweighted mean over
    # utilities would let a co-op with 300 customers count as much as an IOU
    # with three million.
    per_year = []
    for year, g in d.groupby("year"):
        cust = g["customers"].sum()
        with_med = (g["saidi_with"] * g["customers"]).sum() / cust
        without = (g["saidi_without"] * g["customers"]).sum() / cust
        per_year.append(
            {
                "year": int(year),
                "utilities": int(len(g)),
                "customers_covered": int(cust),
                "saidi_with_med": round(float(with_med), 1),
                "saidi_without_med": round(float(without), 1),
                "minutes_hidden_per_customer": round(float(with_med - without), 1),
                "share_of_outage_time_hidden": round(
                    float((with_med - without) / with_med), 4
                )
                if with_med
                else None,
                "customer_hours_hidden": round(
                    float(g["customer_minutes_hidden"].sum() / 60), 0
                ),
            }
        )
    results["per_year"] = sorted(per_year, key=lambda r: r["year"])

    # Distribution across utilities, pooled.
    results["distribution"] = {
        "median_minutes_hidden": round(float(d["hidden_minutes"].median()), 1),
        "p90_minutes_hidden": round(float(d["hidden_minutes"].quantile(0.90)), 1),
        "p99_minutes_hidden": round(float(d["hidden_minutes"].quantile(0.99)), 1),
        "max_minutes_hidden": round(float(d["hidden_minutes"].max()), 1),
        "median_share_hidden": round(float(d["hidden_share"].median()), 4),
        "pct_utilities_hiding_over_half": round(
            100 * float((d["hidden_share"] > 0.5).mean()), 2
        ),
        "pct_utility_years_with_zero_med": round(
            100 * float((d["hidden_minutes"] <= 0).mean()), 2
        ),
    }

    # Does the exclusion bite differently by ownership? Descriptive only.
    d["owner_class"] = np.where(
        d["ownership"].eq("Investor Owned"),
        "investor_owned",
        np.where(
            d["ownership"].eq("Cooperative"),
            "cooperative",
            np.where(d["ownership"].isin(PUBLIC), "public", "other"),
        ),
    )
    by_owner = []
    for owner, g in d.groupby("owner_class"):
        cust = g["customers"].sum()
        with_med = (g["saidi_with"] * g["customers"]).sum() / cust
        without = (g["saidi_without"] * g["customers"]).sum() / cust
        by_owner.append(
            {
                "ownership": owner,
                "utility_years": int(len(g)),
                "customers": int(cust),
                "saidi_with_med": round(float(with_med), 1),
                "saidi_without_med": round(float(without), 1),
                "minutes_hidden": round(float(with_med - without), 1),
                "share_hidden": round(float((with_med - without) / with_med), 4)
                if with_med
                else None,
            }
        )
    results["by_ownership"] = sorted(by_owner, key=lambda r: -r["customers"])

    # The worst individual filings, as a sanity check on the arithmetic.
    worst = d.nlargest(10, "hidden_minutes")[
        ["year", "utility_name", "state", "ownership", "customers", "saidi_with", "saidi_without", "hidden_minutes"]
    ]
    results["largest_single_exclusions"] = [
        {
            "year": int(r.year),
            "utility": str(r.utility_name),
            "state": str(r.state),
            "ownership": str(r.ownership),
            "customers": int(r.customers),
            "saidi_with_med": round(float(r.saidi_with), 1),
            "saidi_without_med": round(float(r.saidi_without), 1),
            "minutes_hidden": round(float(r.hidden_minutes), 1),
        }
        for r in worst.itertuples()
    ]

    OUT.write_text(json.dumps(results, indent=2) + "\n")

    print(
        f"{results['rows_usable']:,} usable utility-year filings, "
        f"{results['utilities']:,} utilities, years {results['years'][0]}-{results['years'][-1]}"
    )
    print(f"  dropped as incoherent (without > with): {incoherent}")
    print(
        f"\n{'year':>6}{'utilities':>11}{'customers':>13}"
        f"{'SAIDI w/ MED':>14}{'w/o MED':>10}{'hidden':>9}{'% hidden':>10}"
    )
    for r in results["per_year"]:
        print(
            f"{r['year']:>6}{r['utilities']:>11,}{r['customers_covered']:>13,}"
            f"{r['saidi_with_med']:>14,.1f}{r['saidi_without_med']:>10,.1f}"
            f"{r['minutes_hidden_per_customer']:>9,.1f}"
            f"{100*r['share_of_outage_time_hidden']:>9.1f}%"
        )
    print("\nby ownership, customer-weighted, pooled across years")
    print(f"  {'class':16}{'customers':>13}{'w/ MED':>10}{'w/o MED':>10}{'hidden':>9}{'% hidden':>10}")
    for r in results["by_ownership"]:
        print(
            f"  {r['ownership']:16}{r['customers']:>13,}{r['saidi_with_med']:>10,.1f}"
            f"{r['saidi_without_med']:>10,.1f}{r['minutes_hidden']:>9,.1f}"
            f"{100*r['share_hidden']:>9.1f}%"
        )
    dd = results["distribution"]
    print(
        f"\nacross utility-years: median {dd['median_minutes_hidden']} min hidden, "
        f"p90 {dd['p90_minutes_hidden']}, p99 {dd['p99_minutes_hidden']}, "
        f"max {dd['max_minutes_hidden']:,.0f}"
    )
    print(
        f"  {dd['pct_utilities_hiding_over_half']}% of utility-years hide more than "
        f"half their outage time; {dd['pct_utility_years_with_zero_med']}% report no "
        f"major event days at all"
    )
    print(f"\nresults -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
