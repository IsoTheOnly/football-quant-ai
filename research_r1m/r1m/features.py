"""Variables disponibles avant chaque match (strictement causales : seuls les matchs terminés avant le coup d'envoi servent)."""
from __future__ import annotations
from collections import defaultdict, deque
import numpy as np
import pandas as pd
from .data import col
from .probs import devig

FAMILIES = {
    "elo": ["elo_diff"],
    "forme": ["pts5_h", "pts5_a", "pts5_diff"],
    "buts": ["gf10_h", "ga10_h", "gf10_a", "ga10_a", "gd10_diff"],
    "domext": ["home_gf_h", "home_ga_h", "away_gf_a", "away_ga_a"],
    "tirs": ["sh10_h", "sh10_a", "st10_h", "st10_a", "st_diff"],
    "efficacite": ["conv_h", "conv_a", "save_h", "save_a"],
    "repos": ["rest_h", "rest_a", "rest_diff", "cong_h", "cong_a"],
    "calendrier": ["md_frac", "early", "late"],
    "promu": ["prom_h", "prom_a"],
    "marge": ["margin_b365", "margin_ps"],
    "dispersion": ["disp_h", "disp_a", "disp_d"],
    "ecart_consensus": ["gap_ps_avg_h", "gap_ps_avg_a"],
    "ecart_bourse": ["gap_ps_bfe_h", "gap_ps_bfe_a"],
    "buts_marche": ["p_over", "over_x_fav"],
    "favori_outsider": ["fav_p", "fav_bucket", "fav_is_home"],
    "contexte": ["month", "dow", "hour", "c_PL", "c_ELC", "c_PD", "c_SA", "c_BL1", "c_FL1", "c_DED"],
}


def build(m: pd.DataFrame, elo_k=20.0, elo_home=60.0) -> pd.DataFrame:
    m = m.rename(columns={"as": "as_"})
    f = pd.DataFrame(index=m.index)
    # références de marché avant-match (Pinnacle, sans marge proportionnelle) ; consensus en repli
    ps = np.c_[[col(m, "PS", "pre", i) for i in range(3)]].T
    avg = np.c_[[col(m, "Avg", "pre", i) for i in range(3)]].T
    pps, pavg = devig(ps), devig(avg)
    pm = np.where(np.isfinite(pps), pps, pavg)
    for i, k in enumerate("hda"):
        f[f"pm_{k}"] = pm[:, i]
    f["mkt_src"] = np.where(np.isfinite(pps[:, 0]), "PS", "Avg")
    # marges et dispersion entre bookmakers
    for b, n in [("B365", "margin_b365"), ("PS", "margin_ps")]:
        f[n] = (1 / np.c_[[col(m, b, "pre", i) for i in range(3)]].T).sum(1) - 1
    books = ["B365", "BW", "WH", "PS", "VC", "IW", "BFD", "BMGM", "BV", "CL", "LB", "1XB"]
    P = np.stack([devig(np.c_[[col(m, b, "pre", i) for i in range(3)]].T) for b in books if f"o_{b}_pre_0" in m], 0)
    with np.errstate(all="ignore"):
        sd = np.nanstd(P, 0)
    f["disp_h"], f["disp_d"], f["disp_a"] = sd[:, 0], sd[:, 1], sd[:, 2]
    f["gap_ps_avg_h"], f["gap_ps_avg_a"] = pps[:, 0] - pavg[:, 0], pps[:, 2] - pavg[:, 2]
    bfe = devig(np.c_[[col(m, "BFE", "pre", i) for i in range(3)]].T)
    f["gap_ps_bfe_h"], f["gap_ps_bfe_a"] = pps[:, 0] - bfe[:, 0], pps[:, 2] - bfe[:, 2]
    ou = devig(np.c_[[col(m, "PS", "pre", i, "ou") for i in range(2)]].T)
    oua = devig(np.c_[[col(m, "Avg", "pre", i, "ou") for i in range(2)]].T)
    f["p_over"] = np.where(np.isfinite(ou[:, 0]), ou[:, 0], oua[:, 0])
    f["fav_p"] = np.nanmax(pm, 1)
    f["fav_is_home"] = (np.nanargmax(np.nan_to_num(pm, nan=-1), 1) == 0).astype(float)
    f["fav_bucket"] = np.floor(f["fav_p"] * 10)
    f["over_x_fav"] = f["p_over"] * f["fav_p"]
    lo = m.ko.dt.tz_convert("Europe/London")
    f["month"], f["dow"], f["hour"] = lo.dt.month, lo.dt.dayofweek, lo.dt.hour
    for c in ["PL", "ELC", "PD", "SA", "BL1", "FL1", "DED"]:
        f[f"c_{c}"] = (m.comp == c).astype(float)
    # variables sportives séquentielles
    elo = defaultdict(lambda: 1500.0)
    hist = defaultdict(lambda: deque(maxlen=10))  # (gf, ga, pts, sh, st, sh_against, st_against, date, home?)
    last = {}
    season_teams = defaultdict(set)
    for r in m.itertuples():
        season_teams[(r.comp, r.season)].add(r.home); season_teams[(r.comp, r.season)].add(r.away)
    prev_season = {"2223": "2122", "2324": "2223", "2425": "2324", "2526": "2425"}
    md = defaultdict(int)
    out = defaultdict(list)
    for r in m.itertuples():
        h, a = (r.comp, r.home), (r.comp, r.away)
        # avant le match
        out["elo_diff"].append(elo[h] + elo_home - elo[a])
        for side, t in (("h", h), ("a", a)):
            H = list(hist[t])
            g = lambda j, n=10: [x[j] for x in H[-n:]]
            out[f"pts5_{side}"].append(np.mean(g(2, 5)) if H else np.nan)
            out[f"gf10_{side}"].append(np.mean(g(0)) if H else np.nan)
            out[f"ga10_{side}"].append(np.mean(g(1)) if H else np.nan)
            out[f"sh10_{side}"].append(np.nanmean(g(3)) if H else np.nan)
            out[f"st10_{side}"].append(np.nanmean(g(4)) if H else np.nan)
            sts, gs = np.nansum(g(4)), np.sum(g(0))
            out[f"conv_{side}"].append(gs / sts if H and sts > 0 else np.nan)
            sta, ga = np.nansum(g(6)), np.sum(g(1))
            out[f"save_{side}"].append(1 - ga / sta if H and sta > 0 else np.nan)
            rest = (r.ko - last[t]).total_seconds() / 86400 if t in last else np.nan
            out[f"rest_{side}"].append(min(rest, 21) if np.isfinite(rest) else np.nan)
            out[f"cong_{side}"].append(sum(1 for x in H if (r.ko - x[7]).days <= 14))
            ps_ = prev_season.get(r.season)
            out[f"prom_{side}"].append(float(ps_ is not None and (r.comp, ps_) in season_teams and t[1] not in season_teams[(r.comp, ps_)]))
        Hh = [x for x in hist[h] if x[8]]; Aa = [x for x in hist[a] if not x[8]]
        out["home_gf_h"].append(np.mean([x[0] for x in Hh]) if Hh else np.nan); out["home_ga_h"].append(np.mean([x[1] for x in Hh]) if Hh else np.nan)
        out["away_gf_a"].append(np.mean([x[0] for x in Aa]) if Aa else np.nan); out["away_ga_a"].append(np.mean([x[1] for x in Aa]) if Aa else np.nan)
        md[(r.comp, r.season)] += 1
        n_teams = len(season_teams[(r.comp, r.season)]) or 20
        out["md_frac"].append(md[(r.comp, r.season)] / (n_teams * (n_teams - 1)))
        # mise à jour après le match
        if np.isfinite(r.fthg):
            gh, ga_ = r.fthg, r.ftag
            sh = 1.0 if gh > ga_ else 0.5 if gh == ga_ else 0.0
            ex = 1 / (1 + 10 ** (-(elo[h] + elo_home - elo[a]) / 400))
            mult = np.log(abs(gh - ga_) + 1) + 1
            elo[h] += elo_k * mult * (sh - ex); elo[a] -= elo_k * mult * (sh - ex)
            ph = 3 if gh > ga_ else 1 if gh == ga_ else 0; pa = 3 if ga_ > gh else 1 if gh == ga_ else 0
            hist[h].append((gh, ga_, ph, r.hs, r.hst, r.as_, r.ast, r.ko, True))
            hist[a].append((ga_, gh, pa, r.as_, r.ast, r.hs, r.hst, r.ko, False))
            last[h] = last[a] = r.ko
    for k, v in out.items():
        f[k] = v
    f["pts5_diff"] = f.pts5_h - f.pts5_a
    f["gd10_diff"] = (f.gf10_h - f.ga10_h) - (f.gf10_a - f.ga10_a)
    f["st_diff"] = f.st10_h - f.st10_a
    f["rest_diff"] = f.rest_h - f.rest_a
    f["early"] = (f.md_frac < 0.2).astype(float); f["late"] = (f.md_frac > 0.8).astype(float)
    return f
