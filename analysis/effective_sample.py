"""How much of the matched sample can actually identify the estimand?

263,118 outage events matched a storm episode. That number is a headline and it
is not the sample that identifies anything.

The registered design compares counties hit by the *same* storm episode, with
episode fixed effects. Under that design:

  - An episode containing one county contributes nothing. There is no contrast.
  - An episode whose counties all sit in the same income quartile contributes
    nothing either -- the fixed effect absorbs it entirely.
  - An episode with two counties one income quartile apart contributes very
    little, and a handful of unusual wide-spread episodes could end up carrying
    the entire estimate while looking, in aggregate, like a quarter of a million
    observations.

That last failure is the dangerous one, because it produces a confident
coefficient with a tight interval that rests on almost nothing. So this module
computes the identifying sample directly, before any model is fitted:

  1. Episodes by county count, and how many events they carry.
  2. Within-episode income spread, unweighted and weighted by events.
  3. The identifying set -- episodes with at least two counties spanning at
     least one income quartile boundary -- and its share of the headline.
  4. Concentration: how much of the identifying weight sits in the largest few
     episodes.

No duration is regressed on anything here. Income enters only as a property of
the counties inside an episode, never against the outcome.

    python analysis/effective_sample.py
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
OUT = Path(__file__).resolve().parent / "effective_sample_results.json"


def load(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    cov = pd.read_parquet(INTERIM / "county_covariates.parquet")[
        ["fips", "median_hh_income", "pop_2023"]
    ]
    con.register("cov", cov)
    return con.execute(
        """
        SELECT m.episode_id, m.fips, m.restore_hours_from_peak,
               m.peak_frac_customers, m.year,
               c.median_hh_income, c.pop_2023
        FROM storm_matched m
        JOIN cov c ON c.fips = m.fips
        WHERE c.median_hh_income IS NOT NULL
        """
    ).df()


def main() -> int:
    con = duckdb.connect(str(DB), read_only=True)
    d = load(con)
    con.close()

    total_events = int(len(d))

    # National income quartiles, fixed once over the county universe so that an
    # episode's spread is measured against the country rather than against
    # whichever counties happen to be in it.
    cov = pd.read_parquet(INTERIM / "county_covariates.parquet")
    q = cov["median_hh_income"].dropna().quantile([0.25, 0.5, 0.75]).tolist()
    d["income_q"] = np.digitize(d["median_hh_income"], q) + 1

    per_ep = d.groupby("episode_id").agg(
        events=("fips", "size"),
        counties=("fips", "nunique"),
        quartiles=("income_q", "nunique"),
        q_min=("income_q", "min"),
        q_max=("income_q", "max"),
        inc_min=("median_hh_income", "min"),
        inc_max=("median_hh_income", "max"),
        inc_std=("median_hh_income", "std"),
    )
    per_ep["quartile_span"] = per_ep["q_max"] - per_ep["q_min"]
    per_ep["income_range"] = per_ep["inc_max"] - per_ep["inc_min"]

    results: dict = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "headline_matched_events": total_events,
        "episodes": int(len(per_ep)),
        "national_income_quartile_cuts": [round(float(x), 0) for x in q],
    }

    # 1. Episodes by county count.
    bands = []
    for label, lo, hi in [
        ("1 county", 1, 1),
        ("2-4", 2, 4),
        ("5-9", 5, 9),
        ("10-24", 10, 24),
        ("25-99", 25, 99),
        ("100+", 100, 10**9),
    ]:
        m = per_ep[(per_ep["counties"] >= lo) & (per_ep["counties"] <= hi)]
        bands.append(
            {
                "counties_per_episode": label,
                "episodes": int(len(m)),
                "events": int(m["events"].sum()),
                "pct_of_events": round(100 * float(m["events"].sum()) / total_events, 2),
            }
        )
    results["episodes_by_county_count"] = bands

    # 2. Single-county episodes contribute nothing under episode fixed effects.
    single = per_ep[per_ep["counties"] < 2]
    results["dropped_single_county"] = {
        "episodes": int(len(single)),
        "events": int(single["events"].sum()),
        "pct_of_events": round(100 * float(single["events"].sum()) / total_events, 2),
    }

    multi = per_ep[per_ep["counties"] >= 2]

    # 3. Of the multi-county episodes, how many span income?
    spread = []
    for label, cond in [
        ("all counties in one quartile", multi["quartiles"] == 1),
        ("spans 2 quartiles", multi["quartiles"] == 2),
        ("spans 3", multi["quartiles"] == 3),
        ("spans all 4", multi["quartiles"] == 4),
    ]:
        m = multi[cond]
        spread.append(
            {
                "band": label,
                "episodes": int(len(m)),
                "events": int(m["events"].sum()),
                "pct_of_events": round(100 * float(m["events"].sum()) / total_events, 2),
            }
        )
    results["multi_county_by_income_spread"] = spread

    # 4. The identifying set.
    ident = multi[multi["quartiles"] >= 2]
    results["identifying_set"] = {
        "episodes": int(len(ident)),
        "events": int(ident["events"].sum()),
        "pct_of_headline_events": round(
            100 * float(ident["events"].sum()) / total_events, 2
        ),
        "pct_of_episodes": round(100 * len(ident) / len(per_ep), 2),
        "median_counties_per_episode": float(ident["counties"].median()),
        "median_income_range": round(float(ident["income_range"].median()), 0),
        "p90_income_range": round(float(ident["income_range"].quantile(0.90)), 0),
    }

    # A stricter version: episodes spanning the first and fourth quartile, the
    # contrast the estimand is actually stated in.
    extreme = multi[(multi["q_min"] == 1) & (multi["q_max"] == 4)]
    results["q1_vs_q4_episodes"] = {
        "episodes": int(len(extreme)),
        "events": int(extreme["events"].sum()),
        "pct_of_headline_events": round(
            100 * float(extreme["events"].sum()) / total_events, 2
        ),
    }

    # 5. Concentration. If a small number of episodes carry the identifying
    #    weight, the interval will be far narrower than the evidence warrants.
    ev = ident["events"].sort_values(ascending=False)
    cum = ev.cumsum() / ev.sum() if len(ev) else pd.Series(dtype=float)
    conc = {}
    for k in (1, 10, 100, 1000):
        if len(ev) >= k:
            conc[f"top_{k}_episodes_pct_of_identifying_events"] = round(
                100 * float(ev.head(k).sum() / ev.sum()), 2
            )
    if len(ev):
        conc["episodes_to_reach_50pct"] = int((cum <= 0.50).sum() + 1)
        conc["episodes_to_reach_90pct"] = int((cum <= 0.90).sum() + 1)
        # Gini over episode event counts.
        x = np.sort(ev.values.astype(float))
        n = len(x)
        conc["gini_of_episode_sizes"] = round(
            float((2 * np.arange(1, n + 1) - n - 1).dot(x) / (n * x.sum())), 4
        )
    results["concentration"] = conc

    # 6. Within-episode income variation actually available, event-weighted.
    d2 = d.merge(
        ident[["counties", "quartiles"]], left_on="episode_id", right_index=True,
        how="inner",
    )
    within = d2.groupby("episode_id")["median_hh_income"].transform("mean")
    d2["income_demeaned"] = d2["median_hh_income"] - within
    results["within_episode_income_variation"] = {
        "events_in_identifying_set": int(len(d2)),
        "sd_income_overall": round(float(d["median_hh_income"].std()), 0),
        "sd_income_within_episode": round(float(d2["income_demeaned"].std()), 0),
        "share_of_variance_surviving_fixed_effects": round(
            float(d2["income_demeaned"].var() / d["median_hh_income"].var()), 4
        ),
    }

    OUT.write_text(json.dumps(results, indent=2, default=str) + "\n")

    print(f"headline matched events: {total_events:,} across {len(per_ep):,} episodes\n")
    print(f"  {'counties per episode':26}{'episodes':>10}{'events':>12}{'% events':>10}")
    for b in results["episodes_by_county_count"]:
        print(f"  {b['counties_per_episode']:26}{b['episodes']:>10,}"
              f"{b['events']:>12,}{b['pct_of_events']:>10.2f}")

    s = results["dropped_single_county"]
    print(f"\n  single-county episodes contribute nothing: "
          f"{s['events']:,} events ({s['pct_of_events']}%) drop out")

    print(f"\n  {'multi-county, income spread':26}{'episodes':>10}{'events':>12}{'% events':>10}")
    for b in results["multi_county_by_income_spread"]:
        print(f"  {b['band']:26}{b['episodes']:>10,}{b['events']:>12,}"
              f"{b['pct_of_events']:>10.2f}")

    i = results["identifying_set"]
    print(f"\n  IDENTIFYING SET: {i['events']:,} events in {i['episodes']:,} episodes "
          f"= {i['pct_of_headline_events']}% of the headline")
    e = results["q1_vs_q4_episodes"]
    print(f"  spanning Q1 and Q4: {e['events']:,} events in {e['episodes']:,} episodes "
          f"({e['pct_of_headline_events']}%)")

    c = results["concentration"]
    for k, v in c.items():
        print(f"    {k:48} {v}")
    w = results["within_episode_income_variation"]
    print(f"\n  income SD overall ${w['sd_income_overall']:,.0f}, "
          f"within-episode ${w['sd_income_within_episode']:,.0f} "
          f"({100*w['share_of_variance_surviving_fixed_effects']:.1f}% of variance survives)")
    print(f"\nresults -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
