"""Retrait de marge, références de marché et mesures de qualité des probabilités."""
from __future__ import annotations
import numpy as np
from scipy.optimize import brentq

EPS = 1e-12


def implied(o):
    return 1.0 / np.asarray(o, float)


def devig(o, method="prop"):
    """o : tableau (n, k) de cotes. Retourne des probabilités (n, k) sommant à 1 (NaN si cote manquante)."""
    o = np.asarray(o, float)
    out = np.full_like(o, np.nan)
    ok = np.all(np.isfinite(o) & (o > 1), axis=1)
    q = 1.0 / o[ok]
    s = q.sum(1, keepdims=True)
    if method == "raw":
        out[ok] = q
    elif method == "prop":
        out[ok] = q / s
    elif method == "add":
        p = q - (s - 1) / q.shape[1]
        p = np.clip(p, 1e-4, None)
        out[ok] = p / p.sum(1, keepdims=True)
    elif method == "power":
        res = []
        for row in q:
            f = lambda k: np.sum(row ** k) - 1
            try:
                k = brentq(f, 0.5, 3.0)
            except ValueError:
                k = 1.0
            res.append(row ** k)
        out[ok] = np.array(res)
    elif method == "shin":
        res = []
        for row in q:
            S = row.sum()
            def pz(z):
                return (np.sqrt(z * z + 4 * (1 - z) * row * row / S) - z) / (2 * (1 - z))
            try:
                z = brentq(lambda z: pz(z).sum() - 1, 0.0, 0.4)
            except ValueError:
                z = 0.0
            p = pz(z)
            res.append(p / p.sum())
        out[ok] = np.array(res)
    else:
        raise ValueError(method)
    return out


def betfair_adj(o, commission=0.05):
    """Cotes de la bourse Betfair nettes de commission (cote effective pour un parieur)."""
    o = np.asarray(o, float)
    return 1 + (o - 1) * (1 - commission)


def logloss(p, y):
    p = np.asarray(p, float)
    return -np.log(np.clip(p[np.arange(len(y)), y], EPS, 1))


def brier(p, y):
    p = np.asarray(p, float)
    Y = np.zeros_like(p)
    Y[np.arange(len(y)), y] = 1
    return ((p - Y) ** 2).sum(1)


def calib_slope_intercept(p, y):
    """Régression logistique de l'issue sur le logit de la probabilité annoncée (toutes issues empilées)."""
    from sklearn.linear_model import LogisticRegression
    P = np.clip(np.asarray(p).ravel(), 1e-6, 1 - 1e-6)
    Y = np.zeros_like(np.asarray(p))
    Y[np.arange(len(y)), y] = 1
    x = np.log(P / (1 - P)).reshape(-1, 1)
    lr = LogisticRegression(C=1e6, max_iter=1000).fit(x, Y.ravel())
    return float(lr.coef_[0, 0]), float(lr.intercept_[0])


def reliability(p, y, bins=10):
    P = np.asarray(p).ravel()
    Y = np.zeros_like(np.asarray(p))
    Y[np.arange(len(y)), y] = 1
    Y = Y.ravel()
    idx = np.minimum((P * bins).astype(int), bins - 1)
    out = []
    for b in range(bins):
        s = idx == b
        if s.sum():
            out.append((b / bins, (b + 1) / bins, int(s.sum()), float(P[s].mean()), float(Y[s].mean())))
    ece = sum(n * abs(a - f) for _, _, n, a, f in out) / max(1, len(P))
    return out, ece


def block_boot_mean(x, blocks, reps=2000, seed=0):
    """IC à 95 % de la moyenne par bootstrap en blocs (blocks : étiquette de bloc par observation, ex. semaine)."""
    x = np.asarray(x, float)
    rng = np.random.default_rng(seed)
    labs = np.asarray(blocks)
    u = np.unique(labs)
    groups = [x[labs == g] for g in u]
    sums = np.array([g.sum() for g in groups]); cnts = np.array([len(g) for g in groups])
    ms = []
    for _ in range(reps):
        k = rng.integers(0, len(u), len(u))
        ms.append(sums[k].sum() / cnts[k].sum())
    ms = np.sort(ms)
    pval = float(np.mean(np.array(ms) >= 0)) if x.mean() < 0 else float(np.mean(np.array(ms) <= 0))
    return float(np.mean(x)), float(ms[int(0.025 * reps)]), float(ms[int(0.975 * reps)]), pval


def holm(pvals: dict, alpha=0.05):
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(items); out = {}; stop = False
    for i, (k, p) in enumerate(items):
        thr = alpha / (m - i)
        rej = (not stop) and p <= thr
        if not rej:
            stop = True
        out[k] = {"p": p, "seuil_holm": thr, "rejet": rej}
    return out
