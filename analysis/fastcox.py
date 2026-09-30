"""A stratified Cox point estimator, fast enough to bootstrap.

lifelines is the right tool for the primary fit -- it gives diagnostics,
robust variances, the proportional hazards test. It is the wrong tool inside a
bootstrap loop, where none of that is wanted and the per-fit overhead is
2.2 seconds on 660 rows. A thousand resamples per replication becomes days.

This is the same estimator with the scaffolding removed: the stratified Cox
partial likelihood with **Efron's** correction for ties, maximised by
Newton-Raphson with the analytic gradient and Hessian. It returns the
coefficient vector and nothing else, because inside a bootstrap the resampling
distribution *is* the variance estimate.

Efron rather than Breslow is not a detail here. Restoration times land on a
15-minute grid, so ties are pervasive -- 22% of events share the first tick
after their peak. Breslow's approximation degrades as ties accumulate and
biases coefficients toward the null, which on this data would be a silent
attenuation of exactly the effect being estimated. Efron costs more arithmetic
and is correct under heavy ties.

Verified against lifelines in tests/test_fastcox.py on stratified data with
ties, before being used anywhere. The two agree to about 1e-5, and the residual
gap is lifelines stopping earlier rather than this being less accurate: at the
returned coefficients the partial-likelihood gradient is ~1e-12 here against
~8e-4 for lifelines. Where they differ, this one is nearer the maximum.

    from fastcox import stratified_cox
    beta = stratified_cox(X, time, event, strata)
"""

from __future__ import annotations

import numpy as np


def _stratum_terms(
    Xs: np.ndarray, ts: np.ndarray, es: np.ndarray, beta: np.ndarray,
    cw: np.ndarray | None = None,
) -> tuple[float, np.ndarray, np.ndarray]:
    """Log-likelihood, gradient and Hessian contribution of one stratum.

    Rows arrive sorted by descending time, so a cumulative sum from the top is
    the risk set: everyone still at risk when this row's time comes round.

    `cw` are case weights (Amendment 8). Weighted Efron as in R's coxph: each
    event contributes its weight to the numerator, and the d fractional
    denominator terms of a tied block are scaled by the block's mean event
    weight. With cw=None every weight is 1 and this is the unweighted fit.
    """
    n, p = Xs.shape
    if cw is None:
        cw = np.ones(n)
    eta = Xs @ beta
    np.clip(eta, -500, 500, out=eta)
    w = cw * np.exp(eta)

    # Risk-set accumulations, running down from the largest time.
    cum_w = np.cumsum(w)
    cum_wx = np.cumsum(w[:, None] * Xs, axis=0)
    # Outer products, accumulated: sum_j w_j x_j x_j'
    wx = w[:, None] * Xs
    cum_wxx = np.cumsum(wx[:, :, None] * Xs[:, None, :], axis=0)

    ll = 0.0
    grad = np.zeros(p)
    hess = np.zeros((p, p))

    # Distinct event times, handled as a block for Efron's correction.
    i = 0
    while i < n:
        j = i
        while j + 1 < n and ts[j + 1] == ts[i]:
            j += 1
        block = slice(i, j + 1)
        ev = np.flatnonzero(es[block]) + i
        d = ev.size
        if d:
            # Risk set is everything from the top of the array through this
            # block, because the array runs from largest time downward.
            R_w = cum_w[j]
            R_wx = cum_wx[j]
            R_wxx = cum_wxx[j]

            # Tied-event totals, subtracted fractionally by Efron.
            D_w = w[ev].sum()
            D_wx = (w[ev, None] * Xs[ev]).sum(axis=0)
            dwx = w[ev, None] * Xs[ev]
            D_wxx = np.einsum("ij,ik->jk", dwx, Xs[ev])

            ll += float(cw[ev] @ (Xs[ev] @ beta))
            grad += cw[ev] @ Xs[ev]
            wbar = cw[ev].mean()

            frac = np.arange(d) / d
            for k in range(d):
                a = R_w - frac[k] * D_w
                b = R_wx - frac[k] * D_wx
                c = R_wxx - frac[k] * D_wxx
                if a <= 0:
                    continue
                ll -= wbar * np.log(a)
                m = b / a
                grad -= wbar * m
                hess -= wbar * (c / a - np.outer(m, m))
        i = j + 1

    return ll, grad, hess


def _blocks(X, time, event, strata, weights, clusters=None) -> list:
    """Split into strata, each sorted by descending time; drop event-free ones."""
    n = len(time)
    weights = np.ones(n) if weights is None else np.asarray(weights, dtype=np.float64)
    clusters = np.zeros(n) if clusters is None else np.asarray(clusters)
    order = np.lexsort((-time, strata))
    so = np.asarray(strata)[order]
    Xo, to, eo, wo, co = X[order], time[order], event[order], weights[order], clusters[order]
    bounds = np.flatnonzero(np.r_[True, so[1:] != so[:-1], True])
    return [
        (Xo[a:b], to[a:b], eo[a:b], wo[a:b], co[a:b])
        for a, b in zip(bounds[:-1], bounds[1:])
        if eo[a:b].any()
    ]


def stratified_cox(
    X: np.ndarray,
    time: np.ndarray,
    event: np.ndarray,
    strata: np.ndarray,
    max_iter: int = 40,
    tol: float = 1e-9,
    weights: np.ndarray | None = None,
) -> np.ndarray:
    """Maximise the stratified Efron partial likelihood. Returns beta.

    Newton-Raphson with a step-halving guard: on badly conditioned resamples a
    full Newton step can overshoot into a worse likelihood, and a bootstrap
    that silently returns a diverged coefficient would poison the interval it
    is supposed to be estimating.
    """
    X = np.ascontiguousarray(X, dtype=np.float64)
    time = np.asarray(time, dtype=np.float64)
    event = np.asarray(event, dtype=np.int64)
    n, p = X.shape

    # Pre-split into strata, each sorted by descending time.
    blocks = _blocks(X, time, event, strata, weights)
    if not blocks:
        return np.full(p, np.nan)

    # A column constant within every stratum is absorbed by the strata: its
    # coefficient is not identified and the Hessian is singular along it, which
    # lets Newton wander and stall (Amendment 11). Fit without it and report 0.
    keep = np.flatnonzero([any(np.ptp(Xs[:, k]) > 0 for Xs, *_ in blocks) for k in range(p)])
    if len(keep) < p:
        full = np.zeros(p)
        full[keep] = stratified_cox(X[:, keep], time, event, strata, max_iter, tol, weights)
        return full

    beta = np.zeros(p)

    def objective(b: np.ndarray):
        ll = 0.0
        g = np.zeros(p)
        h = np.zeros((p, p))
        for Xs, ts, es, ws, _ in blocks:
            l_, g_, h_ = _stratum_terms(Xs, ts, es, b, ws)
            ll += l_
            g += g_
            h += h_
        return ll, g, h

    ll, grad, hess = objective(beta)
    for _ in range(max_iter):
        try:
            step = np.linalg.solve(hess, grad)
        except np.linalg.LinAlgError:
            step = np.linalg.lstsq(hess, grad, rcond=None)[0]
        # hess is negative definite at a maximum, so the Newton step is -H^-1 g
        step = -step
        alpha = 1.0
        for _ in range(20):
            cand = beta + alpha * step
            ll_c, grad_c, hess_c = objective(cand)
            if np.isfinite(ll_c) and ll_c >= ll - 1e-12:
                break
            alpha *= 0.5
        else:
            break
        moved = np.max(np.abs(cand - beta))
        beta, ll, grad, hess = cand, ll_c, grad_c, hess_c
        if moved < tol or np.max(np.abs(grad)) < 1e-8:
            break
    return beta


def _score_residuals(Xs, ts, es, beta, cw):
    """Efron score residuals for one stratum (R's coxscore, efron branch).

    Per subject: the event term x - mean, averaged over the d fractional
    means of its tied block, minus its share of every hazard increment it was
    at risk for. Tied deaths carry only (1 - k/d) of their own block's k-th
    increment, which is what distinguishes Efron from Breslow residuals.
    """
    n, p = Xs.shape
    r = np.exp(np.clip(Xs @ beta, -500, 500))
    w = cw * r
    cum_w = np.cumsum(w)
    cum_wx = np.cumsum(w[:, None] * Xs, axis=0)

    blocks = []
    i = 0
    while i < n:
        j = i
        while j + 1 < n and ts[j + 1] == ts[i]:
            j += 1
        blocks.append((i, j))
        i = j + 1

    resid = np.zeros((n, p))
    # Rows run from the largest time down, so walking the blocks in reverse
    # visits event times smallest first and h_tot accumulates everything below.
    h_tot, hm_tot = 0.0, np.zeros(p)
    for i, j in reversed(blocks):
        rows = slice(i, j + 1)
        # Increments from strictly earlier event times apply to the whole block.
        resid[rows] -= r[rows, None] * (Xs[rows] * h_tot - hm_tot)
        ev = np.flatnonzero(es[rows]) + i
        d = ev.size
        if not d:
            continue
        D_w = w[ev].sum()
        D_wx = (w[ev, None] * Xs[ev]).sum(axis=0)
        frac = np.arange(d) / d
        a = cum_w[j] - frac * D_w
        ms = (cum_wx[j][None, :] - frac[:, None] * D_wx[None, :]) / a[:, None]
        hs = cw[ev].mean() / a
        h_blk, hm_blk = hs.sum(), hs @ ms
        # Tied deaths: event term, and (1 - k/d) of this block's increments.
        wt = 1 - frac
        resid[ev] += Xs[ev] - ms.mean(axis=0)
        resid[ev] -= r[ev, None] * (Xs[ev] * (wt @ hs) - (wt * hs) @ ms)
        # Everyone else in this block is at risk for all of it.
        others = np.setdiff1d(np.arange(i, j + 1), ev)
        resid[others] -= r[others, None] * (Xs[others] * h_blk - hm_blk)
        h_tot += h_blk
        hm_tot = hm_tot + hm_blk
    return resid


def robust_covariance(
    X: np.ndarray, time: np.ndarray, event: np.ndarray, strata: np.ndarray,
    beta: np.ndarray, clusters: np.ndarray, weights: np.ndarray | None = None,
) -> np.ndarray:
    """Cluster-robust (Lin-Wei) sandwich: H^-1 (sum_g U_g U_g') H^-1.

    U_g sums weighted Efron score residuals over a cluster, so rows of one
    utility are allowed to be correlated -- the frailty the registration names
    and the reason the model-based interval under-covers.
    """
    X = np.ascontiguousarray(X, dtype=np.float64)
    time = np.asarray(time, dtype=np.float64)
    event = np.asarray(event, dtype=np.int64)
    p = X.shape[1]
    hess = np.zeros((p, p))
    U, C = [], []
    for Xs, ts, es, ws, cs in _blocks(X, time, event, strata, weights, clusters):
        hess += _stratum_terms(Xs, ts, es, beta, ws)[2]
        U.append(ws[:, None] * _score_residuals(Xs, ts, es, beta, ws))
        C.append(cs)
    U, C = np.vstack(U), np.concatenate(C)
    _, g = np.unique(C, return_inverse=True)
    Ug = np.zeros((g.max() + 1, p))
    np.add.at(Ug, g, U)
    inv = np.linalg.inv(-hess)
    return inv @ (Ug.T @ Ug) @ inv
