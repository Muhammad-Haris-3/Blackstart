"""Amendment 8, rule 1: a variant at or below HR 0.90 is decided by its own bootstrap.

For each variant listed in robustness_weighted_results.json's needs_bootstrap:
rebuild its registered analytic sample, confirm the weighted fit actually
converged (gradient at the returned coefficients), then run the registered
1,000-resample cluster bootstrap over utilities and apply section 6.

    python analysis/robustness_bootstrap.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import duckdb
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import robustness  # noqa: E402
from attach_severity import derive, load_severity  # noqa: E402
from fastcox import _blocks, _stratum_terms, stratified_cox  # noqa: E402
from negative_control_model import bootstrap  # noqa: E402
from run_model import DB  # noqa: E402

HERE = Path(__file__).resolve().parent
IN = HERE / "robustness_weighted_results.json"
OUT = HERE / "robustness_bootstrap_results.json"


def gradient_norm(m, cols) -> float:
    """Max |score| at the weighted fit: ~0 means it converged, not stalled."""
    args = (m[cols].to_numpy(float), m["restore_h"].to_numpy(float),
            m["event_observed"].to_numpy(np.int64), m["episode_id"].to_numpy())
    w = m["ipw_trimmed"].to_numpy(float)
    beta = stratified_cox(*args, weights=w)
    g = np.zeros(len(cols))
    for Xs, ts, es, ws, _ in _blocks(*args, w):
        g += _stratum_terms(Xs, ts, es, beta, ws)[1]
    return float(np.exp(beta[cols.index("is_q1")])), float(np.max(np.abs(g)))


def main() -> int:
    tags = json.loads(IN.read_text())["summary"]["needs_bootstrap"]
    wanted = {v["family"] + "/" + v["key"]: v for v in robustness.variants(None)}
    sev, avail = load_severity()
    sev = derive(sev, avail)

    out = {"run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "variants": []}
    con = duckdb.connect(str(DB))
    try:
        for tag in tags:
            print(f"{tag}: building sample ...", flush=True)
            _, _, m, info = robustness.variant_sample(con, wanted[tag], sev)
            cols = [c for c in m.columns if c not in robustness.NON_COVARIATES]
            hr, gmax = gradient_norm(m, cols)
            print(f"  weighted HR {hr:.4f}, max |gradient| {gmax:.2e}", flush=True)

            draws = HERE / f"robustness_bootstrap_{tag.replace('/', '_')}.jsonl"
            boot = bootstrap(m, 1000, max(1, (os.cpu_count() or 2) - 2), draws)
            excl = boot.get("ok") and (boot["ci_high"] < 1.0 or boot["ci_low"] > 1.0)
            positive = bool(hr <= 0.90 and excl)
            row = {"variant": tag, "n": int(len(m)), "sample": info,
                   "weighted_hazard_ratio": round(hr, 4), "max_abs_gradient": gmax,
                   "bootstrap_interval": boot, "meets_positive_rule": positive}
            out["variants"].append(row)
            print(f"  bootstrap [{boot.get('ci_low')}, {boot.get('ci_high')}]  "
                  f"positive rule met: {positive}", flush=True)
            OUT.write_text(json.dumps(out, indent=2, default=str) + "\n")
    finally:
        robustness.cleanup(con)
        con.close()

    out["clause_satisfied_in_letter"] = not any(r["meets_positive_rule"] for r in out["variants"])
    OUT.write_text(json.dumps(out, indent=2, default=str) + "\n")
    print(f"clause satisfied in letter: {out['clause_satisfied_in_letter']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
