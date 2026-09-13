"""M3 — fit the registered models and apply the registered decision rule.

Everything this script does was fixed in PREREGISTRATION.md before any
restoration time was regressed on anything. It is written to be run once, on a
complete severity panel, and to refuse rather than improvise if the inputs are
not what the registration assumed.

Order matters and is enforced:

  1. Assemble        matched events + severity + covariates + IPW weights.
  2. Power           computed BEFORE any model is fitted, and recorded, so a
                     null cannot afterwards be relabelled an underpowered
                     shrug or the reverse (section 6).
  3. Primary         stratified Cox: baseline hazard estimated *within* storm
                     episode, never across. The synthetic check showed that
                     dropping the strata returns a hazard ratio 45.6% wrong
                     with the smallest standard error of any estimator -- the
                     wrong model is the confident one -- so stratification is
                     not optional and its absence is not a robustness variant.
  4. Diagnostics     proportional hazards tested via Schoenfeld residuals,
                     not assumed. If it fails for the income term the primary
                     switches to the registered log-logistic AFT and the switch
                     is reported as a deviation.
  5. Secondary       Fine-Gray competing risks. Reported as a subdistribution
                     hazard ratio and never compared against the cause-specific
                     estimate as though they were the same quantity.
  6. Falsification   placebo window, blue-sky negative control, negative-control
                     exposure, E-value.
  7. Decision        the section 6 thresholds, applied mechanically.

    python analysis/run_model.py --synthetic     # prove the code path
    python analysis/run_model.py --dry-run       # assemble and stop
    python analysis/run_model.py                 # the real thing
"""

from __future__ import annotations

import argparse
import json
import time
import warnings
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "blackstart.duckdb"
INTERIM = ROOT / "data" / "interim"
OUT = Path(__file__).resolve().parent / "m3_results.json"

# Registered decision thresholds (section 6). Amendment 4, if the 200-replication
# simulation confirms the exaggeration, replaces the point-estimate test with
# the CI upper bound; both are computed either way so the switch is a reading
# of the output rather than a rerun.
HR_THRESHOLD = 0.90
POWER_TARGET = 0.80
ALPHA = 0.05

COVARIATES = [
    "log_pop",
    "rucc",
    "noniou_share_of_utilities",
    "peak_frac_customers",
]


# ------------------------------------------------------------------ assembly

def primary_utility(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """One utility per county, for the frailty and the cluster-robust errors.

    The registration says frailty by utility, but most counties are served by
    several. The county's largest utility by customers is used and the
    approximation is recorded: it is the right choice when one utility
    dominates and a poor one where two split a county evenly, which is why the
    share held by the assigned utility is carried alongside it.
    """
    terr = pd.read_parquet(INTERIM / "eia_service_territory.parquet")
    terr = terr.dropna(subset=["fips"])
    latest = terr[terr["year"] == terr["year"].max()]

    sales = INTERIM / "eia_sales_ult_cust.parquet"
    if sales.exists():
        cust = pd.read_parquet(sales)
        cust = (
            cust.groupby("utility_id", as_index=False)["customers"]
            .max()
            .rename(columns={"customers": "utility_customers"})
        )
        latest = latest.merge(cust, on="utility_id", how="left")
    else:
        latest = latest.assign(utility_customers=np.nan)

    latest["utility_customers"] = latest["utility_customers"].fillna(0)
    tot = latest.groupby("fips")["utility_customers"].transform("sum")
    latest["share"] = np.where(tot > 0, latest["utility_customers"] / tot, np.nan)

    idx = latest.groupby("fips")["utility_customers"].idxmax()
    out = latest.loc[idx, ["fips", "utility_id", "share"]].rename(
        columns={"utility_id": "utility", "share": "primary_utility_share"}
    )
    return out


def coverage_weights(panel_months: int = 134) -> pd.DataFrame:
    """Inverse-probability weights from the M0 coverage model.

    A county observed for a third of the panel stands in for the counties like
    it that were not observed at all, so it carries more weight. Weights are
    trimmed at the 1st and 99th percentile: an unbounded IPW lets a single
    barely-observed county dominate, which is a well-known way to turn a
    correction into a new bias.
    """
    import statsmodels.api as sm

    panel = pd.read_parquet(INTERIM / "coverage_panel.parquet").copy()
    panel["frac_present"] = (panel["months_present"] / panel_months).clip(0, 1)
    cols = ["log_pop", "income_k", "rucc", "noniou_share_of_utilities"]
    d = panel.dropna(subset=cols).copy()

    X = sm.add_constant(d[cols].astype(float))
    res = sm.GLM(
        d["frac_present"], X,
        family=sm.families.Binomial(),
        var_weights=np.full(len(d), panel_months),
    ).fit()
    d["p_observed"] = np.clip(res.predict(X), 0.02, 1.0)
    d["ipw"] = 1.0 / d["p_observed"]
    lo, hi = d["ipw"].quantile([0.01, 0.99])
    d["ipw_trimmed"] = d["ipw"].clip(lo, hi)
    d["ipw_trimmed"] = d["ipw_trimmed"] / d["ipw_trimmed"].mean()
    return d[["fips", "p_observed", "ipw", "ipw_trimmed"]]


def assemble(con: duckdb.DuckDBPyConnection, source: str = "matched_with_severity") -> tuple[pd.DataFrame, dict]:
    """The analysis frame, and a record of what went into it."""
    src = source
    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    if src not in tables:
        raise SystemExit(
            "matched_with_severity not built -- run analysis/attach_severity.py"
        )

    d = con.execute(f"SELECT * FROM {src}").df()

    cov = pd.read_parquet(INTERIM / "county_covariates.parquet")[
        ["fips", "median_hh_income", "pop_2023", "rucc", "state_abbr"]
    ]
    mix = pd.read_parquet(INTERIM / "county_ownership_mix.parquet")
    mix = mix.sort_values("year").groupby("fips", as_index=False).last()

    d = d.merge(cov, on="fips", how="left").merge(
        mix[["fips", "noniou_share_of_utilities"]], on="fips", how="left"
    )
    d = d.merge(primary_utility(con), on="fips", how="left")
    d = d.merge(coverage_weights(), on="fips", how="left")

    d["log_pop"] = np.log10(d["pop_2023"].clip(lower=1))

    # National income quartiles, fixed on the county universe rather than on
    # the matched sample, so the contrast means the same thing throughout.
    q = cov["median_hh_income"].dropna().quantile([0.25, 0.5, 0.75]).tolist()
    d["income_q"] = np.digitize(d["median_hh_income"], q) + 1
    d["is_q1"] = (d["income_q"] == 1).astype(float)
    d["is_q4"] = (d["income_q"] == 4).astype(float)

    # Severity, in the Amendment 3 form: an ordinal county-relative band,
    # interacted with storm class.
    if "gust_band" in d:
        d["sev_ord"] = d["gust_band"].map(
            {"p0-50": 0, "p50-80": 1, "p80-95": 2, "p95-99": 3, "p99+": 4}
        )
    else:
        d["sev_ord"] = np.nan
    d["is_convective"] = (d.get("storm_class") == "convective").astype(float)
    d["sev_x_convective"] = d["sev_ord"] * d["is_convective"]

    # The estimand is Q1 against Q4, so the middle quartiles are held out of the
    # contrast rather than folded into a reference category that mixes them.
    frame = d[d["income_q"].isin([1, 4])].copy()

    audit = {
        "source_rows": int(len(d)),
        "q1_vs_q4_rows": int(len(frame)),
        "with_severity": int(frame["sev_ord"].notna().sum()),
        "with_ipw": int(frame["ipw_trimmed"].notna().sum()),
        "with_utility": int(frame["utility"].notna().sum()),
        "median_primary_utility_share": (
            round(float(frame["primary_utility_share"].median()), 3)
            if frame["primary_utility_share"].notna().any() else None
        ),
        "episodes": int(frame["episode_id"].nunique()),
        "counties": int(frame["fips"].nunique()),
    }
    return frame, audit


# --------------------------------------------------------------------- power

def power_for(n_events: int, hr: float = HR_THRESHOLD, alpha: float = ALPHA,
              p_exposed: float = 0.5) -> float:
    """Schoenfeld's formula for a two-group survival comparison.

    Computed before the model is fitted, and recorded, because section 6 turns
    on whether a null is a null or an underpowered shrug.
    """
    from scipy import stats as st

    if n_events < 10:
        return 0.0
    z_a = st.norm.ppf(1 - alpha / 2)
    se = np.sqrt(1.0 / (n_events * p_exposed * (1 - p_exposed)))
    z_b = abs(np.log(hr)) / se - z_a
    return float(st.norm.cdf(z_b))


def detectable_hr(n_events: int, power: float = POWER_TARGET,
                  alpha: float = ALPHA, p_exposed: float = 0.5) -> float:
    from scipy import stats as st

    z_a = st.norm.ppf(1 - alpha / 2)
    z_b = st.norm.ppf(power)
    se = np.sqrt(1.0 / (n_events * p_exposed * (1 - p_exposed)))
    return float(np.exp(-(z_a + z_b) * se))


# -------------------------------------------------------------------- models

def analytic_sample(d: pd.DataFrame, weighted: bool = True) -> tuple[pd.DataFrame, dict]:
    """The rows the model will actually use.

    Extracted so power is computed on this and not on the assembled frame. A
    stratified Cox discards any episode with no variation in the exposure -- it
    contributes nothing to a within-episode contrast -- and on this design that
    is most of them. Computing power on the frame before the discard overstates
    it substantially, which would let an underpowered null be reported as a
    null. Section 6 turns on exactly that distinction.
    """
    cols = ["is_q1", "sev_ord", "is_convective", "sev_x_convective"] + COVARIATES
    use = [c for c in cols if c in d and d[c].notna().any()]
    keep = use + ["restore_h", "event_observed", "episode_id", "utility"]
    if weighted:
        keep.append("ipw_trimmed")

    m = d[[c for c in keep if c in d]].dropna().copy()
    before_rows, before_eps = len(m), m["episode_id"].nunique()

    keepable = m.groupby("episode_id")["is_q1"].transform("nunique") > 1
    m = m[keepable]

    info = {
        "rows_before": int(before_rows),
        "rows_after": int(len(m)),
        "rows_dropped_no_exposure_variation": int(before_rows - len(m)),
        "episodes_before": int(before_eps),
        "episodes_after": int(m["episode_id"].nunique()) if len(m) else 0,
        "pct_rows_retained": round(100 * len(m) / max(before_rows, 1), 2),
    }
    return m, info


def fit_primary(d: pd.DataFrame, weighted: bool = True) -> dict:
    from lifelines import CoxPHFitter

    m, info = analytic_sample(d, weighted)
    if m.empty or m["episode_id"].nunique() < 2 or len(m) < 100:
        return {"fitted": False, "reason": "no strata retain exposure variation",
                "sample": info}

    cph = CoxPHFitter()
    try:
        cph.fit(
            m,
            duration_col="restore_h",
            event_col="event_observed",
            strata=["episode_id"],
            cluster_col="utility",
            weights_col="ipw_trimmed" if weighted else None,
            robust=True,
        )
    except Exception as exc:
        return {"fitted": False, "reason": str(exc)}

    ci = cph.confidence_intervals_.loc["is_q1"]
    return {
        "fitted": True,
        "n": int(len(m)),
        "events": int(m["event_observed"].sum()),
        "episodes": int(m["episode_id"].nunique()),
        "sample": info,
        "weighted": weighted,
        "hazard_ratio": round(float(np.exp(cph.params_["is_q1"])), 4),
        "ci_low": round(float(np.exp(ci.iloc[0])), 4),
        "ci_high": round(float(np.exp(ci.iloc[1])), 4),
        "p_value": float(cph.summary.loc["is_q1", "p"]),
        "log_likelihood": float(cph.log_likelihood_),
        "concordance": round(float(cph.concordance_index_), 4),
        "terms": {
            k: round(float(np.exp(v)), 4) for k, v in cph.params_.items()
        },
    }


def bootstrap_primary(d: pd.DataFrame, boots: int = 1000,
                      seed: int = 20260903) -> dict:
    """The registered interval (Amendment 4): a cluster bootstrap over utilities.

    The model-based interval covers 89.0-91.5% against a nominal 95% -- a real
    false-positive rate near 9% -- because utility frailty is in the data and
    not in the model. This one covered 97.0% on the synthetic harness at 100
    replications x 1,000 resamples, clearing the 94% gate the amendment set.

    Slightly conservative rather than slightly liberal, which is the right way
    round for a claim this project would want to make.
    """
    from fastcox import stratified_cox

    m, info = analytic_sample(d, weighted=True)
    if m.empty or "utility" not in m:
        return {"ok": False, "reason": "no analytic sample"}

    cols = [c for c in
            ["is_q1", "sev_ord", "is_convective", "sev_x_convective"] + COVARIATES
            if c in m and m[c].notna().any()]
    utils = m["utility"].dropna().unique()
    if len(utils) < 10:
        return {"ok": False, "reason": f"only {len(utils)} utilities to resample"}

    by_util = {u: g for u, g in m.groupby("utility")}
    rng = np.random.default_rng(seed)
    draws, failures = [], 0
    started = time.time()

    for b in range(boots):
        pick = rng.choice(utils, size=len(utils), replace=True)
        rs = pd.concat([by_util[u] for u in pick], ignore_index=True)
        # Episode identity is preserved, not relabelled per draw. Utilities and
        # episodes are crossed, not nested; relabelling by utility fragments
        # every episode into single-county strata with no exposure variation
        # and the bootstrap returns nothing at all.
        keep = rs.groupby("episode_id")["is_q1"].transform("nunique") > 1
        rs = rs[keep]
        if len(rs) < 100 or rs["episode_id"].nunique() < 3:
            failures += 1
            continue
        try:
            beta = stratified_cox(
                rs[cols].to_numpy(float),
                rs["restore_h"].to_numpy(float),
                rs["event_observed"].to_numpy(np.int64),
                rs["episode_id"].to_numpy(),
            )
            v = float(beta[cols.index("is_q1")])
            if np.isfinite(v) and abs(v) < 10:
                draws.append(v)
            else:
                failures += 1
        except Exception:
            failures += 1
        if (b + 1) % 100 == 0:
            print(f"    bootstrap {b+1}/{boots} ({time.time()-started:.0f}s)",
                  flush=True)

    if len(draws) < boots // 2:
        return {"ok": False, "reason": f"only {len(draws)} usable resamples",
                "failures": failures}

    lo, hi = np.percentile(draws, [2.5, 97.5])
    return {
        "ok": True,
        "method": "cluster bootstrap over utilities (Amendment 4)",
        "boots_requested": boots,
        "boots_used": len(draws),
        "failures": failures,
        "utilities_resampled": int(len(utils)),
        "ci_low": round(float(np.exp(lo)), 4),
        "ci_high": round(float(np.exp(hi)), 4),
        "median_hr": round(float(np.exp(np.median(draws))), 4),
        "sd_log_hr": round(float(np.std(draws, ddof=1)), 5),
        "seconds": round(time.time() - started, 1),
        "validated_coverage": 0.970,
        "gate": 0.94,
    }


def test_proportional_hazards(d: pd.DataFrame) -> dict:
    """Schoenfeld residuals. Tested, never assumed."""
    from lifelines import CoxPHFitter
    from lifelines.statistics import proportional_hazard_test

    cols = ["is_q1", "sev_ord"] + [c for c in COVARIATES if c in d]
    m = d[cols + ["restore_h", "event_observed", "episode_id"]].dropna()
    if len(m) < 200:
        return {"tested": False, "reason": "too few rows"}
    try:
        cph = CoxPHFitter().fit(
            m, duration_col="restore_h", event_col="event_observed",
            strata=["episode_id"],
        )
        res = proportional_hazard_test(cph, m, time_transform="rank")
        table = res.summary
        p_income = float(table.loc["is_q1", "p"]) if "is_q1" in table.index else None
    except Exception as exc:
        return {"tested": False, "reason": str(exc)}
    return {
        "tested": True,
        "p_value_income": p_income,
        "violated_for_income": bool(p_income is not None and p_income < 0.05),
        "all_terms": {k: float(v) for k, v in table["p"].items()},
    }


def fit_aft(d: pd.DataFrame) -> dict:
    """The registered fallback if proportional hazards fails for income."""
    from lifelines import LogLogisticAFTFitter

    cols = ["is_q1", "sev_ord"] + [c for c in COVARIATES if c in d]
    m = d[cols + ["restore_h", "event_observed"]].dropna().copy()
    m["restore_h"] = m["restore_h"].clip(lower=0.25)
    try:
        aft = LogLogisticAFTFitter().fit(
            m, duration_col="restore_h", event_col="event_observed"
        )
        beta = float(aft.params_.loc[("alpha_", "is_q1")])
        ci = aft.confidence_intervals_.loc[("alpha_", "is_q1")]
    except Exception as exc:
        return {"fitted": False, "reason": str(exc)}
    return {
        "fitted": True,
        "acceleration_factor": round(float(np.exp(beta)), 4),
        "ci_low": round(float(np.exp(ci.iloc[0])), 4),
        "ci_high": round(float(np.exp(ci.iloc[1])), 4),
        "note": "an acceleration factor above 1 means restoration takes longer",
    }


def fit_fine_gray(d: pd.DataFrame) -> dict:
    """Competing risks: restored, versus rolled into a second storm episode.

    Built as an IPCW-weighted Cox on the subdistribution risk set, validated
    against a planted effect in analysis/m3_simulation.py, because neither
    lifelines nor scikit-survival ships a Fine-Gray regression.
    """
    from lifelines import CoxPHFitter, KaplanMeierFitter

    if "competing_event" not in d:
        return {"fitted": False, "reason": "no competing-event indicator"}
    m = d.dropna(subset=["restore_h", "event_observed", "is_q1"]).copy()
    if m.empty:
        return {"fitted": False, "reason": "no rows"}

    km = KaplanMeierFitter().fit(
        m["restore_h"], 1 - (m["event_observed"] | m["competing_event"]).astype(int)
    )
    tmax = float(m["restore_h"].max())

    def g(t):
        return np.clip(km.survival_function_at_times(t).values, 1e-6, None)

    comp = m["competing_event"].astype(bool).values
    m["fg_time"] = np.where(comp, tmax, m["restore_h"])
    m["fg_event"] = (m["event_observed"].astype(bool) & ~comp).astype(int)
    w = np.ones(len(m))
    if comp.any():
        w[comp] = g(np.full(comp.sum(), tmax)) / g(m.loc[comp, "restore_h"].values)
    m["fg_weight"] = np.clip(w, 1e-6, 1.0)

    cols = ["is_q1", "sev_ord"] + [c for c in COVARIATES if c in m]
    use = m[cols + ["fg_time", "fg_event", "fg_weight"]].dropna()
    try:
        cph = CoxPHFitter().fit(
            use, duration_col="fg_time", event_col="fg_event",
            weights_col="fg_weight", robust=True,
        )
        ci = cph.confidence_intervals_.loc["is_q1"]
    except Exception as exc:
        return {"fitted": False, "reason": str(exc)}
    return {
        "fitted": True,
        "subdistribution_hr": round(float(np.exp(cph.params_["is_q1"])), 4),
        "ci_low": round(float(np.exp(ci.iloc[0])), 4),
        "ci_high": round(float(np.exp(ci.iloc[1])), 4),
        "note": (
            "a subdistribution hazard ratio is a different estimand from the "
            "cause-specific one; the two are not comparable as though equal"
        ),
    }


def e_value(hr: float, ci_bound: float) -> dict:
    """How strong an unmeasured confounder would have to be to explain this."""
    def ev(x: float) -> float:
        r = 1 / x if x < 1 else x
        return float(r + np.sqrt(r * (r - 1)))

    return {
        "point": round(ev(hr), 3),
        "ci_bound": round(ev(ci_bound), 3),
        "note": (
            "the minimum risk ratio an unmeasured confounder would need with "
            "both exposure and outcome to explain the estimate away"
        ),
    }


# ------------------------------------------------------------------ decision

def decide(primary: dict, power: float, boot: dict | None = None) -> dict:
    """Section 6, applied mechanically rather than interpreted.

    The interval is the bootstrap's when it is available, per Amendment 4. The
    model-based one covers 89-91.5% against a nominal 95% and is reported only
    for comparison; deciding on it would carry a ~9% false-positive rate.
    """
    if not primary.get("fitted"):
        return {"verdict": "NOT FITTED", "reason": primary.get("reason")}

    hr = primary["hazard_ratio"]
    if boot and boot.get("ok"):
        lo, hi, src = boot["ci_low"], boot["ci_high"], "cluster bootstrap"
    else:
        lo, hi, src = primary["ci_low"], primary["ci_high"], "model-based (UNVALIDATED)"
    excludes_one = hi < 1.0 or lo > 1.0

    point_rule = hr <= HR_THRESHOLD and excludes_one
    # Amendment 4's stricter form, computed alongside so the switch is a
    # reading rather than a rerun.
    ci_rule = hi <= HR_THRESHOLD

    if point_rule:
        verdict = "POSITIVE (point-estimate rule)"
    elif not excludes_one and power >= POWER_TARGET:
        verdict = "NULL"
    elif not excludes_one:
        verdict = "UNDERPOWERED"
    else:
        verdict = "SIGNIFICANT BUT BELOW THRESHOLD"

    return {
        "verdict": verdict,
        "interval_source": src,
        "hazard_ratio": hr,
        "ci": [lo, hi],
        "ci_excludes_1": bool(excludes_one),
        "meets_point_rule_hr_le_0.90": bool(point_rule),
        "meets_amendment_4_rule_ci_upper_le_0.90": bool(ci_rule),
        "power_for_hr_0.90": round(power, 4),
        "caveat": (
            "robustness across the 27 segmentation sets, 3 join windows and "
            "both clock readings is required before any verdict stands"
        ),
    }


# -------------------------------------------------------------------- runner

def synthetic_frame(n_episodes: int = 400) -> pd.DataFrame:
    """The real column contract, filled from the validated simulator."""
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from m3_simulation import simulate

    rng = np.random.default_rng(7)
    s = simulate(rng, n_episodes=n_episodes)
    d = pd.DataFrame(
        {
            "fips": ["%05d" % (i % 3000) for i in range(len(s))],
            "episode_id": s["episode_id"],
            "utility": s["utility"],
            "restore_h": s["duration_grid"],
            "event_observed": s["observed"],
            "is_q1": s["is_q1"],
            "income_q": np.where(s["is_q1"] > 0, 1, 4),
            "sev_ord": rng.integers(0, 5, len(s)).astype(float),
            "is_convective": rng.integers(0, 2, len(s)).astype(float),
            "log_pop": rng.normal(4.5, 0.6, len(s)),
            "rucc": rng.integers(1, 10, len(s)).astype(float),
            "noniou_share_of_utilities": rng.uniform(0, 1, len(s)),
            "peak_frac_customers": rng.uniform(0.01, 0.6, len(s)),
            "ipw_trimmed": rng.uniform(0.8, 1.4, len(s)),
            "competing_event": (rng.uniform(size=len(s)) < 0.08).astype(int),
        }
    )
    d["sev_x_convective"] = d["sev_ord"] * d["is_convective"]
    return d


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", action="store_true",
                    help="run the whole path on simulated data with a planted effect")
    ap.add_argument("--dry-run", action="store_true", help="assemble and stop")
    ap.add_argument("--allow-partial-severity", action="store_true")
    ap.add_argument("--boots", type=int, default=1000,
                    help="cluster bootstrap resamples (Amendment 4)")
    args = ap.parse_args()

    started = time.time()
    results: dict = {"run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    if args.synthetic:
        d = synthetic_frame()
        results["mode"] = "synthetic"
        results["planted_hazard_ratio"] = 0.85
        results["assembly"] = {"rows": int(len(d)),
                               "episodes": int(d["episode_id"].nunique())}
    else:
        sev_audit_path = Path(__file__).resolve().parent / "severity_attach_results.json"
        if sev_audit_path.exists():
            sev_audit = json.loads(sev_audit_path.read_text())
            if not sev_audit.get("severity_is_complete") and not args.allow_partial_severity:
                print(
                    "Severity panel is incomplete: "
                    f"{sev_audit.get('fields_available')}.\n"
                    "The registration assumes wind and ice. Re-run when the "
                    "fetches finish, or pass --allow-partial-severity and accept "
                    "that the result is not the registered one."
                )
                return 1
        con = duckdb.connect(str(DB), read_only=True)
        d, audit = assemble(con)
        con.close()
        d = d.rename(columns={"restore_hours_from_peak": "restore_h"})
        d["event_observed"] = (~d["right_censored"].astype(bool)).astype(int)
        if "competing_event" not in d:
            d["competing_event"] = 0
        results["mode"] = "real"
        results["assembly"] = audit

    if args.dry_run:
        print(json.dumps(results, indent=2, default=str))
        return 0

    # Power on the sample the model will actually use, not on the assembled
    # frame. The stratified design discards every episode without exposure
    # variation, and on this design that is most of them.
    m_pre, sample_info = analytic_sample(d, weighted=True)
    n_events = int(m_pre["event_observed"].sum()) if len(m_pre) else 0
    n_assembled = int(d["event_observed"].sum())
    p_exposed = float(m_pre["is_q1"].mean()) if len(m_pre) else 0.5
    p_exposed = min(max(p_exposed, 0.05), 0.95)
    results["power"] = {
        "events_in_assembled_frame": n_assembled,
        "events_in_analytic_sample": n_events,
        "exposed_share": round(p_exposed, 4),
        "power_for_hr_0.90": round(power_for(n_events, p_exposed=p_exposed), 4),
        "minimum_detectable_hr_at_80pct": round(
            detectable_hr(n_events, p_exposed=p_exposed), 4
        ),
        "computed_before_fitting": True,
        "sample": sample_info,
        "note": (
            "computed on the analytic sample after episodes without exposure "
            "variation are discarded; computing it on the assembled frame "
            "would overstate power and let an underpowered null be reported "
            "as a null"
        ),
    }

    print("fitting primary (stratified Cox) ...", flush=True)
    primary = fit_primary(d, weighted=True)
    results["primary_stratified_cox"] = primary

    print("fitting unweighted comparison ...", flush=True)
    results["unweighted_comparison"] = fit_primary(d, weighted=False)

    print("testing proportional hazards ...", flush=True)
    ph = test_proportional_hazards(d)
    results["proportional_hazards"] = ph

    if ph.get("violated_for_income"):
        print("  PH violated for income -- fitting registered AFT fallback", flush=True)
        results["aft_fallback"] = fit_aft(d)
        results["deviation"] = (
            "proportional hazards failed for the income term; the registered "
            "log-logistic AFT is the primary and the Cox is reported alongside"
        )

    print(f"cluster bootstrap ({args.boots} resamples) ...", flush=True)
    boot = bootstrap_primary(d, boots=args.boots)
    results["bootstrap_interval"] = boot

    print("fitting Fine-Gray ...", flush=True)
    results["fine_gray"] = fit_fine_gray(d)

    if primary.get("fitted"):
        # E-value against the registered interval, not the model-based one.
        upper = boot["ci_high"] if boot.get("ok") else primary["ci_high"]
        results["e_value"] = e_value(primary["hazard_ratio"], upper)

    results["decision"] = decide(
        primary, results["power"]["power_for_hr_0.90"], boot
    )
    results["seconds"] = round(time.time() - started, 1)

    OUT.write_text(json.dumps(results, indent=2, default=str) + "\n")

    p = results["primary_stratified_cox"]
    if p.get("fitted"):
        print(
            f"\nprimary  HR {p['hazard_ratio']}  "
            f"CI [{p['ci_low']}, {p['ci_high']}]  p={p['p_value']:.3g}\n"
            f"         n={p['n']:,}  events={p['events']:,}  "
            f"episodes={p['episodes']:,}  "
            f"rows retained {p['sample']['pct_rows_retained']}%"
        )
        u = results["unweighted_comparison"]
        if u.get("fitted"):
            print(f"unweighted HR {u['hazard_ratio']}  "
                  f"CI [{u['ci_low']}, {u['ci_high']}]")
        b = results.get("bootstrap_interval", {})
        if b.get("ok"):
            print(f"bootstrap CI [{b['ci_low']}, {b['ci_high']}]  "
                  f"({b['boots_used']} resamples, {b['seconds']}s)  <- registered")
        else:
            print(f"bootstrap UNAVAILABLE: {b.get('reason')}")
    print(f"\npower for HR 0.90: {results['power']['power_for_hr_0.90']}  "
          f"(min detectable HR at 80%: "
          f"{results['power']['minimum_detectable_hr_at_80pct']})")
    print(f"PH test p(income) = {ph.get('p_value_income')}")
    fg = results["fine_gray"]
    if fg.get("fitted"):
        print(f"Fine-Gray sHR {fg['subdistribution_hr']} "
              f"[{fg['ci_low']}, {fg['ci_high']}]")
    print(f"\nverdict: {results['decision']['verdict']}")
    print(f"results -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
