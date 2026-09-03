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
    Xs: np.ndarray, ts: np.ndarray, es: np.ndarray, beta: np.ndarray
) -> tuple[float, np.ndarray, np.ndarray]:
    """Log-likelihood, gradient and Hessian contribution of one stratum.

    Rows arrive sorted by descending time, so a cumulative sum from the top is
    the risk set: everyone still at risk when this row's time comes round.
    """
    n, p = Xs.shape
    eta = Xs @ beta
    np.clip(eta, -500, 500, out=eta)
    w = np.exp(eta)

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

            ll += Xs[ev] @ beta @ np.ones(1) if False else float(np.sum(Xs[ev] @ beta))
            grad += Xs[ev].sum(axis=0)

            frac = np.arange(d) / d
            for k in range(d):
                a = R_w - frac[k] * D_w
                b = R_wx - frac[k] * D_wx
                c = R_wxx - frac[k] * D_wxx
                if a <= 0:
                    continue
                ll -= np.log(a)
                m = b / a
                grad -= m
                hess -= c / a - np.outer(m, m)
        i = j + 1

    return ll, grad, hess


def stratified_cox(
    X: np.ndarray,
    time: np.ndarray,
    event: np.ndarray,
    strata: np.ndarray,
    max_iter: int = 40,
    tol: float = 1e-9,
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
    order = np.lexsort((-time, strata))
    Xo, to, eo, so = X[order], time[order], event[order], np.asarray(strata)[order]
    bounds = np.flatnonzero(np.r_[True, so[1:] != so[:-1], True])
    blocks = [
        (Xo[a:b], to[a:b], eo[a:b])
        for a, b in zip(bounds[:-1], bounds[1:])
        if eo[a:b].any()
    ]
    if not blocks:
        return np.full(p, np.nan)

    beta = np.zeros(p)

    def objective(b: np.ndarray):
        ll = 0.0
        g = np.zeros(p)
        h = np.zeros((p, p))
        for Xs, ts, es in blocks:
            l_, g_, h_ = _stratum_terms(Xs, ts, es, b)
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
