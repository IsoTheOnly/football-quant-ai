"""Audit des données (section 3) : couverture, cotes par bookmaker et marché, manquants, doublons, noms, heures,
anomalie Pinnacle après le 23/07/2025, références de marché."""
from __future__ import annotations
import json
import numpy as np
import pandas as pd
from .data import BOOKS_1X2, col
from .probs import devig

PIN_CUT = pd.Timestamp("2025-07-23", tz="UTC")


def has(m, b, k, kind="o", n=3):
    return np.all([col(m, b, k, i, kind).notna() for i in range(n)], axis=0)


def run(m: pd.DataFrame) -> dict:
    a = {}
    a["matchs"] = {f"{s}": int((m.season == s).sum()) for s in sorted(m.season.unique())}
    a["matchs_par_championnat_saison"] = m.groupby(["season", "comp"]).size().unstack().fillna(0).astype(int).to_dict()
    a["resultat_manquant"] = int(m.res.isna().sum())
    a["heure_manquante"] = int(m.time_missing.sum())
    a["doublons"] = int(m.duplicated(["comp", "season", "home", "away"]).sum())
    a["incoherences_score_resultat"] = int(((m.fthg > m.ftag) & (m.res != 0) | (m.fthg == m.ftag) & (m.res != 1) | (m.fthg < m.ftag) & (m.res != 2)).sum())
    # changements de noms : équipes apparaissant dans une seule saison de la plage (promotions/relégations ou renommages)
    teams = m.groupby("comp").apply(lambda g: {s: set(g[g.season == s].home) for s in sorted(g.season.unique())}, include_groups=False)
    a["equipes_par_saison"] = {c: {s: len(v) for s, v in d.items()} for c, d in teams.items()}
    a["nombre_equipes_distinctes"] = int(pd.concat([m.home, m.away]).nunique())
    # disponibilité des cotes par bookmaker, marché et saison
    cov = {}
    for b in BOOKS_1X2 + ["Max", "Avg"]:
        for k in ["pre", "cl"]:
            v = has(m, b, k)
            if v.any():
                cov[f"1N2 {b} {k}"] = {s: round(float(v[m.season == s].mean()), 3) for s in sorted(m.season.unique())}
    for b in ["B365", "PS", "Max", "Avg", "BFE"]:
        for k in ["pre", "cl"]:
            v = has(m, b, k, "ou", 2)
            if v.any():
                cov[f"+/-2,5 {b} {k}"] = {s: round(float(v[m.season == s].mean()), 3) for s in sorted(m.season.unique())}
    a["couverture_cotes"] = cov
    a["marches_sans_cotes_reelles"] = ["les deux équipes marquent (BTTS)", "double chance"]
    # anomalie Pinnacle
    t = m[m.season == "2526"]
    before, after = t[t.ko < PIN_CUT], t[t.ko >= PIN_CUT]
    ps_pre, ps_cl = has(t, "PS", "pre"), has(t, "PS", "cl")
    monthly = t.assign(m=t.ko.dt.strftime("%Y-%m"), pre=ps_pre, cl=ps_cl).groupby("m")[["pre", "cl"]].mean().round(3)
    # obsolescence : écart entre Pinnacle et la moyenne du marché à la clôture, avant / après la coupure (2024-25 comme témoin)
    def gap(df):
        p = devig(np.c_[[col(df, "PS", "cl", i) for i in range(3)]].T)
        q = devig(np.c_[[col(df, "Avg", "cl", i) for i in range(3)]].T)
        d = np.abs(p - q)[:, 0]
        d = d[np.isfinite(d)]
        return {"n": int(len(d)), "ecart_abs_moyen_victoire_dom": round(float(d.mean()), 4) if len(d) else None}
    dev = m[m.season == "2425"]
    margin = lambda df, b, k: (1 / np.c_[[col(df, b, k, i) for i in range(3)]].T).sum(1)
    a["pinnacle"] = {
        "source": "Documentation officielle Pinnacle (github.com/pinnacleapi) : accès public à l'API fermé le 23/07/2025.",
        "couverture_2025_26_mensuelle": monthly.to_dict("index"),
        "couverture_avant_coupure": {"pre": round(float(ps_pre[t.ko < PIN_CUT].mean()), 3) if len(before) else None},
        "couverture_apres_coupure": {"pre": round(float(ps_pre[t.ko >= PIN_CUT].mean()), 3), "cl": round(float(ps_cl[t.ko >= PIN_CUT].mean()), 3)},
        "ecart_pinnacle_moyenne_cloture_2024_25": gap(dev), "ecart_pinnacle_moyenne_cloture_2025_26": gap(after),
        "marge_pinnacle_cloture_2024_25": round(float(np.nanmedian(margin(dev, "PS", "cl"))), 4),
        "marge_pinnacle_cloture_2025_26": round(float(np.nanmedian(margin(after, "PS", "cl"))), 4) if ps_cl.any() else None,
    }
    # biais de sélection : les matchs 2025-26 qui ont encore Pinnacle diffèrent-ils des autres ?
    if ps_cl.any() and (~ps_cl).any():
        pa = devig(np.c_[[col(after, "Avg", "cl", i) for i in range(3)]].T)
        sel = ps_cl[t.ko >= PIN_CUT]
        a["pinnacle"]["biais_selection"] = {"part_matchs_avec_pinnacle": round(float(sel.mean()), 3),
            "proba_favori_moyenne_avec": round(float(np.nanmean(np.nanmax(pa[sel], 1))), 4), "proba_favori_moyenne_sans": round(float(np.nanmean(np.nanmax(pa[~sel], 1))), 4),
            "dernier_match_avec_pinnacle": str(after[sel].ko.max())}
    # marges médianes par bookmaker (avant-match), utiles pour la suite
    a["marges_medianes_avant_match"] = {b: round(float(np.nanmedian(margin(m[m.role != "init"], b, "pre"))), 4) for b in ["B365", "BW", "WH", "PS", "Avg", "Max", "BFE"] if f"o_{b}_pre_0" in m}
    # heures et fuseaux
    a["heures"] = {"coup_d_envoi_converti": "heure locale anglaise (football-data) → UTC avec Europe/London, changements d'heure inclus",
                   "releve_cotes_avant_match": "non horodaté par ligne ; hypothèse fournisseur : vendredi après-midi (week-end), mardi après-midi (semaine)",
                   "reports": "les matchs reportés apparaissent à leur date réelle ; aucun indicateur de report : la neutralisation (cote 1) n'est pas observable"}
    return a
