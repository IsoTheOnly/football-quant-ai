"""Rejeu chronologique de Road to 1 M€ : décisions à 09:00 et 18:00 (Europe/Paris), un ticket à la fois, règles immuables.

Causalité : un match n'est sélectionnable à l'instant s que si ses cotes d'avant-match ont été relevées (heure de relevé
estimée, data.collection_time) avant s, et si son coup d'envoi est postérieur à s + 30 min et antérieur à s + 72 h.
Aucune cote de clôture n'intervient dans la sélection ; elles ne servent qu'à juger les tickets après coup.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import math
import numpy as np
import pandas as pd
from .data import col
from .probs import devig

PAR, UTC = ZoneInfo("Europe/Paris"), ZoneInfo("UTC")
START, SAFE_TARGET, SAFE_SHARE, GOAL = 100.0, 400.0, 0.5, 1_000_000.0
MILESTONES = [500, 1000, 5000, 10000, 50000, 100000, 1_000_000]


@dataclass
class Rule:
    id: str
    name: str
    prob: str = "prop"            # source des probabilités : prop | shin | add | power | recal | median
    objective: str = "p"          # p (chance du ticket) | ev (espérance estimée) | lcb (chance prudente)
    k_lcb: float = 0.0
    lo: float = 2.0               # cote totale minimale (règle immuable : ≥ 2)
    hi: float = 1e9
    max_legs: int = 15
    min_legs: int = 1             # campagne 2 : nombre minimal de sélections (groupe B = exactement 2)
    pmin: float = 0.4             # chance minimale par sélection
    leg_lo: float = 1.01          # cote minimale par sélection
    leg_hi: float = 1e9           # cote maximale par sélection
    markets: tuple = ("1N2", "OU")
    books: tuple = ("B365", "BW", "WH")
    ev_min: float | None = None   # abstention si l'espérance estimée du ticket est inférieure
    edge_min: float | None = None # abstention si une sélection n'atteint pas cote × proba juste Pinnacle ≥ 1 + edge_min
    synthetic_dc: bool = False    # reproduction seulement : double chance déduite du 1N2 (interdit pour une transaction)
    state_rule: dict | None = None  # politique selon l'état : {"safe_full": {...surcharges}}
    # contre-tests
    haircut_pre: float = 0.0
    haircut_post: float = 0.0
    p_over: float = 0.0
    delay_h: float = 0.0
    drop_frac: float = 0.0
    use_close_probs: bool = False  # contrôle négatif : information future (fuite volontaire)
    random_pick: bool = False      # contrôle négatif : ticket valide tiré au hasard

    def with_(self, **kw):
        d = asdict(self); d.update(kw); return Rule(**d)


def market_probs(m, method="prop"):
    ps = devig(np.c_[[col(m, "PS", "pre", i) for i in range(3)]].T, method)
    av = devig(np.c_[[col(m, "Avg", "pre", i) for i in range(3)]].T, method)
    p = np.where(np.isfinite(ps), ps, av)
    ou_ps = devig(np.c_[[col(m, "PS", "pre", i, "ou") for i in range(2)]].T, method)
    ou_av = devig(np.c_[[col(m, "Avg", "pre", i, "ou") for i in range(2)]].T, method)
    return p, np.where(np.isfinite(ou_ps), ou_ps, ou_av)


def closing_refs(m):
    """Références de clôture indépendantes (probabilités sans marge, proportionnelle)."""
    R = {}
    R["pinnacle"] = (devig(np.c_[[col(m, "PS", "cl", i) for i in range(3)]].T), devig(np.c_[[col(m, "PS", "cl", i, "ou") for i in range(2)]].T))
    books = [b for b in ["B365", "BW", "WH", "VC", "IW", "BFD", "BMGM", "BV", "CL", "LB", "1XB"] if f"o_{b}_cl_0" in m]
    st = np.stack([devig(np.c_[[col(m, b, "cl", i) for i in range(3)]].T) for b in books])
    with np.errstate(all="ignore"):
        med = np.nanmedian(st, 0)
    med = med / np.nansum(med, 1, keepdims=True)
    ou_b = devig(np.c_[[col(m, "B365", "cl", i, "ou") for i in range(2)]].T)
    R["consensus_hors_pinnacle"] = (med, ou_b)
    R["betfair"] = (devig(np.c_[[col(m, "BFE", "cl", i) for i in range(3)]].T), devig(np.c_[[col(m, "BFE", "cl", i, "ou") for i in range(2)]].T))
    st2 = np.concatenate([st, devig(np.c_[[col(m, "PS", "cl", i) for i in range(3)]].T)[None]], 0)
    with np.errstate(all="ignore"):
        rob = np.nanmedian(st2, 0)
    R["consensus_robuste"] = (rob / np.nansum(rob, 1, keepdims=True), devig(np.c_[[col(m, "Avg", "cl", i, "ou") for i in range(2)]].T))
    # référence principale fixée à l'avance : Pinnacle, sinon consensus hors Pinnacle
    p1 = np.where(np.isfinite(R["pinnacle"][0]), R["pinnacle"][0], R["consensus_hors_pinnacle"][0])
    o1 = np.where(np.isfinite(R["pinnacle"][1]), R["pinnacle"][1], R["consensus_hors_pinnacle"][1])
    R["principale"] = (p1, o1)
    return R


class Universe:
    """Toutes les sélections jouables (match × bookmaker × marché × issue) avec leurs probabilités et références."""

    def __init__(self, m: pd.DataFrame, probs: dict, refs: dict, disp=None):
        self.m = m
        self.ko = m.ko.values.astype("datetime64[s]").astype(np.int64)
        self.collect = m.collect.values.astype("datetime64[s]").astype(np.int64)
        self.comp = m.comp.to_numpy(); self.season = m.season.to_numpy()
        self.res = m.res.to_numpy().astype(int); self.goals = (m.fthg + m.ftag).to_numpy()
        self.probs, self.refs = probs, refs
        self.odds = {b: np.c_[[col(m, b, "pre", i) for i in range(3)]].T for b in ["B365", "BW", "WH", "PS"]}
        self.odds_ou = {b: np.c_[[col(m, b, "pre", i, "ou") for i in range(2)]].T for b in ["B365", "PS"]}
        self.pin_fair = devig(self.odds["PS"]) ; self.pin_fair_ou = devig(self.odds_ou["PS"])
        self.disp = disp if disp is not None else np.zeros((len(m), 3))
        self.order = np.argsort(self.ko)

    def legs(self, idx, book, rule: Rule, rng=None):
        """Sélections d'un bookmaker pour les matchs idx. Retourne une liste de tuples."""
        p3, pou = self.probs[rule.prob]
        if rule.use_close_probs:
            p3, pou = self.refs["principale"]
        out = []
        O = self.odds.get(book)
        for j in idx:
            if O is not None and "1N2" in rule.markets and np.all(np.isfinite(O[j])):
                for i in range(3):
                    out.append((j, "1N2", i, O[j, i], p3[j, i], self.disp[j, i], self.pin_fair[j, i], self.res[j] == i))
                if rule.synthetic_dc:
                    for s, (a, b) in enumerate([(0, 1), (0, 2), (1, 2)]):
                        o = math.floor(1 / (1 / O[j, a] + 1 / O[j, b]) * 100) / 100
                        out.append((j, "DC", s, o, p3[j, a] + p3[j, b], 0.0, self.pin_fair[j, a] + self.pin_fair[j, b], self.res[j] in (a, b)))
            if "OU" in rule.markets and book in self.odds_ou and np.all(np.isfinite(self.odds_ou[book][j])) and np.all(np.isfinite(pou[j])):
                for i in range(2):
                    won = self.goals[j] > 2.5 if i == 0 else self.goals[j] < 2.5
                    out.append((j, "OU", i, self.odds_ou[book][j, i], pou[j, i], 0.0, self.pin_fair_ou[j, i], won))
        res = []
        for (j, mk, i, o, p, sd, pf, w) in out:
            if not (np.isfinite(o) and np.isfinite(p)):
                continue
            o = math.floor(o * (1 - rule.haircut_pre) * 100) / 100 if rule.haircut_pre else o
            p = min(0.99, p * (1 + rule.p_over)) if rule.p_over else p
            if o < rule.leg_lo or o > rule.leg_hi or p < rule.pmin:
                continue
            if rule.edge_min is not None and not (np.isfinite(pf) and o * pf - 1 >= rule.edge_min):
                continue
            res.append((j, mk, i, o, p, sd, pf, bool(w)))
        return res


def best_ticket(legs, rule: Rule, rng=None):
    """Recherche en faisceau : maximise l'objectif sous cote totale ∈ [lo, hi], ≤ max_legs, un match au plus une fois."""
    if not legs:
        return None
    LO, HI = math.log(rule.lo), math.log(rule.hi)
    def score(lp, lo_, lsd):
        if rule.objective == "ev":
            return lp + lo_
        if rule.objective == "lcb":
            return lsd
        return lp
    L = []
    for t in legs:
        lp = math.log(t[4]); lo_ = math.log(t[3])
        plcb = max(1e-6, t[4] - rule.k_lcb * t[5]) if rule.objective == "lcb" else t[4]
        L.append((t, lp, lo_, math.log(plcb)))
    if rule.random_pick:
        rng = rng or np.random.default_rng(0)
        cand = [x for x in L if LO <= x[2] <= HI]
        if not cand:
            return None
        x = cand[rng.integers(0, len(cand))]
        return [x[0]]
    L.sort(key=lambda x: -(x[3] + x[2]))
    L = L[:60]
    best, bscore = None, -1e18
    beam = [((), 0.0, 0.0, 0.0, frozenset())]
    for depth in range(rule.max_legs):
        nxt = []
        for (sel, lp, lo_, ls, used) in beam:
            start = sel[-1] + 1 if sel else 0
            for k in range(start, len(L)):
                t, a, b, c = L[k]
                if t[0] in used:
                    continue
                nlo = lo_ + b
                if nlo > HI + 1e-12:
                    continue
                ns = (sel + (k,), lp + a, nlo, ls + c, used | {t[0]})
                if nlo >= LO - 1e-12 and len(ns[0]) >= rule.min_legs:
                    sc = score(ns[1], ns[2], ns[3])
                    if sc > bscore:
                        bscore, best = sc, ns
                elif len(ns[0]) < rule.max_legs:
                    nxt.append(ns)
        if not nxt:
            break
        nxt.sort(key=lambda s: -(s[3] + s[2]))
        beam = nxt[:80]
    if best is None:
        return None
    return [L[k][0] for k in best[0]]


def run(U: Universe, rule: Rule, t0: str, t1: str, seed=0, comps_out=(), keep=None):
    """Rejoue la période [t0, t1). Retourne la liste des tickets et des décisions (y compris abstentions)."""
    rng = np.random.default_rng(seed)
    a = int(pd.Timestamp(t0, tz="UTC").timestamp()); b = int(pd.Timestamp(t1, tz="UTC").timestamp())
    mask = np.ones(len(U.ko), bool)
    if comps_out:
        mask &= ~np.isin(U.comp, list(comps_out))
    if rule.drop_frac:
        mask &= np.random.default_rng(seed + 99).random(len(U.ko)) >= rule.drop_frac
    if keep is not None:
        mask &= keep
    order = U.order[mask[U.order]]
    kos = U.ko[order]
    tickets, decisions = [], 0
    busy, state_safe_full = a, False
    d = datetime.fromtimestamp(a, UTC).astimezone(PAR).date()
    end_d = datetime.fromtimestamp(b, UTC).astimezone(PAR).date()
    runSafe = 0.0  # suivi de l'état (politique dépendant du coffre)
    while d <= end_d:
        for hh in (9, 18):
            s = int(datetime(d.year, d.month, d.day, hh, 0, tzinfo=PAR).timestamp())
            if s < a or s >= b or s < busy:
                continue
            decisions += 1
            lo_i = np.searchsorted(kos, s + 1800, side="right"); hi_i = np.searchsorted(kos, s + 72 * 3600, side="right")
            idx = [j for j in order[lo_i:hi_i] if U.collect[j] <= s - rule.delay_h * 3600]
            r = rule
            if rule.state_rule and state_safe_full and "safe_full" in rule.state_rule:
                r = rule.with_(**rule.state_rule["safe_full"], state_rule=None)
            best = None
            for bk in r.books:
                legs = U.legs(idx, bk, r, rng)
                t = best_ticket(legs, r, rng)
                if not t:
                    continue
                pj = float(np.prod([x[4] for x in t])); oj = float(np.prod([x[3] for x in t]))
                cand = (pj if r.objective != "ev" else pj * oj, pj, oj, bk, t)
                if best is None or cand[0] > best[0] * 1.1 or (cand[0] >= best[0] * 0.9 and cand[1] * cand[2] > best[1] * best[2]):
                    best = cand
            if best is None:
                continue
            _, pj, oj, bk, t = best
            if r.ev_min is not None and pj * oj - 1 < r.ev_min:
                continue
            oj_eff = oj * (1 - r.haircut_post) if r.haircut_post else oj
            won = all(x[7] for x in t)
            end = max(int(U.ko[x[0]]) for x in t) + 2 * 3600
            refs = {}
            for name, (p3, pou) in U.refs.items():
                q = 1.0
                for x in t:
                    v = p3[x[0], x[2]] if x[1] == "1N2" else pou[x[0], x[2]] if x[1] == "OU" else (p3[x[0], [0, 0, 1][x[2]]] + p3[x[0], [1, 2, 2][x[2]]])
                    q *= v
                refs[name] = q
            tickets.append({"t": s, "end": end, "book": bk, "n": len(t), "odds": oj_eff, "p": pj, "won": won,
                            "pfair_pre": float(np.prod([x[6] for x in t])) if all(np.isfinite(x[6]) for x in t) else np.nan,
                            **{f"q_{k}": v for k, v in refs.items()}, "season": U.season[t[0][0]],
                            "comps": "+".join(sorted({U.comp[x[0]] for x in t})), "markets": "+".join(f"{x[1]}:{x[2]}" for x in t),
                            "leg_odds": "+".join(f"{x[3]:.2f}" for x in t), "mids": "+".join(str(int(U.m.mid.iloc[x[0]])) for x in t)})
            busy = end
            # suivi de l'état du coffre pour la politique dépendante de l'état
            if won:
                cap_dummy = 1
            state_safe_full = parcours_state_after(tickets)
        d += timedelta(days=1)
    return tickets, decisions


def parcours_state_after(tickets):
    """Le coffre du parcours en cours est-il plein après ces tickets ? (pour les politiques dépendant de l'état)"""
    cap, rs = START, 0.0
    for t in tickets:
        if t["won"]:
            pay = cap * t["odds"]; ts = min(pay * SAFE_SHARE, SAFE_TARGET - rs) if rs < SAFE_TARGET else 0.0
            rs += ts; cap = pay - ts
            if cap >= GOAL:
                cap, rs = START, 0.0
        else:
            cap, rs = START, 0.0
    return rs >= SAFE_TARGET - 1e-9


def parcours(tickets, period_end=None):
    """Comptabilité des parcours (section 2 et 12 du mandat)."""
    cap, rs, safe, injected = START, 0.0, 0.0, START
    runs = [{"start": tickets[0]["t"] if tickets else None, "peak": START, "wins": 0, "safe": 0.0, "end": None, "result": None, "tickets": 0}]
    staked = profit = 0.0; streak = best = 0; withdrawn = 0.0
    for t in tickets:
        R = runs[-1]; R["tickets"] += 1
        staked += cap
        if t["won"]:
            pay = cap * t["odds"]; ts = min(pay * SAFE_SHARE, SAFE_TARGET - rs) if rs < SAFE_TARGET else 0.0
            profit += pay - cap
            rs += ts; safe += ts; cap = pay - ts; R["safe"] = rs; R["wins"] += 1; R["peak"] = max(R["peak"], cap)
            streak += 1; best = max(best, streak)
            if cap >= GOAL:
                withdrawn += cap; R["result"] = "objectif"; R["end"] = t["end"]
                cap, rs = START, 0.0; injected += START; streak = 0
                runs.append({"start": t["end"], "peak": START, "wins": 0, "safe": 0.0, "end": None, "result": None, "tickets": 0})
        else:
            profit -= cap
            R["result"] = "perdu"; R["end"] = t["end"]; cap, rs = START, 0.0; injected += START; streak = 0
            runs.append({"start": t["end"], "peak": START, "wins": 0, "safe": 0.0, "end": None, "result": None, "tickets": 0})
    if runs and runs[-1]["result"] is None:
        runs[-1]["result"] = "censuré"
    finished = [r for r in runs if r["result"] in ("perdu", "objectif")]
    dur = [(r["end"] - r["start"]) / 86400 for r in finished if r["start"] is not None]
    net = safe + cap + withdrawn - injected
    return {"tickets": len(tickets), "parcours": len(runs), "parcours_censures": sum(r["result"] == "censuré" for r in runs),
            "coffres_partiels": sum(0 < r["safe"] < SAFE_TARGET for r in runs), "coffres_pleins": sum(r["safe"] >= SAFE_TARGET - 1e-9 for r in runs),
            "coffres_total": round(safe, 2), "injecte": injected, "capital_disponible": round(cap, 2), "capital_max": round(max(r["peak"] for r in runs), 2),
            "bilan_net": round(net, 2), "rendement_global": round(net / injected, 4), "mises_totales": round(staked, 2), "rendement_pondere": round(profit / staked, 4) if staked else None,
            "duree_parcours_moy_j": round(float(np.mean(dur)), 1) if dur else None, "duree_parcours_med_j": round(float(np.median(dur)), 1) if dur else None,
            "victoires_consecutives_max": best, "paliers_observes": {x: sum(r["peak"] >= x for r in runs) for x in MILESTONES}}


def ticket_stats(T, ref="principale", boot_blocks=None, reps=2000, seed=0):
    if not T:
        return {"tickets": 0}
    df = pd.DataFrame(T)
    q = df[f"q_{ref}"].to_numpy(float); o = df.odds.to_numpy(float)
    ev = q * o - 1; okev = np.isfinite(ev)
    roi = np.where(df.won, o - 1, -1.0)
    month = pd.to_datetime(df.t, unit="s").dt.strftime("%Y-%m").to_numpy()
    def ci(x, lab):
        if len(x) < 8:
            return None
        rng = np.random.default_rng(seed); u = np.unique(lab); S = np.array([x[lab == g].sum() for g in u]); C = np.array([(lab == g).sum() for g in u])
        bs = np.sort([S[k].sum() / C[k].sum() for k in (rng.integers(0, len(u), len(u)) for _ in range(reps))])
        return [round(float(bs[int(0.025 * reps)]), 4), round(float(bs[int(0.975 * reps)]), 4)]
    dur_h = (df.end - df.t) / 3600
    return {"tickets": len(df), "gagnes": int(df.won.sum()), "perdus": int((~df.won).sum()), "neutralises": 0,
            "taux": round(float(df.won.mean()), 4), "taux_attendu_reference": round(float(np.nanmean(q)), 4), "taux_attendu_modele": round(float(df.p.mean()), 4),
            "cote_moy": round(float(o.mean()), 3), "cote_med": round(float(np.median(o)), 3), "selections_moy": round(float(df.n.mean()), 2),
            "ev_cloture": round(float(np.nanmean(ev)), 4), "ev_cloture_ic95": ci(ev[okev], month[okev]), "n_ev": int(okev.sum()),
            "ev_avant_match_pinnacle": round(float(np.nanmean(df.pfair_pre * o - 1)), 4),
            "rendement_moyen_par_ticket": round(float(roi.mean()), 4), "rendement_ic95": ci(roi, month), "immobilisation_moy_h": round(float(dur_h.mean()), 1)}


def milestone_probs(T, ref="principale", paths=200_000, seed=0, boot=200):
    """Probabilité qu'un parcours atteigne chaque palier, par simulation conditionnelle (pondération exacte) :
    chaque chemin tire une suite de tickets dans le réservoir observé et porte le poids Π q_i (proba juste de clôture) —
    estimateur sans biais de P(atteindre X) sous l'hypothèse de tickets tirés indépendamment dans ce réservoir."""
    df = pd.DataFrame(T)
    q = df[f"q_{ref}"].to_numpy(float); o = df.odds.to_numpy(float)
    ok = np.isfinite(q); q, o = q[ok], o[ok]
    def est(qv, ov, n, rs_seed):
        rng = np.random.default_rng(rs_seed)
        cap = np.full(n, START); rs = np.zeros(n); w = np.ones(n); hit = {x: np.zeros(n) for x in MILESTONES}; alive = np.ones(n, bool)
        steps = {x: [] for x in MILESTONES}
        for k in range(80):
            j = rng.integers(0, len(qv), n)
            pay = cap * ov[j]; ts = np.where(rs < SAFE_TARGET, np.minimum(pay * SAFE_SHARE, SAFE_TARGET - rs), 0.0)
            rs = rs + ts; cap = pay - ts; w = w * qv[j]
            for x in MILESTONES:
                new = alive & (cap >= x) & (hit[x] == 0)
                hit[x][new] = w[new]
                if new.any():
                    steps[x].append(k + 1)
            if (hit[GOAL] > 0).all():
                break
        return {x: float(hit[x].mean()) for x in MILESTONES}, {x: (float(np.median(steps[x])) if steps[x] else None) for x in MILESTONES}
    point, steps = est(q, o, paths, seed)
    rng = np.random.default_rng(seed + 1); bs = {x: [] for x in MILESTONES}
    for b in range(boot):
        k = rng.integers(0, len(q), len(q)); e, _ = est(q[k], o[k], 20_000, seed + 2 + b)
        for x in MILESTONES:
            bs[x].append(e[x])
    return {str(x): {"proba": point[x], "ic95": [float(np.quantile(bs[x], 0.025)), float(np.quantile(bs[x], 0.975))], "gains_necessaires_median": steps[x],
                     "chemins_simules": paths} for x in MILESTONES}


def block_bootstrap(T, block, reps=10_000, seed=0, stationary=False):
    df = pd.DataFrame(T)
    won = df.won.to_numpy(); odds = df.odds.to_numpy(); n = len(df)
    rng = np.random.default_rng(seed)
    nets, pos, runs, peaks = [], 0, [], []
    hits = {x: 0 for x in MILESTONES}
    for _ in range(reps):
        idx = []
        while len(idx) < n:
            s = rng.integers(0, n)
            L = rng.geometric(1 / block) if stationary else block
            idx.extend([(s + j) % n for j in range(L)])
        idx = idx[:n]
        cap, rs, safe, inj, peak, nr = START, 0.0, 0.0, START, START, 1
        for j in idx:
            if won[j]:
                pay = cap * odds[j]; ts = min(pay * SAFE_SHARE, SAFE_TARGET - rs) if rs < SAFE_TARGET else 0.0
                rs += ts; safe += ts; cap = pay - ts; peak = max(peak, cap)
            else:
                cap, rs = START, 0.0; inj += START; nr += 1
        net = safe + cap - inj; nets.append(net); pos += net > 0; runs.append(nr); peaks.append(peak)
        for x in MILESTONES:
            hits[x] += peak >= x
    nets = np.array(nets)
    return {"bloc": block, "stationnaire": stationary, "reps": reps, "bilan_p05": round(float(np.quantile(nets, 0.05)), 1), "bilan_median": round(float(np.median(nets)), 1),
            "bilan_p95": round(float(np.quantile(nets, 0.95)), 1), "proba_bilan_positif": round(pos / reps, 4), "parcours_median": float(np.median(runs)),
            "capital_max_median": round(float(np.median(peaks)), 1), "proba_palier_sur_la_periode": {x: round(hits[x] / reps, 4) for x in MILESTONES}}
