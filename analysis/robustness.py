"""Does the M3 verdict survive the choices that were not forced on us?

Section 6 admits a verdict only if it holds "across all 27 segmentation sets,
all 3 join windows and both DST readings". Those sweeps already existed as
*descriptions* -- events.py printed what each parameter set does to the event
count, storm_join.py printed what each window does to the match rate -- but
neither kept its variants. `sweep_events` was dropped at the end of the sweep
and every window except the primary went into `tmp_match` and was overwritten.
Nothing downstream could ever be fitted to them.

This rebuilds each variant, carries it the whole way through eligibility, the
storm join and the severity attach, and refits the primary model on it.

    python analysis/robustness.py                 # all variants, resumable
    python analysis/robustness.py --only join     # one family
    python analysis/robustness.py --list          # what would run

── What this does NOT do, and why ────────────────────────────────────────────
**No cluster bootstrap, and no proportional-hazards test.** The registered
interval is a 1000-resample bootstrap over utilities; on the primary fit that
took 18h 55m on this hardware. Thirty of them is five weeks of continuous
compute for a laptop, which is not a defensible use of the machine and is not
what a sensitivity analysis is for.

So every interval reported here is the **model-based** one from the stratified
Cox, which Amendment 4 established is too narrow: it under-covers at roughly
91.5% against a nominal 95%. That matters for reading this table. A variant
whose interval excludes 1.0 has NOT overturned the null -- its interval is the
kind Amendment 4 rejected. What this table can show is whether the *point
estimate* is stable across the analyst's choices, which is the question section
6 is really asking of the segmentation and window grids.

The registered interval belongs to the primary specification alone, and only
the primary specification carries a verdict.

── Design ────────────────────────────────────────────────────────────────────
One-at-a-time, not factorial. Section 6 names three dimensions; varying them
together would be 27 x 3 x 2 = 162 fits, and a full factorial answers a
question nobody asked -- the interaction of a gap tolerance with a clock
reading is not a scientific concern here. Each family varies one dimension and
holds the others at the registered defaults, which is 27 + 6 = 33 fits with the
primary appearing in both families as a consistency check on this harness: if
the primary specification does not reproduce m3_results.json exactly, something
in the variant plumbing is wrong and every other row is suspect.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

import eligibility
import events as events_mod
import run_model
import storm_join
from attach_severity import derive, load_severity, attach

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "blackstart.duckdb"
OUT = Path(__file__).resolve().parent / "robustness_results.json"

# The registered primary, named once so a variant can be recognised as it.
PRIMARY_PARAMS = dict(events_mod.DEFAULTS)
PRIMARY_WINDOW = ("primary_6_24", 6, 24)
PRIMARY_CLOCK = "std"

# Variant tables are prefixed so they can never be mistaken for the registered
# ones, and are dropped when the run finishes.
T_EVENTS = "rb_events"
T_ELIG = "rb_elig"
T_PEAKS = "rb_peaks"
T_MATCH = "rb_match"
T_SEV = "rb_matched_sev"


def segmentation_grid() -> list[dict]:
    """The same 27 sets events.py sweeps, rebuilt here rather than imported.

    events.sweep() builds its grid inline and drops the table, so there is no
    object to import. This mirrors it exactly; if the two ever disagree the
    harness is measuring a grid the pre-registration did not name.
    """
    grid = []
    for gap in (1, 2, 4):
        for min_cust in (10, 25, 100):
            for min_frac in (0.0, 0.005, 0.02):
                grid.append(
                    {
                        "min_customers": min_cust,
                        "min_frac_customers": min_frac,
                        "gap_tolerance_ticks": gap,
                        "min_duration_ticks": events_mod.DEFAULTS["min_duration_ticks"],
                    }
                )
    return grid


def variants(only: str | None) -> list[dict]:
    out: list[dict] = []
    if only in (None, "segmentation"):
        for params in segmentation_grid():
            out.append(
                {
                    "family": "segmentation",
                    "key": (
                        f"gap{params['gap_tolerance_ticks']}"
                        f"_cust{params['min_customers']}"
                        f"_frac{params['min_frac_customers']}"
                    ),
                    "params": params,
                    "window": PRIMARY_WINDOW,
                    "clock": PRIMARY_CLOCK,
                }
            )
    if only in (None, "join"):
        for label, before, after in storm_join.WINDOWS:
            for clock in storm_join.CLOCKS:
                out.append(
                    {
                        "family": "join",
                        "key": f"{label}__{clock}",
                        "params": dict(PRIMARY_PARAMS),
                        "window": (label, before, after),
                        "clock": clock,
                    }
                )
    return out


def is_primary(v: dict) -> bool:
    return (
        v["params"] == PRIMARY_PARAMS
        and tuple(v["window"]) == PRIMARY_WINDOW
        and v["clock"] == PRIMARY_CLOCK
    )


# Columns the fit never treats as covariates. Everything else that survives
# analytic_sample() is one, which is how this stays in step with the registered
# model's covariate set rather than repeating it and drifting.
NON_COVARIATES = {"restore_h", "event_observed", "episode_id", "utility",
                  "ipw_trimmed"}


def fit_phreg(m: pd.DataFrame) -> dict:
    """Fit the variant with statsmodels, unweighted.

    Why this estimator and not the registered one: lifelines cannot fit 23 of
    the 33 variants. Not collinearity -- the design is full rank with
    correlation no worse than samples that do fit -- and not step length,
    clustering, starting point or batch_mode; all were tried and all failed.
    The outcome is heavily tied by construction (43,795 rows over 653 distinct
    durations, the 15-minute grid of Amendment 2), and lifelines' Newton
    iteration will not invert on these samples. statsmodels' PHReg fits the
    same partial likelihood and converges in about 40 seconds.

    Two differences from the registered fit, both forced and both material:

    **Unweighted.** PHReg takes no case weights, so the coverage IPW is not
    applied. The row SELECTION is still made by run_model.analytic_sample with
    weighted=True, so the sample is the same rows the registered model would
    use -- only the weighting inside the likelihood is dropped.

    **Model-based intervals.** Passing groups= for a cluster-robust sandwich
    returns an all-NaN covariance on these samples, so the reported interval is
    the model-based one. Amendment 4 established that this kind of interval
    under-covers at roughly 91.5% against a nominal 95%, which is why it is not
    the registered interval and why no row here can carry a verdict.

    The whole table uses this one estimator. A table mixing weighted lifelines
    rows with unweighted statsmodels rows would have rows that cannot be
    compared to each other, which is the one thing a sensitivity analysis must
    not have.
    """
    from statsmodels.duration.hazard_regression import PHReg

    if m.empty or m["episode_id"].nunique() < 2 or len(m) < 100:
        return {"fitted": False, "reason": "no strata retain exposure variation"}
    cols = [c for c in m.columns if c not in NON_COVARIATES]
    if "is_q1" not in cols:
        return {"fitted": False, "reason": "exposure column absent"}
    try:
        mod = PHReg(
            m["restore_h"].to_numpy(float),
            m[cols].to_numpy(float),
            status=m["event_observed"].to_numpy(int),
            strata=m["episode_id"].to_numpy(),
            ties="efron",
        )
        r = mod.fit()
    except Exception as exc:
        return {"fitted": False, "reason": f"{type(exc).__name__}: {exc}"}

    i = cols.index("is_q1")
    lo, hi = np.exp(r.conf_int()[i])
    if not np.isfinite([lo, hi]).all():
        lo = hi = None
    return {
        "fitted": True,
        "estimator": "statsmodels PHReg, Efron ties, stratified, UNWEIGHTED",
        "interval": "model-based (not cluster-robust, not the registered bootstrap)",
        "n": int(len(m)),
        "events": int(m["event_observed"].sum()),
        "episodes": int(m["episode_id"].nunique()),
        "hazard_ratio": round(float(np.exp(r.params[i])), 4),
        "ci_low_model_based": round(float(lo), 4) if lo is not None else None,
        "ci_high_model_based": round(float(hi), 4) if hi is not None else None,
        "p_value": float(r.pvalues[i]),
        "terms": {c: round(float(np.exp(b)), 4) for c, b in zip(cols, r.params)},
    }


def fit_weighted(m: pd.DataFrame) -> dict:
    """The registered specification, point estimate only (Amendments 8, 9).

    IPW-weighted stratified Efron Cox via fastcox, which reproduces the
    registered lifelines fit to four decimals on the primary sample and fits
    the tie structure lifelines cannot. No interval: fastcox's sandwich failed
    Amendment 8's gate (Amendment 9), and any variant whose point estimate
    could meet the positive rule is decided by its own bootstrap instead.
    """
    from fastcox import _blocks, _stratum_terms, stratified_cox

    if m.empty or m["episode_id"].nunique() < 2 or len(m) < 100:
        return {"fitted": False, "reason": "no strata retain exposure variation"}
    cols = [c for c in m.columns if c not in NON_COVARIATES]
    args = (m[cols].to_numpy(float), m["restore_h"].to_numpy(float),
            m["event_observed"].to_numpy(np.int64), m["episode_id"].to_numpy())
    w = m["ipw_trimmed"].to_numpy(float)
    beta = stratified_cox(*args, weights=w)
    i = cols.index("is_q1")
    # The score at the returned coefficients (Amendment 10): ~0 is a maximum,
    # anything else is a stalled fit that must not pass as a result.
    g = sum(_stratum_terms(Xs, ts, es, beta, ws)[1] for Xs, ts, es, ws, _ in _blocks(*args, w))
    gmax = float(np.max(np.abs(g)))
    if not np.isfinite(beta[i]) or gmax > 1e-4:
        return {"fitted": False, "reason": f"did not converge (max |score| {gmax:.1e})"}
    return {
        "fitted": True,
        "estimator": "fastcox stratified Efron Cox, IPW-weighted (registered spec)",
        "interval": "none -- see Amendment 9",
        "n": int(len(m)),
        "events": int(m["event_observed"].sum()),
        "episodes": int(m["episode_id"].nunique()),
        "hazard_ratio": round(float(np.exp(beta[i])), 4),
        "max_abs_score": gmax,
        "terms": {c: round(float(np.exp(b)), 4) for c, b in zip(cols, beta)},
    }


FIT = fit_phreg


def run_variant(con: duckdb.DuckDBPyConnection, v: dict, sev: pd.DataFrame) -> dict:
    """Rebuild one variant end to end and fit the primary model to it."""
    t0 = time.time()
    label, before, after = v["window"]
    frame, audit, sample, sample_audit = variant_sample(con, v, sev)
    n_events = int(sample["event_observed"].sum())

    # Row selection is the registered one -- analytic_sample(weighted=True)
    # keeps exactly the rows the registered model would use. Only the weighting
    # inside the likelihood is dropped, because PHReg cannot take case weights.
    fit = FIT(sample)
    converged = bool(fit.get("fitted"))
    return _row(v, audit, sample_audit, fit, converged, n_events, t0)


def variant_sample(con: duckdb.DuckDBPyConnection, v: dict, sev: pd.DataFrame):
    """The variant's assembled frame and its registered analytic sample."""
    label, before, after = v["window"]

    # Segmentation only needs rebuilding when it differs from the registered
    # one; the join family can read the tables that are already on disk.
    if v["family"] == "segmentation":
        events_mod.segment(con, v["params"], table=T_EVENTS)
        eligibility.build(con, src=T_EVENTS, dst=T_ELIG)
        storm_join.build_event_peaks(con, src=T_ELIG, dst=T_PEAKS)
        peaks = T_PEAKS
    else:
        peaks = "eligible_event_peaks"

    storm_join.match(con, v["clock"], before, after, T_MATCH, peaks=peaks)

    d = attach(con, sev, matched=T_MATCH)
    con.execute(f"DROP TABLE IF EXISTS {T_SEV}")
    con.execute(f"CREATE TABLE {T_SEV} AS SELECT * FROM d")

    frame, audit = run_model.assemble(con, source=T_SEV)
    frame = frame.rename(columns={"restore_hours_from_peak": "restore_h"})
    frame["event_observed"] = (~frame["right_censored"].astype(bool)).astype(int)
    if "competing_event" not in frame:
        frame["competing_event"] = 0

    # Power on the analytic sample, before the fit, exactly as the primary does:
    # computing it on the assembled frame overstates it by more than double.
    sample, sample_audit = run_model.analytic_sample(frame, weighted=True)
    return frame, audit, sample, sample_audit


def _row(v, audit, sample_audit, fit, converged, n_events, t0) -> dict:
    label, before, after = v["window"]
    return {
        "family": v["family"],
        "key": v["key"],
        "is_primary": is_primary(v),
        "params": v["params"],
        "window": label,
        "hours_before": before,
        "hours_after": after,
        "clock": v["clock"],
        "matched_events": int(audit.get("source_rows", 0)),
        "n": fit.get("n"),
        "events": fit.get("events"),
        "episodes": fit.get("episodes"),
        "pct_rows_retained": sample_audit.get("pct_rows_retained"),
        "estimator": fit.get("estimator"),
        "hazard_ratio": fit.get("hazard_ratio"),
        "max_abs_score": fit.get("max_abs_score"),
        "ci_low_model_based": fit.get("ci_low_model_based"),
        "ci_high_model_based": fit.get("ci_high_model_based"),
        "p_value": fit.get("p_value"),
        "power_for_hr_0.90": round(run_model.power_for(n_events), 4),
        "minimum_detectable_hr": round(run_model.detectable_hr(n_events), 4),
        "fitted": bool(fit.get("fitted")),
        "converged": converged,
        "reason": fit.get("reason"),
        "seconds": round(time.time() - t0, 1),
    }


def cleanup(con: duckdb.DuckDBPyConnection) -> None:
    for t in (T_SEV, T_MATCH, T_PEAKS, T_ELIG, T_EVENTS):
        con.execute(f"DROP TABLE IF EXISTS {t}")


M3 = Path(__file__).resolve().parent / "m3_results.json"

# Paragraph separator, see the limitation text below.
PARA = chr(10) + chr(10)


def anchor() -> dict:
    """What dropping the weights costs, stated rather than assumed.

    The registered figures are read from m3_results.json, not refitted: that
    fit took 18h 55m and is the single source of the verdict. The primary
    specification also appears in this table, fitted the table's way, so the
    two sit side by side and a reader can see the gap for themselves instead of
    being asked to trust that it is small.
    """
    if not M3.exists():
        return {"available": False}
    d = json.loads(M3.read_text())
    pr = d.get("primary_stratified_cox", {})
    bs = d.get("bootstrap_interval", {})
    return {
        "available": True,
        "registered": {
            "estimator": "lifelines stratified Cox, IPW-weighted, cluster-robust",
            "interval": "1000-resample cluster bootstrap over utilities (Amendment 4)",
            "hazard_ratio": pr.get("hazard_ratio"),
            "ci_low": bs.get("ci_low"),
            "ci_high": bs.get("ci_high"),
            "n": pr.get("n"),
            "events": pr.get("events"),
            "verdict": d.get("decision", {}).get("verdict"),
        },
        "note": (
            "Compare the registered hazard ratio against this table's row for "
            "the same primary specification. The difference between them is "
            "what dropping the coverage weights costs on this data; the "
            "difference in interval width is what dropping the bootstrap "
            "costs. Neither row in this table carries the verdict."
        ),
    }


def summarise(rows: list[dict]) -> dict:
    fitted = [r for r in rows if r.get("fitted") and r.get("hazard_ratio")]
    hrs = sorted(r["hazard_ratio"] for r in fitted)
    primaries = [r for r in rows if r.get("is_primary")]
    return {
        "variants_run": len(rows),
        "variants_fitted": len(fitted),
        "variants_failed": len(rows) - len(fitted),
        "variants_not_converged": sorted(
            r["key"] for r in rows if not r.get("fitted")
        ),
        "hazard_ratio_min": hrs[0] if hrs else None,
        "hazard_ratio_max": hrs[-1] if hrs else None,
        "hazard_ratio_median": hrs[len(hrs) // 2] if hrs else None,
        "any_variant_crosses_positive_threshold": any(h <= 0.90 for h in hrs),
        "primary_in_this_table": [
            {"key": r["key"], "hazard_ratio": r.get("hazard_ratio")}
            for r in primaries
        ],
        "anchor_registered_fit": anchor(),
        "estimator": "statsmodels PHReg, Efron ties, stratified, UNWEIGHTED",
        "interval_basis": "model-based",
        # Paragraphs joined at runtime. PARA is chr(10) twice rather than an
        # escape: writing this text through tooling has silently turned newline
        # escapes into real line breaks twice, which broke the module both
        # times. There is no backslash in this file for that to happen to.
        "limitation": PARA.join([
            "READ THIS BEFORE QUOTING ANY ROW. These rows are NOT the "
            "registered specification and none of them carries a verdict. Two "
            "differences, both forced.",

            "(1) UNWEIGHTED. statsmodels PHReg takes no case weights, so the "
            "coverage IPW the registered model applies is absent here. It is "
            "used because lifelines, which does take weights, cannot fit 23 of "
            "these 33 samples: reduced Newton steps, dropping the cluster "
            "sandwich, dropping clustering, warm-starting from a converged "
            "solution and both batch_mode settings were all tried and all "
            "failed. The outcome is heavily tied by construction -- the "
            "15-minute grid disclosed in Amendment 2 -- and lifelines will not "
            "invert on it. Row selection is still the registered one, so these "
            "are the same rows, differently weighted.",

            "(2) MODEL-BASED INTERVALS, NOT THE REGISTERED BOOTSTRAP. The "
            "registered interval is a 1000-resample cluster bootstrap over "
            "utilities, which took 18h 55m for the primary fit alone; 33 of "
            "those is weeks of compute on this hardware. A cluster-robust "
            "sandwich was attempted instead and returns an all-NaN covariance "
            "on these samples, so the interval here is model-based. Amendment "
            "4 established that this kind of interval under-covers at roughly "
            "91.5% against a nominal 95%. A row whose interval excludes 1.0 "
            "has therefore NOT overturned the null -- it carries exactly the "
            "interval Amendment 4 rejected.",

            "What this table can show is whether the POINT ESTIMATE is stable "
            "across the analyst choices section 6 names. Section 6 asks whether "
            "the verdict survives those choices under the registered "
            "specification, and that question cannot be answered with the "
            "tooling available here -- see Amendment 6. The verdict belongs to "
            "m3_results.json alone.",
        ]),
    }


def weighted_summary(s: dict, rows: list[dict]) -> dict:
    """Amendment 8's reading, applied mechanically to the point estimates."""
    hrs = [r["hazard_ratio"] for r in rows if r.get("fitted") and r.get("hazard_ratio")]
    s["needs_bootstrap"] = sorted(
        r["family"] + "/" + r["key"] for r in rows
        if r.get("fitted") and r.get("hazard_ratio") and r["hazard_ratio"] <= 0.90
    )
    s["sign_flips"] = bool(hrs) and min(hrs) < 1.0 < max(hrs)
    s["clause_satisfied_in_letter"] = (
        s["variants_fitted"] == s["variants_run"]
        and not s["needs_bootstrap"] and not s["sign_flips"]
    )
    s["estimator"] = "fastcox stratified Efron Cox, IPW-weighted (registered spec)"
    s["interval_basis"] = "none -- Amendment 9"
    s["limitation"] = (
        "Point estimates under the registered weighted specification. No "
        "interval is reported (Amendment 9). A variant can only meet the "
        "positive rule if its HR is <= 0.90; any such variant is listed in "
        "needs_bootstrap and is decided by its own 1,000-resample cluster "
        "bootstrap, not by this table."
    )
    return s


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["segmentation", "join"],
                    help="run one family rather than both")
    ap.add_argument("--list", action="store_true",
                    help="print the variants that would run and stop")
    ap.add_argument("--fresh", action="store_true",
                    help="ignore existing results and re-run everything")
    ap.add_argument("--weighted", action="store_true",
                    help="Amendment 8: the registered weighted spec, to its own file")
    args = ap.parse_args()

    global OUT, FIT
    if args.weighted:
        OUT = OUT.with_name("robustness_weighted_results.json")
        FIT = fit_weighted

    todo = variants(args.only)
    if args.list:
        for v in todo:
            print(f"  {v['family']:13s} {v['key']}" + ("  <- primary" if is_primary(v) else ""))
        print(f"\n{len(todo)} variants")
        return 0

    done: dict[str, dict] = {}
    carried_all: dict[str, dict] = {}
    if OUT.exists() and not args.fresh:
        prev = json.loads(OUT.read_text())
        # Every prior row, kept whole. --only runs a single family, and writing
        # back just that family silently deleted the other one's rows the first
        # time this was used in anger.
        carried_all = {r["family"] + "/" + r["key"]: r for r in prev.get("variants", [])}
        # Only successful fits are cached. A failure is usually transient --
        # a convergence trip, a machine that went down mid-run -- and caching
        # it would mean a variant that failed once can never be retried
        # without --fresh, which would discard every good row to reach it.
        done = {
            r["family"] + "/" + r["key"]: r
            for r in prev.get("variants", [])
            if r.get("fitted")
        }
        if done:
            print(f"resuming: {len(done)} variants already on disk", flush=True)

    sev, avail = load_severity()
    if sev.empty:
        print("No ERA5 severity on disk. Run the fetches first.")
        return 1
    if not (avail.get("gust") and avail.get("temp") and avail.get("precip")):
        print(f"Severity panel is incomplete: {avail}. Robustness needs the "
              "same covariates the primary model used.")
        return 1
    sev = derive(sev, avail)

    todo_tags = {v["family"] + "/" + v["key"] for v in todo}
    carried = [r for tag, r in carried_all.items() if tag not in todo_tags]
    if carried:
        print(f"carrying {len(carried)} rows from families not in this run", flush=True)

    con = duckdb.connect(str(DB))
    rows: list[dict] = []
    started = time.time()
    try:
        for i, v in enumerate(todo, 1):
            tag = v["family"] + "/" + v["key"]
            if tag in done:
                rows.append(done[tag])
                print(f"  [{i:2}/{len(todo)}] {tag} cached", flush=True)
                continue
            try:
                r = run_variant(con, v, sev)
                rows.append(r)
                hr = r["hazard_ratio"]
                print(
                    f"  [{i:2}/{len(todo)}] {tag:34s} "
                    f"HR {hr if hr is not None else 'n/a'}  "
                    f"events {r['events'] or 0:>7,}  {r['seconds']:>6.1f}s"
                    + ("  <- primary" if r["is_primary"] else ""),
                    flush=True,
                )
            except Exception as exc:  # one bad variant must not lose the rest
                rows.append({"family": v["family"], "key": v["key"],
                             "is_primary": is_primary(v), "fitted": False,
                             "reason": f"{type(exc).__name__}: {exc}"})
                print(f"  [{i:2}/{len(todo)}] {tag} FAILED: {exc}", flush=True)
            # Written after every variant: this run is hours long and a crash
            # at variant 30 must not discard the first 29.
            OUT.write_text(json.dumps(
                {"run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "minutes": round((time.time() - started) / 60, 1),
                 "summary": ((lambda x: weighted_summary(x, carried + rows)) if args.weighted else (lambda x: x))(
                     summarise(carried + rows)),
                 "variants": carried + rows},
                indent=2, default=str) + "\n")
    finally:
        cleanup(con)
        con.close()

    s = summarise(carried + rows)
    if args.weighted:
        s = weighted_summary(s, carried + rows)
    print("\n" + json.dumps(s, indent=2))
    print(f"\nresults -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
