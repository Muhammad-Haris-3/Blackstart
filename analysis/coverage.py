"""M0 gate: is the silence in EAGLE-I ignorable?

Blackstart's eventual question is whether restoration takes longer in poorer
places. That question is only answerable if the counties missing from the
outage record are missing for reasons unrelated to the answer. This module
measures whether that is true, before any restoration time is computed.

It produces four things:

  1. The county universe against the observed universe -- who never appears.
  2. What the publisher already says about coverage, and where this differs.
  3. The mechanism test: is absence predicted by utility ownership, rurality
     and income, and in which direction?
  4. The time dimension: ticks where the national collector recorded nothing,
     which is a different failure from a county that is never watched.

Nothing here estimates a restoration time. If (3) shows that absence is
strongly predicted by the same covariates the eventual equity claim rests on,
the honest output of this project is a bound, not an estimate.

    python analysis/coverage.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import statsmodels.api as sm

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "blackstart.duckdb"
INTERIM = ROOT / "data" / "interim"
RAW = ROOT / "data" / "raw"
OUT = Path(__file__).resolve().parent / "coverage_results.json"

# Ownership classes that do not, as a rule, run a public outage map. The
# hypothesis under test is that EAGLE-I's scraper cannot see them, so their
# customers are absent from the record rather than never out of power.
NON_IOU = ("Cooperative", "Municipal", "Political Subdivision", "State", "Federal")


def load_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    con = duckdb.connect(str(DB), read_only=True)
    presence = con.execute(
        """
        SELECT fips, county_name, state_name, months_present, first_year,
               last_year, ticks_observed, days_observed, peak_customers_out,
               customer_ticks
        FROM county_presence
        """
    ).df()
    span = con.execute(
        "SELECT min(year), max(year), count(DISTINCT year) FROM outage_obs"
    ).fetchone()
    panel_months = con.execute(
        "SELECT count(DISTINCT (CAST(year AS INTEGER) * 100 + month(ts))) FROM outage_obs"
    ).fetchone()[0]
    ticks = con.execute(
        """
        SELECT min(ts) AS first_ts, max(ts) AS last_ts, count(*) AS ticks_present
        FROM tick_calendar
        """
    ).df()
    con.close()

    cov = pd.read_parquet(INTERIM / "county_covariates.parquet")
    mix = pd.read_parquet(INTERIM / "county_ownership_mix.parquet")
    presence.attrs["span"] = span
    presence.attrs["panel_months"] = panel_months
    presence.attrs["ticks"] = ticks.iloc[0].to_dict()
    return presence, cov, mix


# Superseded geographies, and what they became. Presence recorded under an old
# code has to be credited to the modern county or the modern county looks
# unwatched.
#
# Connecticut: the eight counties were replaced by nine planning regions in
# 2022. EAGLE-I reported under the old counties until June 2025 and under the
# planning regions after, and the two do not nest -- planning regions are
# different groupings of the same towns. EAGLE-I covered Connecticut statewide
# throughout, so a planning region is credited with any month in which any
# Connecticut code appeared. That is an approximation and it is the right one
# here: the alternative, a population-weighted town-level split, would change
# nothing, because every old county reports in essentially every month.
#
# Alaska: Valdez-Cordova (02261) was split into Chugach (02063) and Copper
# River (02066) effective 2019; Wade Hampton (02270) became Kusilvak (02158)
# in 2015.
CT_OLD = [f"090{n:02d}" for n in range(1, 16, 2)]
CT_NEW = [f"091{n}0" for n in range(1, 10)]

SUPERSEDED: dict[str, list[str]] = {
    **{new: CT_OLD for new in CT_NEW},
    "02063": ["02261"],
    "02066": ["02261"],
    "02158": ["02270"],
    "02198": ["02201"],
    "02275": ["02280"],
    "02105": ["02232"],
    "02230": ["02232"],
}


def reconcile_geography(con: duckdb.DuckDBPyConnection, presence: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Credit each modern county with months observed under its old codes.

    Without this, Connecticut's nine planning regions carry 8 months of the
    134-month panel -- the months since EAGLE-I switched codes -- when the
    state was in fact observed for 124 to 127 of them under the old county
    codes. That is a naive FIPS join producing a silently wrong answer, which
    is precisely the failure FINDINGS section 7 warned about.
    """
    months = con.execute(
        "SELECT fips, CAST(year AS INTEGER) * 100 + month AS ym FROM county_month_presence"
    ).df()
    by_fips = months.groupby("fips")["ym"].apply(set).to_dict()

    changed = []
    presence = presence.set_index("fips")
    for new, olds in SUPERSEDED.items():
        union = set(by_fips.get(new, set()))
        for old in olds:
            union |= by_fips.get(old, set())
        if not union:
            continue
        before = int(presence.at[new, "months_present"]) if new in presence.index else 0
        after = len(union)
        if after > before:
            if new not in presence.index:
                # A modern county that never reported under its own code still
                # inherits its predecessor's coverage. Copper River was created
                # out of Valdez-Cordova in 2019 and has never appeared in
                # EAGLE-I under 02066, but it was watched for every month
                # Valdez-Cordova was. Skipping it -- as an earlier version did
                # -- records a county that was covered for 40 months as never
                # observed.
                presence.loc[new] = {
                    c: np.nan for c in presence.columns
                }
                presence.at[new, "months_present"] = 0
                presence.at[new, "ticks_observed"] = 0
            presence.at[new, "months_present"] = after
            changed.append(
                {"fips": new, "months_before": before, "months_after": after,
                 "credited_from": olds}
            )
    presence = presence.reset_index()
    return presence, {
        "counties_reconciled": len(changed),
        "detail": changed[:20],
    }


def build_panel(presence: pd.DataFrame, cov: pd.DataFrame, mix: pd.DataFrame) -> pd.DataFrame:
    """One row per county in the Census universe, observed or not.

    The join is left from the county universe, deliberately. Joining from the
    outage data would make the missing counties disappear from the analysis of
    missingness, which is the trap this whole module exists to avoid.
    """
    mix_latest = mix.sort_values("year").groupby("fips", as_index=False).last()
    panel = cov.merge(presence, on="fips", how="left", suffixes=("", "_obs")).merge(
        mix_latest.drop(columns=["year"]), on="fips", how="left"
    )
    panel["observed"] = panel["ticks_observed"].notna()
    panel["ticks_observed"] = panel["ticks_observed"].fillna(0)
    panel["months_present"] = panel["months_present"].fillna(0)
    panel["log_pop"] = np.log10(panel["pop_2023"].clip(lower=1))
    panel["income_k"] = panel["median_hh_income"] / 1000.0
    return panel


def universe_summary(panel: pd.DataFrame) -> dict:
    n = len(panel)
    obs = int(panel["observed"].sum())
    missing = panel[~panel["observed"]]
    return {
        "counties_in_census_universe": n,
        "counties_ever_observed": obs,
        "counties_never_observed": n - obs,
        "pct_never_observed": round(100 * (n - obs) / n, 2),
        "population_never_observed": int(missing["pop_2023"].sum()),
        "pct_us_population_never_observed": round(
            100 * missing["pop_2023"].sum() / panel["pop_2023"].sum(), 2
        ),
        "eaglei_customers_never_observed": int(
            missing["eaglei_customers"].fillna(0).sum()
        ),
        "states_with_most_missing": (
            missing.groupby("state_name").size().sort_values(ascending=False).head(10).to_dict()
        ),
    }


def contrast(panel: pd.DataFrame) -> dict:
    """Descriptive contrast between observed and never-observed counties.

    Reported before any model, because a model can be argued with and a pair of
    medians cannot.
    """
    out = {}
    for col, label in [
        ("median_hh_income", "median_household_income"),
        ("poverty_pct", "poverty_rate"),
        ("rucc", "rural_urban_continuum_code"),
        ("pop_2023", "population"),
        ("noniou_share_of_utilities", "non_iou_share_of_utilities"),
        ("coop_share_of_utilities", "cooperative_share_of_utilities"),
    ]:
        if col not in panel:
            continue
        a = panel.loc[panel["observed"], col].dropna()
        b = panel.loc[~panel["observed"], col].dropna()
        if len(b) < 2:
            continue
        from scipy import stats

        u, p = stats.mannwhitneyu(a, b, alternative="two-sided")
        out[label] = {
            "observed_median": round(float(a.median()), 3),
            "never_observed_median": round(float(b.median()), 3),
            "observed_n": int(len(a)),
            "never_observed_n": int(len(b)),
            "mannwhitney_u": float(u),
            "p_value": float(p),
        }
    return out


def mechanism_model(panel: pd.DataFrame) -> dict:
    """Logistic regression of being observed at all.

    Not a causal model and not presented as one. Its job is to say whether the
    missingness is plausibly ignorable. A large, significant ownership
    coefficient means it is not, and that the eventual equity estimate needs
    bounds rather than a point.
    """
    cols = ["log_pop", "income_k", "rucc", "noniou_share_of_utilities"]
    d = panel.dropna(subset=cols + ["observed"]).copy()
    if d["observed"].nunique() < 2 or len(d) < 100:
        return {"fitted": False, "reason": "insufficient variation in outcome"}

    X = sm.add_constant(d[cols].astype(float))
    y = d["observed"].astype(int)
    try:
        res = sm.Logit(y, X).fit(disp=0, maxiter=200)
    except Exception as exc:  # separation, singular design
        return {"fitted": False, "reason": str(exc)}

    params = res.params
    conf = res.conf_int()
    terms = {}
    for name in params.index:
        terms[name] = {
            "coef": round(float(params[name]), 4),
            "odds_ratio": round(float(np.exp(params[name])), 4),
            "ci_low_or": round(float(np.exp(conf.loc[name, 0])), 4),
            "ci_high_or": round(float(np.exp(conf.loc[name, 1])), 4),
            "p_value": float(res.pvalues[name]),
        }
    return {
        "fitted": True,
        "n": int(len(d)),
        "observed_rate": round(float(y.mean()), 4),
        "pseudo_r2": round(float(res.prsquared), 4),
        "terms": terms,
    }


def extent_model(panel: pd.DataFrame, panel_months: int) -> dict:
    """How much of the panel is a county present for?

    Over the full twelve years only 50 counties are never observed at all, and
    a logistic regression on an outcome that rare is close to separated -- the
    intercept's confidence interval spans five orders of magnitude, which is
    the model saying it cannot see the boundary.

    The better-posed question, and the one the project actually needs, is not
    whether a county ever appears but for how much of the panel it appears.
    A county that enters the record in 2019 is missing for Harvey, Irma, Maria
    and Michael no matter how completely it is observed today, so an equity
    comparison for a 2017 storm cannot use it.

    Fitted as a fractional logit (GLM, binomial family, months present out of
    months in the panel) with robust standard errors -- n = 3,121 with a
    continuous outcome instead of 50 positives.
    """
    cols = ["log_pop", "income_k", "rucc", "noniou_share_of_utilities"]
    d = panel.dropna(subset=cols).copy()
    d["frac_present"] = (d["months_present"] / panel_months).clip(0, 1)

    X = sm.add_constant(d[cols].astype(float))
    try:
        res = sm.GLM(
            d["frac_present"],
            X,
            family=sm.families.Binomial(),
            var_weights=np.full(len(d), panel_months),
        ).fit(cov_type="HC0")
    except Exception as exc:
        return {"fitted": False, "reason": str(exc)}

    conf = res.conf_int()
    terms = {
        name: {
            "coef": round(float(res.params[name]), 4),
            "odds_ratio": round(float(np.exp(res.params[name])), 4),
            "ci_low_or": round(float(np.exp(conf.loc[name, 0])), 4),
            "ci_high_or": round(float(np.exp(conf.loc[name, 1])), 4),
            "p_value": float(res.pvalues[name]),
        }
        for name in res.params.index
    }

    bands = []
    for label, lo, hi in [
        ("never", -0.001, 0.001),
        ("under 25% of panel", 0.001, 0.25),
        ("25-75%", 0.25, 0.75),
        ("75-99%", 0.75, 0.99),
        ("99-100%", 0.99, 1.001),
    ]:
        m = d[(d["frac_present"] > lo) & (d["frac_present"] <= hi)]
        bands.append(
            {
                "band": label,
                "counties": int(len(m)),
                "population": int(m["pop_2023"].sum()),
                "median_income": (
                    round(float(m["median_hh_income"].median()), 0)
                    if m["median_hh_income"].notna().any()
                    else None
                ),
                "median_noniou_share": (
                    round(float(m["noniou_share_of_utilities"].median()), 3)
                    if m["noniou_share_of_utilities"].notna().any()
                    else None
                ),
            }
        )

    return {
        "fitted": True,
        "n": int(len(d)),
        "panel_months": int(panel_months),
        "mean_frac_present": round(float(d["frac_present"].mean()), 4),
        "median_frac_present": round(float(d["frac_present"].median()), 4),
        "terms": terms,
        "bands": bands,
        "counties_under_75pct": int((d["frac_present"] < 0.75).sum()),
        "population_under_75pct": int(d.loc[d["frac_present"] < 0.75, "pop_2023"].sum()),
    }


def published_comparison(panel: pd.DataFrame) -> dict:
    """What ORNL already publishes about coverage, and what it cannot say.

    coverage_history.csv gives customer-weighted coverage per state per year
    for 2018-2022 only. It is the right thing to check this work against, and
    it is also the reason the county-level question is still open: a state at
    92% does not say which 8% is dark.
    """
    ch = pd.read_csv(RAW / "coverage_history.csv")
    ch["year"] = "20" + ch["year"].str.split("/").str[-1]
    ch = ch[ch["total_customers"] > 0].copy()
    latest = ch[ch["year"] == ch["year"].max()]
    nat = {
        "years_published": sorted(ch["year"].unique().tolist()),
        "latest_year": str(ch["year"].max()),
        "national_best_case_coverage_pct": round(
            100 * latest["max_covered"].sum() / latest["total_customers"].sum(), 2
        ),
        "national_worst_case_coverage_pct": round(
            100 * latest["min_covered"].sum() / latest["total_customers"].sum(), 2
        ),
        "customers_invisible_best_case": int(
            latest["total_customers"].sum() - latest["max_covered"].sum()
        ),
        "customers_invisible_worst_case": int(
            latest["total_customers"].sum() - latest["min_covered"].sum()
        ),
        "worst_states": latest.nsmallest(10, "max_pct_covered")[
            ["state", "max_pct_covered", "total_customers", "max_covered"]
        ].to_dict("records"),
        "granularity": "state x year",
        "county_level_published": False,
        "years_of_archive_without_published_coverage": [
            y for y in range(2014, 2026) if str(y) not in set(ch["year"])
        ],
    }

    # Does state-level published coverage line up with the ownership mix this
    # project computed independently? If it does, the mechanism story is not
    # just plausible, it reproduces someone else's number.
    st = (
        panel.groupby("state_abbr")
        .apply(
            lambda g: pd.Series(
                {
                    "noniou_share": g["noniou_share_of_utilities"].mean(),
                    "coop_share": g["coop_share_of_utilities"].mean(),
                }
            ),
            include_groups=False,
        )
        .reset_index()
    )
    merged = latest.merge(st, left_on="state", right_on="state_abbr", how="inner")
    if len(merged) > 10:
        from scipy import stats

        for var in ("noniou_share", "coop_share"):
            m = merged.dropna(subset=[var, "max_pct_covered"])
            r, p = stats.pearsonr(m[var], m["max_pct_covered"])
            rho, prho = stats.spearmanr(m[var], m["max_pct_covered"])
            nat[f"corr_published_coverage_vs_{var}"] = {
                "n_states": int(len(m)),
                "pearson_r": round(float(r), 4),
                "pearson_p": float(p),
                "spearman_rho": round(float(rho), 4),
                "spearman_p": float(prho),
            }
    return nat


def collection_gaps() -> dict:
    """Ticks where nothing was recorded anywhere in the country.

    A county absent from a tick may have had power. A tick absent from the
    archive means nobody was recording, and every outage running through it is
    invisible nationwide. These are separate failures and are counted apart.
    """
    con = duckdb.connect(str(DB), read_only=True)
    gaps = con.execute(
        """
        WITH t AS (SELECT ts, lag(ts) OVER (ORDER BY ts) AS prev FROM tick_calendar)
        SELECT prev AS gap_start, ts AS gap_end,
               date_diff('minute', prev, ts) AS gap_minutes
        FROM t
        WHERE prev IS NOT NULL AND date_diff('minute', prev, ts) > 15
        ORDER BY gap_minutes DESC
        """
    ).df()
    span = con.execute(
        "SELECT date_diff('minute', min(ts), max(ts))/15 + 1 FROM tick_calendar"
    ).fetchone()[0]
    have = con.execute("SELECT count(*) FROM tick_calendar").fetchone()[0]
    thin = con.execute(
        """
        SELECT ts, counties_reporting, customers_out_national
        FROM tick_calendar ORDER BY counties_reporting ASC LIMIT 10
        """
    ).df()
    con.close()

    return {
        "expected_ticks_on_15min_grid": int(span),
        "ticks_present": int(have),
        "ticks_absent": int(span - have),
        "pct_of_timeline_unobserved": round(100 * (span - have) / span, 3),
        "n_gaps": int(len(gaps)),
        "longest_gaps": [
            {
                "start": str(r.gap_start),
                "end": str(r.gap_end),
                "minutes": int(r.gap_minutes),
                "hours": round(r.gap_minutes / 60, 1),
            }
            for r in gaps.head(10).itertuples()
        ],
        "thinnest_ticks": [
            {
                "ts": str(r.ts),
                "counties_reporting": int(r.counties_reporting),
                "customers_out_national": int(r.customers_out_national),
            }
            for r in thin.itertuples()
        ],
    }


def main() -> int:
    presence, cov, mix = load_frames()
    con = duckdb.connect(str(DB), read_only=True)
    presence, geo_fix = reconcile_geography(con, presence)
    con.close()
    panel = build_panel(presence, cov, mix)

    span = presence.attrs["span"]
    results: dict = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "archive_loaded": {
            "first_year": int(span[0]),
            "last_year": int(span[1]),
            "n_years": int(span[2]),
            "note": (
                "Coverage figures below describe only the years loaded. "
                "A county absent here may appear in a year not yet ingested."
            ),
        },
        "geography_reconciliation": geo_fix,
        "universe": universe_summary(panel),
        "observed_vs_missing": contrast(panel),
        "mechanism_model": mechanism_model(panel),
        "extent_model": extent_model(panel, presence.attrs["panel_months"]),
        "publisher_coverage": published_comparison(panel),
        "collection_gaps": collection_gaps(),
    }

    panel.to_parquet(INTERIM / "coverage_panel.parquet", index=False)
    OUT.write_text(json.dumps(results, indent=2, default=str) + "\n")

    u = results["universe"]
    print(
        f"counties: {u['counties_ever_observed']:,} observed of "
        f"{u['counties_in_census_universe']:,}  "
        f"({u['pct_never_observed']}% never seen, "
        f"{u['population_never_observed']:,} people)"
    )
    for k, v in results["observed_vs_missing"].items():
        print(
            f"  {k:34} observed {v['observed_median']:>10,.1f}   "
            f"never {v['never_observed_median']:>10,.1f}   p={v['p_value']:.3g}"
        )
    m = results["mechanism_model"]
    if m.get("fitted"):
        print(f"\nlogit P(observed), n={m['n']}, pseudo-R2={m['pseudo_r2']}")
        for name, t in m["terms"].items():
            print(
                f"  {name:28} OR {t['odds_ratio']:>8.3f}  "
                f"[{t['ci_low_or']:.3f}, {t['ci_high_or']:.3f}]  p={t['p_value']:.3g}"
            )
    e = results["extent_model"]
    if e.get("fitted"):
        print(
            f"\nfractional logit on share of the {e['panel_months']}-month "
            f"panel observed, n={e['n']}"
        )
        for name, t in e["terms"].items():
            print(
                f"  {name:28} OR {t['odds_ratio']:>8.3f}  "
                f"[{t['ci_low_or']:.3f}, {t['ci_high_or']:.3f}]  p={t['p_value']:.3g}"
            )
        print(f"  {'band':22}{'counties':>10}{'population':>14}{'med income':>12}{'non-IOU':>9}")
        for b in e["bands"]:
            print(
                f"  {b['band']:22}{b['counties']:>10,}{b['population']:>14,}"
                f"{(b['median_income'] or 0):>12,.0f}{(b['median_noniou_share'] or 0):>9.2f}"
            )
        print(
            f"  counties present for under 75% of the panel: {e['counties_under_75pct']:,} "
            f"({e['population_under_75pct']:,} people)"
        )

    g = results["collection_gaps"]
    print(
        f"\ntimeline: {g['ticks_absent']:,} of {g['expected_ticks_on_15min_grid']:,} "
        f"ticks have no national observation ({g['pct_of_timeline_unobserved']}%)"
    )
    print(f"results -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
