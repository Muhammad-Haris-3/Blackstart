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


def run_variant(con: duckdb.DuckDBPyConnection, v: dict, sev: pd.DataFrame) -> dict:
    """Rebuild one variant end to end and fit the primary model to it."""
    t0 = time.time()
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
    n_events = int(sample["event_observed"].sum())

    fit = run_model.fit_primary(frame, weighted=True)

    # Non-convergence is recorded, not retried away. On the dst clock readings
    # every remedy that leaves the estimator intact was tried by hand and all
    # of them failed: reduced Newton steps (0.5, 0.25, 0.1 via fit_options),
    # dropping the cluster-robust sandwich, and warm-starting from the std
    # solution. The design matrix is full rank -- 8 of 8, with collinearity no
    # worse than std's (0.7312 against 0.7310) on a sample 67 rows smaller --
    # so lifelines' "high collinearity" message is misleading; the partial
    # likelihood simply will not optimise here.
    #
    # The remedies NOT tried are the ones that would have produced a number by
    # changing what is being estimated: a ridge penalizer, dropping a
    # covariate, or loosening the convergence tolerance. A robustness row that
    # looks like the others but came from a different estimator is worse than
    # a missing row, so this stays missing.
    converged = bool(fit.get("fitted"))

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
        "hazard_ratio": fit.get("hazard_ratio"),
        "ci_low_model_based": fit.get("ci_low"),
        "ci_high_model_based": fit.get("ci_high"),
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


def summarise(rows: list[dict]) -> dict:
    fitted = [r for r in rows if r.get("fitted") and r.get("hazard_ratio")]
    hrs = sorted(r["hazard_ratio"] for r in fitted)
    primary = next((r for r in rows if r.get("is_primary")), None)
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
        "primary_hazard_ratio": primary.get("hazard_ratio") if primary else None,
        "interval_basis": "model-based (stratified Cox), NOT the registered bootstrap",
        "limitation": (
            "No cluster bootstrap and no proportional-hazards test was run for "
            "these variants. The registered interval is a 1000-resample cluster "
            "bootstrap over utilities, which took 18h 55m for the primary fit "
            "alone; repeating it across every variant is weeks of compute on "
            "this hardware. Every interval in this file is therefore the "
            "model-based one, which Amendment 4 established under-covers at "
            "about 91.5% against a nominal 95%. A variant whose interval "
            "excludes 1.0 has not overturned the null -- it carries the kind of "
            "interval Amendment 4 rejected. These rows test the stability of "
            "the POINT ESTIMATE across analyst choices. The registered interval "
            "and the verdict belong to the primary specification alone."
        ),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["segmentation", "join"],
                    help="run one family rather than both")
    ap.add_argument("--list", action="store_true",
                    help="print the variants that would run and stop")
    ap.add_argument("--fresh", action="store_true",
                    help="ignore existing results and re-run everything")
    args = ap.parse_args()

    todo = variants(args.only)
    if args.list:
        for v in todo:
            print(f"  {v['family']:13s} {v['key']}" + ("  <- primary" if is_primary(v) else ""))
        print(f"\n{len(todo)} variants")
        return 0

    done: dict[str, dict] = {}
    if OUT.exists() and not args.fresh:
        prev = json.loads(OUT.read_text())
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
                 "summary": summarise(rows), "variants": rows},
                indent=2, default=str) + "\n")
    finally:
        cleanup(con)
        con.close()

    s = summarise(rows)
    print("\n" + json.dumps(s, indent=2))
    print(f"\nresults -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
