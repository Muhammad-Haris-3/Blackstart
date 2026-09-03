"""Cluster bootstrap over utilities, and the gate it has to pass.

Amendment 4: the confidence interval for the primary estimate comes from a
bootstrap that resamples *utilities*, not from the model's asymptotic or
cluster-robust variance. At 200 replications the model-based interval covered
91.5% of the time against a nominal 95% -- a real false-positive rate near
8.5% -- because utility frailty is in the data-generating process and not in
the model, and cluster-robust standard errors compensate only partly.

Utilities are the resampling unit because that is the level the unmodelled
dependence lives at. Episodes stay as strata inside each resample, and an
episode that loses its exposure variation in a resample is dropped there,
exactly as in the primary fit.

**This is a gate, not an improvement.** The amendment requires >= 94% coverage
of a planted hazard ratio on the synthetic harness before the method touches a
real restoration time. A bootstrap that does not cover is not a better
interval, it is a differently wrong one, and the honest response is to say so.

    python analysis/bootstrap_ci.py --validate --reps 50 --boots 100
    python analysis/bootstrap_ci.py --validate --quick      # smoke test
"""

from __future__ import annotations

import argparse
import json
import math
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "bootstrap_ci_results.json"

TRUE_HR = 0.85
COVERAGE_GATE = 0.94
EXPOSURE = "is_q1"
DURATION = "duration_grid"
EVENT = "observed"


def _prepare(d: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Rows the stratified Cox can use: complete, and in a stratum that varies."""
    m = d[cols + [DURATION, EVENT, "episode_id"]].dropna().copy()
    if m.empty:
        return m
    keep = m.groupby("episode_id")[EXPOSURE].transform("nunique") > 1
    return m[keep]


def point_estimate(d: pd.DataFrame, cols: list[str]) -> dict:
    """The stratified Cox fit, with its model-based interval for comparison."""
    from lifelines import CoxPHFitter

    m = _prepare(d, cols + ["utility"])
    if len(m) < 60 or m["episode_id"].nunique() < 3:
        return {"fitted": False}
    try:
        cph = CoxPHFitter().fit(
            m, duration_col=DURATION, event_col=EVENT,
            strata=["episode_id"], cluster_col="utility", robust=True,
        )
        ci = cph.confidence_intervals_.loc[EXPOSURE]
    except Exception:
        return {"fitted": False}
    return {
        "fitted": True,
        "log_hr": float(cph.params_[EXPOSURE]),
        "hr": float(np.exp(cph.params_[EXPOSURE])),
        "model_ci_low": float(np.exp(ci.iloc[0])),
        "model_ci_high": float(np.exp(ci.iloc[1])),
        "n": int(len(m)),
    }


def cluster_bootstrap(d: pd.DataFrame, cols: list[str], boots: int,
                      rng: np.random.Generator) -> dict:
    """Resample utilities with replacement; refit; percentile interval.

    A utility drawn twice contributes its rows twice, which is the point -- that
    is what carries the within-utility dependence into the resampling
    distribution. The refits are plain: the bootstrap *is* the variance
    estimate, so asking lifelines for robust standard errors inside it would be
    both redundant and slower.
    """
    from fastcox import stratified_cox

    utils = d["utility"].dropna().unique()
    if len(utils) < 10:
        return {"ok": False, "reason": "too few utilities to resample"}

    by_util = {u: g for u, g in d.groupby("utility")}
    draws: list[float] = []
    failures = 0

    for b in range(boots):
        pick = rng.choice(utils, size=len(utils), replace=True)
        rs = pd.concat([by_util[u] for u in pick], ignore_index=True)
        # Episode labels are deliberately left alone. An earlier version
        # suffixed them per draw, so that a utility drawn twice would not have
        # its copies pooled -- which sounds careful and destroyed the design:
        # utilities and episodes are crossed, not nested, so relabelling by
        # utility splits every episode into utility-sized fragments, each with
        # one county and therefore no exposure variation. Every resample was
        # discarded and the bootstrap returned nothing at all. Keeping episode
        # identity means a duplicated utility simply contributes its rows to
        # the same stratum twice, which is what resampling with replacement is
        # supposed to do.
        m = _prepare(rs, cols)
        if len(m) < 60 or m["episode_id"].nunique() < 3:
            failures += 1
            continue
        try:
            beta = stratified_cox(
                m[cols].to_numpy(float),
                m[DURATION].to_numpy(float),
                m[EVENT].to_numpy(np.int64),
                m["episode_id"].to_numpy(),
            )
            b0 = float(beta[cols.index(EXPOSURE)])
            if not np.isfinite(b0) or abs(b0) > 10:
                failures += 1
            else:
                draws.append(b0)
        except Exception:
            failures += 1

    if len(draws) < max(5, boots // 2):
        return {"ok": False, "reason": f"only {len(draws)} usable resamples",
                "failures": failures}

    lo, hi = np.percentile(draws, [2.5, 97.5])
    return {
        "ok": True,
        "boots_requested": boots,
        "boots_used": len(draws),
        "failures": failures,
        "boot_ci_low": float(np.exp(lo)),
        "boot_ci_high": float(np.exp(hi)),
        "boot_sd_log_hr": float(np.std(draws, ddof=1)),
        "boot_median_hr": float(np.exp(np.median(draws))),
    }


def validate(reps: int, boots: int, episodes: int, seed: int = 20260903) -> dict:
    """Does the bootstrap interval cover the planted hazard ratio?

    Model-based and bootstrap intervals are computed on the *same* simulated
    datasets, so the comparison is paired and the difference is the method
    rather than the draw.
    """
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from m3_simulation import simulate

    rng = np.random.default_rng(seed)
    cols = [EXPOSURE, "severity"]

    rows = []
    started = time.time()
    for r in range(reps):
        d = simulate(rng, n_episodes=episodes)
        pt = point_estimate(d, cols)
        if not pt.get("fitted"):
            continue
        bs = cluster_bootstrap(d, cols, boots, rng)
        rec = {
            "rep": r,
            "hr": pt["hr"],
            "model_covers": int(pt["model_ci_low"] <= TRUE_HR <= pt["model_ci_high"]),
            "model_width": pt["model_ci_high"] - pt["model_ci_low"],
        }
        if bs.get("ok"):
            rec["boot_covers"] = int(bs["boot_ci_low"] <= TRUE_HR <= bs["boot_ci_high"])
            rec["boot_width"] = bs["boot_ci_high"] - bs["boot_ci_low"]
            rec["boots_used"] = bs["boots_used"]
        rows.append(rec)
        if (r + 1) % 5 == 0:
            el = time.time() - started
            print(
                f"  {r+1}/{reps} reps  ({el:.0f}s, ~{el/(r+1)*(reps-r-1)/60:.0f} min left)",
                flush=True,
            )

    res = pd.DataFrame(rows)
    out: dict = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "planted_hazard_ratio": TRUE_HR,
        "reps": int(len(res)),
        "boots_per_rep": boots,
        "episodes_per_rep": episodes,
        "coverage_gate": COVERAGE_GATE,
        "seconds": round(time.time() - started, 1),
    }
    for name in ("model", "boot"):
        col = f"{name}_covers"
        if col not in res:
            continue
        v = res[col].dropna()
        cov = float(v.mean())
        mcse = math.sqrt(max(cov * (1 - cov), 1e-9) / max(len(v), 1))
        out[f"{name}_based"] = {
            "reps": int(len(v)),
            "coverage": round(cov, 4),
            "mc_se": round(mcse, 4),
            "coverage_ci": [round(cov - 1.96 * mcse, 4), round(cov + 1.96 * mcse, 4)],
            "mean_ci_width": round(float(res[f"{name}_width"].mean()), 4),
        }

    b = out.get("boot_based")
    if b:
        out["gate"] = {
            "required": COVERAGE_GATE,
            "achieved": b["coverage"],
            "passes": bool(b["coverage"] >= COVERAGE_GATE),
            "passes_within_mc_error": bool(
                b["coverage"] + 1.96 * b["mc_se"] >= COVERAGE_GATE
            ),
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--reps", type=int, default=50)
    ap.add_argument("--boots", type=int, default=100)
    ap.add_argument("--episodes", type=int, default=400)
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()

    if args.quick:
        args.reps, args.boots, args.episodes = 3, 15, 200

    if not args.validate:
        print("nothing to do -- pass --validate")
        return 0

    print(
        f"validating cluster bootstrap: {args.reps} reps x {args.boots} resamples "
        f"x {args.episodes} episodes",
        flush=True,
    )
    out = validate(args.reps, args.boots, args.episodes)
    OUT.write_text(json.dumps(out, indent=2, default=str) + "\n")

    print(f"\nplanted HR {TRUE_HR}   {out['reps']} usable reps\n")
    print(f"  {'interval':16}{'coverage':>10}{'95% CI':>20}{'mean width':>13}")
    for name, label in (("model_based", "model-based"), ("boot_based", "cluster bootstrap")):
        s = out.get(name)
        if s:
            ci = f"[{s['coverage_ci'][0]:.3f}, {s['coverage_ci'][1]:.3f}]"
            print(f"  {label:16}{s['coverage']:>10.3f}{ci:>20}{s['mean_ci_width']:>13.4f}")
    g = out.get("gate")
    if g:
        verdict = "PASSES" if g["passes"] else (
            "within MC error" if g["passes_within_mc_error"] else "FAILS"
        )
        print(f"\n  gate >= {g['required']}: {g['achieved']:.3f} -> {verdict}")
    print(f"\nresults -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
