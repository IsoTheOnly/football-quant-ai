"""Modèles de probabilités 1N2 évalués en walk-forward mensuel (réentraînement au début de chaque mois, uniquement sur
les matchs terminés avant). Développement : 2023-24 et 2024-25. Le test 2025-26 n'est calculé qu'après le gel."""
from __future__ import annotations
import json, warnings
import numpy as np
import pandas as pd
from scipy.stats import poisson
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler, SplineTransformer
from sklearn.ensemble import RandomForestClassifier
from .data import col
from .probs import devig, logloss, brier, calib_slope_intercept, reliability, block_boot_mean, holm
from .features import FAMILIES

warnings.filterwarnings("ignore")
SPORT = ["elo", "forme", "buts", "domext", "tirs", "efficacite", "repos", "calendrier", "promu"]
MARKET = ["marge", "dispersion", "ecart_consensus", "ecart_bourse", "buts_marche", "favori_outsider"]
CONTEXT = ["contexte"]


def _mkt_logits(f):
    p = f[["pm_h", "pm_d", "pm_a"]].to_numpy()
    return np.c_[np.log(p[:, 0] / p[:, 1]), np.log(p[:, 2] / p[:, 1])]


def dc_probs(lh, la, rho=0.0, l3=0.0, G=10):
    """Dixon-Coles (rho) ou Poisson bivarié (l3, covariance) → probabilités 1N2."""
    out = np.full((len(lh), 3), np.nan)
    g = np.arange(G + 1)
    for n, (a, b, r) in enumerate(zip(lh, la, rho if np.ndim(rho) else np.full(len(lh), rho))):
        if not (np.isfinite(a) and np.isfinite(b)):
            continue
        if l3 > 0:
            a1, b1 = max(a - l3, 0.05), max(b - l3, 0.05)
            M = np.zeros((G + 1, G + 1))
            for k in range(G + 1):
                M[k:, k:] += poisson.pmf(k, l3) * np.outer(poisson.pmf(g[: G + 1 - k], a1), poisson.pmf(g[: G + 1 - k], b1))
        else:
            M = np.outer(poisson.pmf(g, a), poisson.pmf(g, b))
            if r:
                M[0, 0] *= 1 - a * b * r; M[0, 1] *= 1 + a * r; M[1, 0] *= 1 + b * r; M[1, 1] *= 1 - r
        M /= M.sum()
        out[n] = [np.tril(M, -1).sum(), np.trace(M), np.triu(M, 1).sum()]
    return out


def walk_forward(m, f, make_X, fit_pred, months, min_train=1500):
    """make_X(f, idx) → matrice ; fit_pred(Xtr, ytr, Xte, base_tr, base_te) → probas (n,3)."""
    pred = np.full((len(m), 3), np.nan)
    y = m.res.to_numpy().astype(int)
    for mo in months:
        start = pd.Timestamp(mo + "-01", tz="UTC"); end = start + pd.offsets.MonthBegin(1)
        te = np.where((m.ko >= start) & (m.ko < end) & (m.role != "init"))[0]
        tr = np.where(m.ko < start - pd.Timedelta(hours=2))[0]
        if len(te) == 0 or len(tr) < min_train:
            continue
        Xtr, Xte = make_X(f, tr), make_X(f, te)
        pred[te] = fit_pred(Xtr, y[tr], Xte, tr, te)
    return pred


def months_between(a, b):
    return [p.strftime("%Y-%m") for p in pd.period_range(a, b, freq="M")]


def impute_scale(Xtr, Xte):
    med = np.nanmedian(Xtr, 0)
    med = np.where(np.isfinite(med), med, 0)
    Xtr = np.where(np.isfinite(Xtr), Xtr, med); Xte = np.where(np.isfinite(Xte), Xte, med)
    sc = StandardScaler().fit(Xtr)
    return sc.transform(Xtr), sc.transform(Xte)


def logit_fit(C=1.0):
    def fp(Xtr, ytr, Xte, tr, te):
        A, B = impute_scale(Xtr, Xte)
        return LogisticRegression(C=C, max_iter=2000).fit(A, ytr).predict_proba(B)
    return fp


def feats(cols, with_market=True):
    def mk(f, idx):
        X = f.iloc[idx][cols].to_numpy(float) if cols else np.zeros((len(idx), 0))
        return np.c_[_mkt_logits(f.iloc[idx]), X] if with_market else X
    return mk


def gbm_fit(kind="lgb", init_market=True):
    def fp(Xtr, ytr, Xte, tr, te):
        if kind == "lgb":
            import lightgbm as lgb
            base_tr = np.log(np.clip(np.c_[np.exp(Xtr[:, 0]), np.ones(len(Xtr)), np.exp(Xtr[:, 1])], 1e-9, None))
            base_te = np.log(np.clip(np.c_[np.exp(Xte[:, 0]), np.ones(len(Xte)), np.exp(Xte[:, 1])], 1e-9, None))
            params = dict(objective="multiclass", num_class=3, learning_rate=0.03, num_leaves=7, min_data_in_leaf=200, feature_fraction=0.7,
                          bagging_fraction=0.8, bagging_freq=1, lambda_l2=10.0, verbose=-1, seed=7, num_threads=2)
            if init_market:
                ds = lgb.Dataset(Xtr[:, 2:], ytr, init_score=base_tr.T.ravel() if False else base_tr.ravel(order="F"))
                bst = lgb.train(params, ds, num_boost_round=150)
                raw = bst.predict(Xte[:, 2:], raw_score=True) + base_te
            else:
                bst = lgb.train(params, lgb.Dataset(Xtr, ytr), num_boost_round=300)
                raw = bst.predict(Xte, raw_score=True)
            e = np.exp(raw - raw.max(1, keepdims=True)); return e / e.sum(1, keepdims=True)
        if kind == "xgb":
            import xgboost as xgb
            A, B = Xtr, Xte
            mdl = xgb.XGBClassifier(n_estimators=250, max_depth=3, learning_rate=0.03, subsample=0.8, colsample_bytree=0.7, reg_lambda=10, min_child_weight=50, n_jobs=2, random_state=7)
            return mdl.fit(np.nan_to_num(A, nan=-999), ytr).predict_proba(np.nan_to_num(B, nan=-999))
        if kind == "rf":
            A, B = impute_scale(Xtr, Xte)
            return RandomForestClassifier(n_estimators=300, min_samples_leaf=100, max_features=0.5, n_jobs=2, random_state=7).fit(A, ytr).predict_proba(B)
    return fp


def gam_fit(Xtr, ytr, Xte, tr, te):
    A, B = impute_scale(Xtr, Xte)
    sp = SplineTransformer(n_knots=5, degree=3).fit(A)
    return LogisticRegression(C=0.3, max_iter=3000).fit(sp.transform(A), ytr).predict_proba(sp.transform(B))


def evaluate(name, p, y, weeks, ref, seasons, comps):
    ok = np.all(np.isfinite(p), 1) & np.all(np.isfinite(ref), 1)
    ll, llr = logloss(p[ok], y[ok]), logloss(ref[ok], y[ok])
    d = ll - llr
    mu, lo, hi, pv = block_boot_mean(d, weeks[ok], reps=2000, seed=1)
    slope, icpt = calib_slope_intercept(p[ok], y[ok])
    _, ece = reliability(p[ok], y[ok])
    r = {"modele": name, "n": int(ok.sum()), "logloss": round(float(ll.mean()), 5), "brier": round(float(brier(p[ok], y[ok]).mean()), 5),
         "ecart_marche": round(mu, 5), "ic95": [round(lo, 5), round(hi, 5)], "p_amelioration": round(1 - pv if mu > 0 else pv, 4) if False else None,
         "pente_calibration": round(slope, 3), "intercept_calibration": round(icpt, 3), "ece": round(float(ece), 4),
         "par_saison": {s: round(float(d[seasons[ok] == s].mean()), 5) for s in np.unique(seasons[ok])},
         "par_championnat": {c: round(float(d[comps[ok] == c].mean()), 5) for c in np.unique(comps[ok])}}
    # p unilatérale « le modèle fait mieux que le marché » (bootstrap en blocs hebdomadaires)
    rng = np.random.default_rng(3); u = np.unique(weeks[ok]); g = {w: d[weeks[ok] == w] for w in u}
    sums = np.array([g[w].sum() for w in u]); cnt = np.array([len(g[w]) for w in u])
    bs = [(sums[k].sum() / cnt[k].sum()) for k in (rng.integers(0, len(u), len(u)) for _ in range(2000))]
    r["p_amelioration"] = round(float(np.mean(np.array(bs) >= 0)), 4)  # proportion de rééchantillons où le modèle ne fait pas mieux
    return r


def run(m, f, mr_rows=None, test=False, frozen=None):
    y = m.res.to_numpy().astype(int)
    weeks = m.ko.dt.strftime("%G-%V").to_numpy(); seasons = m.season.to_numpy(); comps = m.comp.to_numpy()
    months = months_between("2025-08", "2026-05") if test else months_between("2023-08", "2025-05")
    sel = (m.role == ("test" if test else "dev")).to_numpy()
    P = {}
    # 6.1 références de marché et retrait de marge
    for b, lab in [("PS", "Pinnacle"), ("B365", "Bet365"), ("Avg", "Moyenne du marché")]:
        o = np.c_[[col(m, b, "pre", i) for i in range(3)]].T
        for meth in ["raw", "prop", "add", "power", "shin"]:
            p = devig(o, meth)
            if meth == "raw":
                p = p / 1.0  # probabilités brutes (somme > 1) : log loss calculé tel quel
            P[f"{lab} · {meth}"] = p
    books = [b for b in ["B365", "BW", "WH", "PS", "VC", "IW", "BFD", "BMGM", "BV", "CL", "LB", "1XB"] if f"o_{b}_pre_0" in m]
    stack = np.stack([devig(np.c_[[col(m, b, "pre", i) for i in range(3)]].T) for b in books])
    with np.errstate(all="ignore"):
        cm = np.nanmean(stack, 0); cmed = np.nanmedian(stack, 0)
        marg = np.stack([(1 / np.c_[[col(m, b, "pre", i) for i in range(3)]].T).sum(1) for b in books])
        w = 1 / np.clip(marg - 1, 0.005, None) ** 2; w = np.where(np.isfinite(stack[:, :, 0]), w, 0)
        cw = np.nansum(stack * w[:, :, None], 0) / w.sum(0)[:, None]
    P["Consensus moyen"] = cm / cm.sum(1, keepdims=True); P["Consensus médian robuste"] = cmed / np.nansum(cmed, 1, keepdims=True); P["Consensus pondéré (1/marge²)"] = cw
    bfe = np.c_[[col(m, "BFE", "pre", i) for i in range(3)]].T
    P["Betfair (commission 5 %) · prop"] = devig(1 + (bfe - 1) * 0.95, "prop"); P["Betfair brut · prop"] = devig(bfe, "prop")
    ref = P["Pinnacle · prop"]
    ref = np.where(np.isfinite(ref), ref, P["Moyenne du marché · prop"])
    # 6.2 modèles sportifs
    if mr_rows is not None:
        key = m.comp + "|" + m.date + "|" + m.home + "|" + m.away
        mr = mr_rows.drop_duplicates("key").set_index("key")
        j = mr.reindex(key)
        lh, la, rho = j.lh0.to_numpy(float), j.la0.to_numpy(float), j.rho.fillna(0).to_numpy(float)
        P["Poisson indépendant (forces dynamiques)"] = dc_probs(lh, la, 0.0)
        P["Dixon-Coles (forces dynamiques)"] = dc_probs(lh, la, rho)
        P["Poisson bivarié (λ3 = 0,1)"] = dc_probs(lh, la, 0.0, l3=0.1)
        P["Ratings dérivés des cotes passées"] = dc_probs(j.lh.to_numpy(float), j.la.to_numpy(float), rho)
    S = [c for fam in SPORT for c in FAMILIES[fam]]
    ALL = [c for fam in SPORT + MARKET + CONTEXT for c in FAMILIES[fam]]
    wf = lambda mk, fp: walk_forward(m, f, mk, fp, months)
    P["Elo (régression logistique sur l'écart)"] = wf(feats(["elo_diff"], False), logit_fit(1.0))
    P["Régression multinomiale (variables sportives)"] = wf(feats(S, False), logit_fit(1.0))
    P["Régression régularisée L2 forte (sportives)"] = wf(feats(S, False), logit_fit(0.05))
    P["GAM (splines, sportives)"] = wf(feats(S, False), gam_fit)
    P["LightGBM (sportives)"] = wf(feats(S, False), gbm_fit("lgb", init_market=False))
    # 6.4 hybrides : le marché comme point de départ
    P["Marché recalibré (logistique sur logits du marché)"] = wf(feats([], True), logit_fit(1.0))
    P["Hybride : marché + sportives (logistique)"] = wf(feats(S, True), logit_fit(0.3))
    P["Hybride : marché + toutes variables (logistique)"] = wf(feats(ALL, True), logit_fit(0.3))
    P["Hybride hiérarchique : marché × championnat"] = wf(feats(FAMILIES["contexte"][3:], True), logit_fit(0.3))
    P["Hybride LightGBM résiduel (toutes variables)"] = wf(feats(ALL, True), gbm_fit("lgb", init_market=True))
    P["XGBoost (marché + toutes variables)"] = wf(feats(ALL, True), gbm_fit("xgb"))
    P["Forêt aléatoire (marché + toutes variables)"] = wf(feats(ALL, True), gbm_fit("rf"))
    st = (P["Hybride LightGBM résiduel (toutes variables)"] + P["Hybride : marché + toutes variables (logistique)"] + ref) / 3
    P["Ensemble (moyenne marché + 2 hybrides)"] = st
    res = [evaluate(k, v[sel], y[sel], weeks[sel], ref[sel], seasons[sel], comps[sel]) for k, v in P.items()]
    # 7.4 registre des variables : apport au-delà du marché (logistique marché + famille), ablation, redondance
    fam_res = {}
    base = wf(feats([], True), logit_fit(1.0))
    full = P["Hybride : marché + toutes variables (logistique)"]
    for fam in SPORT + MARKET + CONTEXT:
        cols = FAMILIES[fam]
        p_add = wf(feats(cols, True), logit_fit(0.3))
        p_abl = wf(feats([c for c in ALL if c not in cols], True), logit_fit(0.3))
        ok = sel & np.all(np.isfinite(p_add), 1) & np.all(np.isfinite(base), 1)
        e_add = evaluate(fam, p_add[ok], y[ok], weeks[ok], base[ok], seasons[ok], comps[ok])
        okb = sel & np.all(np.isfinite(p_abl), 1) & np.all(np.isfinite(full), 1)
        e_abl = evaluate(fam, full[okb], y[okb], weeks[okb], p_abl[okb], seasons[okb], comps[okb])
        X = f[cols].to_numpy(float); L = _mkt_logits(f)
        okr = sel & np.all(np.isfinite(X), 1) & np.all(np.isfinite(L), 1)
        r2 = None
        if okr.sum() > 100:
            from sklearn.linear_model import LinearRegression
            r2 = float(np.mean([LinearRegression().fit(L[okr], X[okr, j]).score(L[okr], X[okr, j]) for j in range(X.shape[1])]))
        cover = float(np.mean(np.all(np.isfinite(f.loc[sel, cols].to_numpy(float)), 1)))
        fam_res[fam] = {"variables": cols, "apport_au_dela_du_marche": e_add["ecart_marche"], "ic95": e_add["ic95"], "p": e_add["p_amelioration"],
                        "par_saison": e_add["par_saison"], "par_championnat": e_add["par_championnat"],
                        "ablation_perte_si_retiree": e_abl["ecart_marche"], "ablation_ic95": e_abl["ic95"],
                        "redondance_R2_avec_marche": None if r2 is None else round(r2, 3), "couverture": round(cover, 3)}
    H = holm({k: v["p"] for k, v in fam_res.items()})
    for k in fam_res:
        fam_res[k]["holm"] = H[k]
        fam_res[k]["decision"] = "conservée" if H[k]["rejet"] and fam_res[k]["apport_au_dela_du_marche"] < 0 else "rejetée"
    return {"periode": "test 2025-26" if test else "développement 2023-24 + 2024-25 (prévisions hors échantillon, réentraînement mensuel)",
            "reference": "Pinnacle avant-match, normalisation proportionnelle (repli : moyenne du marché)", "modeles": res, "variables": fam_res,
            "nb_configurations": len(P) + 2 * len(fam_res)}, P, ref
