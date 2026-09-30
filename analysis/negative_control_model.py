"""The blue-sky negative control, as a model (Amendments 5 and 7).

The registered stratified Cox, fitted to outages with no storm, on the
substitute stratum Amendment 7 fixed before any of this ran: state x calendar
day of the peak. Everything else is run_model.py's code, imported, not copied.

    python analysis/negative_control_model.py --quick    # power, point, bridge
    python analysis/negative_control_model.py            # + 1,000-resample bootstrap

The bootstrap checkpoints every draw to a .jsonl beside the results, so a
restart resumes rather than repeats a multi-day run.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from attach_severity import BAND_LABELS, BANDS  # noqa: E402
from run_model import (  # noqa: E402
    COVARIATES, DB, INTERIM, analytic_sample, assemble, detectable_hr,
    fit_primary, power_for,
)

HERE = Path(__file__).resolve().parent
OUT = HERE / "negative_control_model_results.json"
DRAWS = HERE / "negative_control_bootstrap_draws.jsonl"
SEED = 20260903  # the registered bootstrap's seed
CALM_CONSTANTS = ["is_convective", "sev_x_convective"]  # zero by definition


def state_day(d: pd.DataFrame) -> pd.Series:
    """Amendment 7's stratum."""
    return d["fips"].str[:2] + "_" + pd.to_datetime(d["peak_ts"]).dt.strftime("%Y-%m-%d")


def gust_bands() -> pd.DataFrame:
    """The same county-relative gust band attach_severity.derive() builds."""
    g = pd.read_parquet(INTERIM / "era5_gust_daily.parquet", columns=["fips", "day", "gust_max_ms"])
    g["day"] = pd.to_datetime(g["day"]).dt.date
    pct = g.groupby("fips")["gust_max_ms"].rank(pct=True)
    g["gust_band"] = pd.cut(pct, BANDS, labels=BAND_LABELS, right=False).astype(str)
    return g[["fips", "day", "gust_band"]]


def blue_sky_frame(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    d = con.execute(
        """
        SELECT g.fips, g.event_seq, t.ts AS peak_ts, g.restore_hours_from_peak,
               g.peak_frac_customers, g.right_censored, g.year
        FROM event_eligibility g
        JOIN tick_index t ON t.tick_no = g.peak_tick
        LEFT JOIN storm_matched m USING (fips, event_seq)
        WHERE g.eligible AND m.episode_id IS NULL AND g.year BETWEEN 2015 AND 2025
        """
    ).df()
    d["day"] = pd.to_datetime(d["peak_ts"]).dt.date
    d = d.merge(gust_bands(), on=["fips", "day"], how="left").drop(columns="day")
    d["episode_id"] = state_day(d)
    d["storm_class"] = "calm"
    return d


def prepare(d: pd.DataFrame) -> pd.DataFrame:
    """run_model.main()'s post-assembly steps, unchanged."""
    d = d.rename(columns={"restore_hours_from_peak": "restore_h"})
    d["event_observed"] = (~d["right_censored"].astype(bool)).astype(int)
    return d


def point(d: pd.DataFrame) -> dict:
    """Registered lifelines fit; Amendment 7's fallback noted if it fails."""
    p = fit_primary(d, weighted=True)
    p["estimator"] = "lifelines stratified Cox, IPW, cluster-robust"
    return p


# ------------------------------------------------------------- bootstrap

_BY_UTIL: dict = {}
_COLS: list = []


def _init(by_util: dict, cols: list) -> None:
    global _BY_UTIL, _COLS
    _BY_UTIL, _COLS = by_util, cols


def _one(job: tuple[int, np.ndarray]) -> tuple[int, float | None]:
    """bootstrap_primary's loop body, verbatim in logic."""
    from fastcox import stratified_cox

    b, pick = job
    rs = pd.concat([_BY_UTIL[u] for u in pick], ignore_index=True)
    rs = rs[rs.groupby("episode_id")["is_q1"].transform("nunique") > 1]
    if len(rs) < 100 or rs["episode_id"].nunique() < 3:
        return b, None
    try:
        beta = stratified_cox(
            rs[_COLS].to_numpy(float), rs["restore_h"].to_numpy(float),
            rs["event_observed"].to_numpy(np.int64), rs["episode_id"].to_numpy(),
        )
        v = float(beta[_COLS.index("is_q1")])
        return b, (v if np.isfinite(v) and abs(v) < 10 else None)
    except Exception:
        return b, None


def bootstrap(d: pd.DataFrame, boots: int, workers: int, draws_path: Path = DRAWS) -> dict:
    m, _ = analytic_sample(d, weighted=True)
    cols = [c for c in ["is_q1", "sev_ord", "is_convective", "sev_x_convective"] + COVARIATES
            if c in m and m[c].notna().any()]
    utils = m["utility"].dropna().unique()
    by_util = {u: g for u, g in m.groupby("utility")}

    # Same seed, same draw order as the registered bootstrap.
    rng = np.random.default_rng(SEED)
    picks = [rng.choice(utils, size=len(utils), replace=True) for _ in range(boots)]

    done: dict[int, float | None] = {}
    if draws_path.exists():
        for line in draws_path.read_text().splitlines():
            r = json.loads(line)
            done[r["b"]] = r["v"]
    todo = [(b, picks[b]) for b in range(boots) if b not in done]
    print(f"  bootstrap: {len(done)} cached, {len(todo)} to fit, {workers} workers", flush=True)

    started = time.time()
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(by_util, cols)) as ex, \
            draws_path.open("a") as f:
        for i, (b, v) in enumerate(ex.map(_one, todo, chunksize=1), 1):
            done[b] = v
            f.write(json.dumps({"b": b, "v": v}) + "\n")
            f.flush()
            if i % 25 == 0:
                el = time.time() - started
                print(f"    {len(done)}/{boots}  ({el/3600:.1f}h, ~{el/i*(len(todo)-i)/3600:.1f}h left)",
                      flush=True)

    draws = [v for v in done.values() if v is not None]
    if len(draws) < boots // 2:
        return {"ok": False, "reason": f"only {len(draws)} usable resamples"}
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return {
        "ok": True, "method": "cluster bootstrap over utilities (Amendments 4, 7)",
        "boots_requested": boots, "boots_used": len(draws),
        "failures": boots - len(draws), "utilities_resampled": int(len(utils)),
        "ci_low": round(float(np.exp(lo)), 4), "ci_high": round(float(np.exp(hi)), 4),
        "median_hr": round(float(np.exp(np.median(draws))), 4),
    }


def read_control(boot: dict) -> str:
    """Amendment 5's table, applied mechanically."""
    lo, hi = boot["ci_low"], boot["ci_high"]
    if lo <= 1.0 <= hi:
        return "PASS: interval includes 1.0; the storm null stands"
    if hi < 1.0:
        return "DESIGN FAILURE: excludes 1.0 in the same direction as the storm estimate"
    return "OPPOSITE DIRECTION: excludes 1.0 above; reported, not explained away"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="skip the bootstrap")
    ap.add_argument("--boots", type=int, default=1000)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = ap.parse_args()

    started = time.time()
    res: dict = {"run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "amendment": 7, "stratum": "state x calendar day of peak"}

    con = duckdb.connect(str(DB), read_only=True)
    con.register("blue_sky_with_severity", blue_sky_frame(con))
    blue, audit = assemble(con, source="blue_sky_with_severity")
    storm, _ = assemble(con)
    con.close()

    blue = prepare(blue).drop(columns=CALM_CONSTANTS)
    storm = prepare(storm)
    storm["episode_id"] = state_day(storm)
    res["assembly"] = audit

    # Power first, on the analytic sample, as the registration requires.
    m, info = analytic_sample(blue, weighted=True)
    n_ev = int(m["event_observed"].sum())
    p_exp = min(max(float(m["is_q1"].mean()), 0.05), 0.95)
    res["power"] = {
        "events_in_analytic_sample": n_ev, "exposed_share": round(p_exp, 4),
        "power_for_hr_0.90": round(power_for(n_ev, p_exposed=p_exp), 4),
        "minimum_detectable_hr_at_80pct": round(detectable_hr(n_ev, p_exposed=p_exp), 4),
        "computed_before_fitting": True, "sample": info,
    }
    print(json.dumps(res["power"], indent=2), flush=True)
    OUT.write_text(json.dumps(res, indent=2, default=str) + "\n")

    print("blue-sky point estimate ...", flush=True)
    res["blue_sky_point"] = point(blue)
    print("bridge: storm population on the state x day stratum ...", flush=True)
    res["bridge_storm_state_day"] = point(storm)
    OUT.write_text(json.dumps(res, indent=2, default=str) + "\n")
    for k in ("blue_sky_point", "bridge_storm_state_day"):
        p = res[k]
        print(f"{k}: " + (f"HR {p['hazard_ratio']} [{p['ci_low']}, {p['ci_high']}] n={p['n']:,}"
                          if p.get("fitted") else f"not fitted: {p.get('reason')}"), flush=True)

    if not args.quick:
        boot = bootstrap(blue, args.boots, args.workers)
        res["bootstrap_interval"] = boot
        if boot.get("ok"):
            res["reading"] = read_control(boot)
            print(f"\nbootstrap CI [{boot['ci_low']}, {boot['ci_high']}]\n{res['reading']}")

    res["seconds"] = round(time.time() - started, 1)
    OUT.write_text(json.dumps(res, indent=2, default=str) + "\n")
    print(f"results -> {OUT.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
