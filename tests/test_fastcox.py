"""fastcox must agree with lifelines before it is allowed inside a bootstrap.

A fast wrong estimator is worse than a slow right one, because it produces a
plausible number quickly and at scale. These tests are the gate.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pytest

warnings.filterwarnings("ignore")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))

from fastcox import _stratum_terms, stratified_cox  # noqa: E402


def _gradient(X, t, e, s, beta):
    order = np.lexsort((-t, s))
    Xo, to, eo, so = X[order], t[order], e[order], np.asarray(s)[order]
    b = np.flatnonzero(np.r_[True, so[1:] != so[:-1], True])
    g = np.zeros(X.shape[1])
    for i, j in zip(b[:-1], b[1:]):
        if eo[i:j].any():
            g += _stratum_terms(Xo[i:j], to[i:j], eo[i:j], beta)[1]
    return g


def _panel(seed=0, n=400, strata=40, tie_grid=0.25):
    """Stratified survival data with heavy ties, like the real outcome."""
    rng = np.random.default_rng(seed)
    s = rng.integers(0, strata, n)
    X = np.column_stack([rng.integers(0, 2, n).astype(float), rng.normal(size=n)])
    base = np.exp(rng.normal(0, 0.4, strata))[s]
    lp = -0.35 * X[:, 0] + 0.5 * X[:, 1]
    t = rng.exponential(1.5 / (base * np.exp(lp)))
    t = np.ceil(t / tie_grid) * tie_grid          # the 15-minute grid
    e = (rng.uniform(size=n) > 0.05).astype(int)
    return X, t, e, s


def _lifelines_beta(X, t, e, s):
    import pandas as pd
    from lifelines import CoxPHFitter

    df = pd.DataFrame({"x0": X[:, 0], "x1": X[:, 1], "T": t, "E": e, "strat": s})
    keep = df.groupby("strat")["x0"].transform("nunique") > 1
    df = df[keep]
    cph = CoxPHFitter().fit(df, duration_col="T", event_col="E", strata=["strat"])
    return cph.params_[["x0", "x1"]].to_numpy(), df


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_matches_lifelines_on_tied_stratified_data(seed):
    X, t, e, s = _panel(seed=seed)
    ref, df = _lifelines_beta(X, t, e, s)
    got = stratified_cox(
        df[["x0", "x1"]].to_numpy(float),
        df["T"].to_numpy(),
        df["E"].to_numpy(),
        df["strat"].to_numpy(),
    )
    assert np.max(np.abs(ref - got)) < 1e-4, f"lifelines {ref} vs fastcox {got}"


def test_is_at_the_likelihood_maximum():
    """Tighter than agreement: the gradient must actually vanish.

    This is what licenses the claim that where fastcox and lifelines differ,
    fastcox is the one nearer the optimum.
    """
    X, t, e, s = _panel(seed=3)
    ref, df = _lifelines_beta(X, t, e, s)
    Xd = df[["x0", "x1"]].to_numpy(float)
    td, ed, sd = df["T"].to_numpy(), df["E"].to_numpy(), df["strat"].to_numpy()
    got = stratified_cox(Xd, td, ed, sd)

    g_fast = np.max(np.abs(_gradient(Xd, td, ed, sd, got)))
    g_ll = np.max(np.abs(_gradient(Xd, td, ed, sd, ref)))
    assert g_fast < 1e-6, f"fastcox gradient {g_fast:.2e} -- not converged"
    assert g_fast < g_ll, "fastcox should be at least as close to the maximum"


def test_efron_not_breslow_under_heavy_ties():
    """With ties everywhere, Breslow and Efron diverge; we must match Efron.

    lifelines uses Efron. If this implementation had silently used Breslow the
    coefficients would be attenuated toward the null -- on a 15-minute grid
    where 22% of events share a tick, that is a systematic bias in exactly the
    quantity being estimated.
    """
    X, t, e, s = _panel(seed=4, n=500, strata=25, tie_grid=1.0)  # very heavy ties
    ref, df = _lifelines_beta(X, t, e, s)
    got = stratified_cox(
        df[["x0", "x1"]].to_numpy(float),
        df["T"].to_numpy(),
        df["E"].to_numpy(),
        df["strat"].to_numpy(),
    )
    assert np.max(np.abs(ref - got)) < 1e-4


def test_strata_with_no_events_are_ignored_not_fatal():
    X, t, e, s = _panel(seed=5, n=300, strata=30)
    e[s == 0] = 0                      # one stratum contributes no events
    beta = stratified_cox(X, t, e, s)
    assert np.all(np.isfinite(beta))


def test_single_stratum_reduces_to_ordinary_cox():
    X, t, e, s = _panel(seed=6, n=250, strata=1)
    ref, df = _lifelines_beta(X, t, e, np.zeros_like(s))
    got = stratified_cox(
        df[["x0", "x1"]].to_numpy(float),
        df["T"].to_numpy(),
        df["E"].to_numpy(),
        df["strat"].to_numpy(),
    )
    assert np.max(np.abs(ref - got)) < 1e-4


def test_duplicated_rows_do_not_break_the_fit():
    """The bootstrap resamples with replacement, so exact duplicates are normal."""
    X, t, e, s = _panel(seed=7, n=200, strata=20)
    X2 = np.vstack([X, X])
    t2, e2, s2 = np.r_[t, t], np.r_[e, e], np.r_[s, s]
    beta = stratified_cox(X2, t2, e2, s2)
    assert np.all(np.isfinite(beta))
    g = np.max(np.abs(_gradient(X2, t2, e2, s2, beta)))
    assert g < 1e-6


def test_returns_nan_rather_than_garbage_when_unfittable():
    X = np.zeros((10, 2))
    t = np.ones(10)
    e = np.zeros(10, dtype=int)        # no events at all
    s = np.zeros(10, dtype=int)
    beta = stratified_cox(X, t, e, s)
    assert np.all(np.isnan(beta))


def _weighted_lifelines(X, t, e, s, w, c):
    import pandas as pd
    from lifelines import CoxPHFitter

    df = pd.DataFrame({"x0": X[:, 0], "x1": X[:, 1], "T": t, "E": e,
                       "strat": s, "w": w, "c": c})
    cph = CoxPHFitter().fit(df, "T", "E", strata=["strat"], weights_col="w",
                            cluster_col="c", robust=True)
    return cph.params_.to_numpy(), cph.standard_errors_.to_numpy()


def test_weighted_point_matches_lifelines_on_ties():
    """Amendment 8: case weights, on the tied grid the real outcome has."""
    X, t, e, s = _panel(seed=3, n=600)
    rng = np.random.default_rng(3)
    w, c = rng.uniform(0.5, 2.0, len(t)), rng.integers(0, 30, len(t))
    ref, _ = _weighted_lifelines(X, t, e, s, w, c)
    assert np.allclose(stratified_cox(X, t, e, s, weights=w), ref, atol=1e-5)


def test_sandwich_matches_lifelines_without_ties():
    """Amendment 9: identical without ties. With ties the residual conventions
    differ (Efron here, not in lifelines), so the sandwich is not used there."""
    from fastcox import robust_covariance

    X, t, e, s = _panel(seed=4, n=600, tie_grid=1e-9)
    rng = np.random.default_rng(4)
    t = t + rng.uniform(0, 1e-3, len(t))
    w, c = rng.uniform(0.5, 2.0, len(t)), rng.integers(0, 30, len(t))
    ref_b, ref_se = _weighted_lifelines(X, t, e, s, w, c)
    b = stratified_cox(X, t, e, s, weights=w)
    se = np.sqrt(np.diag(robust_covariance(X, t, e, s, b, c, weights=w)))
    assert np.allclose(se, ref_se, rtol=1e-4)


def test_a_column_the_strata_absorb_is_dropped_not_chased():
    """Amendment 11: a covariate constant within every stratum is not
    identified. The income coefficient must not depend on it being there."""
    X, t, e, s = _panel(seed=5, n=600)
    absorbed = (np.asarray(s) % 2).astype(float)  # constant within each stratum
    with_it = stratified_cox(np.column_stack([X, absorbed]), t, e, s)
    without = stratified_cox(X, t, e, s)
    assert with_it[2] == 0.0
    assert np.allclose(with_it[:2], without, atol=1e-8)
