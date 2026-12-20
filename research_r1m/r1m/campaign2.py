"""Campagne complémentaire Road to 1 M€ : une ou deux sélections (groupes A, B, C).

Ordre (gel avant tout échantillon indépendant) :
 1. audit du code et des résultats de la campagne 1 ;
 2. développement sur les 7 championnats, 2023-24 et 2024-25 (déjà utilisés en campagne 1 : conception) ;
 3. gel SHA-256 des hypothèses et configurations ;
 4. échantillons indépendants jamais utilisés pour concevoir une règle :
    I1 = 7 championnats, 2021-22 et 2022-23 (servaient seulement à initialiser des variables sportives, aucune règle n'y a été évaluée) ;
    I2 = 10 autres championnats (League One, Écosse, Belgique, Portugal, Turquie, Grèce, Liga 2, Serie B, 2. Bundesliga, Ligue 2), 2023-24 à 2025-26 ;
    2025-26 des 7 championnats = exploratoire (déjà consulté).
Lancement : python -m r1m.campaign2 (depuis research_r1m/)."""
from __future__ import annotations
import hashlib, json, math, os, time
from dataclasses import asdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
from . import data, sim, audit as audit_mod
from .sim import Rule
from .probs import devig, block_boot_mean, holm

O = "out2"; os.makedirs(O, exist_ok=True)
PAR = ZoneInfo("Europe/Paris")
SEED = 20261221
NEW = {"E2": "L1E", "SC0": "SPR", "B1": "BEL", "P1": "POR", "T1": "TUR", "G1": "GRE", "SP2": "PD2", "I2": "SB", "D2": "BL2", "F2": "FL2"}
LOG = open(os.path.join(O, "journal.txt"), "a")


def say(*a):
    s = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a); print(s, flush=True); LOG.write(s + "\n"); LOG.flush()


def load_new():
    old = (data.LEAGUES, data.SEASONS, data.ROLE)
    data.LEAGUES, data.SEASONS, data.ROLE = NEW, ["2324", "2425", "2526"], {"2324": "ind", "2425": "ind", "2526": "ind"}
    try:
        return data.load("cache2")
    finally:
        data.LEAGUES, data.SEASONS, data.ROLE = old


def universe(m):
    probs = {k: sim.market_probs(m, k) for k in ("prop", "shin", "add", "power")}
    books = [b for b in ["B365", "BW", "WH", "PS", "VC", "IW", "BFD", "BMGM", "BV", "CL", "LB", "1XB"] if f"o_{b}_pre_0" in m]
    st = np.stack([devig(np.c_[[data.col(m, b, "pre", i) for i in range(3)]].T) for b in books])
    with np.errstate(all="ignore"):
        med = np.nanmedian(st, 0)
    probs["median"] = (med / np.nansum(med, 1, keepdims=True), probs["prop"][1])
    return sim.Universe(m, probs, sim.closing_refs(m))


# --------------------------------------------------------------------------- 1. audit de la campagne 1
def audit_previous(m):
    A = {}
    R1 = json.load(open("out/resultats.json"))
    # reproductibilité : la référence rejouée doit redonner les chiffres publiés
    U = universe(m)
    T, _ = sim.run(U, Rule("REF", "ref"), "2025-07-01", "2026-07-01", seed=20261220)
    s = sim.ticket_stats(T)
    A["reproduction_REF_test"] = {"publie": [R1["test"]["REF"]["tickets"], R1["test"]["REF"]["ev_cloture"]], "rejoue": [s["tickets"], s["ev_cloture"]],
                                  "identique": s["tickets"] == R1["test"]["REF"]["tickets"] and abs(s["ev_cloture"] - R1["test"]["REF"]["ev_cloture"]) < 1e-4}
    # cohérence exports ↔ rapport
    csv = pd.read_csv("out/tickets_test_REF.csv")
    A["coherence_exports"] = {"tickets_csv": len(csv), "tickets_json": R1["test"]["REF"]["tickets"], "taux_csv": round(float(csv.won.mean()), 4), "taux_json": R1["test"]["REF"]["taux"]}
    # composition en nombre de sélections des règles de la campagne 1
    comp = {}
    for k in ["REF", "EV_shin_0.3", "COMB_L2_p0.5", "COMB_L2_p0.6", "COMB_L3_p0.6", "SIMPLE_3_5"]:
        for per in ["dev", "test"]:
            f = f"out/tickets_{per}_{k}.csv"
            if os.path.exists(f):
                d = pd.read_csv(f); comp[f"{k} ({per})"] = {str(n): int(c) for n, c in d.n.value_counts().sort_index().items()}
    A["selections_par_ticket_campagne1"] = comp
    A["configurations_deux_selections_deja_etudiees"] = ["COMB_L2_p0.5 et COMB_L2_p0.6 : combinés de favoris (chance ≥ 50–60 % par sélection, cote ≤ 2,2 ou 1,6) — uniquement des favoris",
        "REF, EV_*, PROB_* : 15 sélections autorisées, mais l'optimum est presque toujours un simple (voir composition)", "Aucune règle n'imposait exactement deux sélections hors favoris"]
    # causalité : matchs dont l'heure de relevé supposée tombe un jour sans relevé (vendredi/mardi avant 16:00 → veille)
    lo = m.ko.dt.tz_convert("Europe/London"); col_d = m.collect.dt.tz_convert("Europe/London").dt.dayofweek
    A["causalite"] = {"releve_suppose_hors_vendredi_mardi": int((~col_d.isin([1, 4])).sum()), "part": round(float((~col_d.isin([1, 4])).mean()), 4),
                      "explication": "matchs du vendredi ou du mardi avant 16:00 (Londres) : relevé supposé la veille ; impossible à vérifier, part négligeable ; contre-test « retard de 24 h » déjà fait",
                      "cloture_jamais_utilisee_pour_choisir": "vérifié dans sim.Universe.legs : seules les cotes « pre » et les probabilités avant-match entrent dans la sélection (sauf contrôle négatif volontaire)"}
    A["intervalles"] = {"esperance": "bootstrap en blocs mensuels sur les tickets (2 000 tirages) : adapté à la dépendance de court terme",
                        "comparaison_a_la_reference": "campagne 1 : bootstrap indépendant des deux règles (non apparié) — prudent mais moins puissant ; corrigé ici par une comparaison appariée par créneau de décision",
                        "paliers": "simulation conditionnelle sous tirage indépendant dans un réservoir : l'intervalle ne couvre que l'échantillonnage du réservoir"}
    A["rendements"] = {"non_pondere": "moyenne du rendement à 1 u par ticket", "pondere": "profits ÷ mises réelles des parcours (les mises montent après chaque gain) : un ticket perdu avec 500 € en jeu pèse cinq fois plus",
                       "exemple": {k: [R1["test"][k]["rendement_moyen_par_ticket"], R1["test"][k]["parcours"]["rendement_pondere"]] for k in ["REF", "EV_shin_0.3"]}}
    A["coffre"] = "vérifié par tests unitaires (tests/test_r1m.py) ; un objectif atteint (1 M€) est compté comme retiré, jamais observé"
    A["pinnacle"] = "référence principale = Pinnacle sinon consensus hors Pinnacle ; en 2025-26, 48 % des tickets REF seulement ont Pinnacle : l'espérance mesurée change de −3,7 % (Pinnacle) à −4,2 % (consensus) — biais faible mais réel"
    A["affirmation_cote_2"] = check_odds_claim()
    return A


def ruin_chain(o, q):
    cap, rs, n, need = 100.0, 0.0, 0, {}
    while cap < 1e6 and n < 500:
        pay = cap * o; ts = min(pay * 0.5, 400 - rs) if rs < 400 else 0.0; rs += ts; cap = pay - ts; n += 1
        for x in [1000, 10000, 1e6]:
            if cap >= x and x not in need:
                need[x] = n
    return need, q ** need.get(1e6, 500)


def check_odds_claim():
    """« La cote 2 est la plus défavorable » : vrai seulement à espérance égale et cote constante ; vérifié sur une grille continue."""
    grid = np.round(np.arange(2.0, 12.01, 0.05), 2)
    out = {}
    for e in (0.0, -0.03, -0.06):
        P = []
        for o in grid:
            need, p = ruin_chain(o, (1 + e) / o); P.append((o, need[1e6], p))
        worst = min(P, key=lambda x: x[2]); best = max(P, key=lambda x: x[2])
        out[f"esperance {e:+.0%}"] = {"pire_cote": worst[0], "pire_un_sur": round(1 / worst[2]), "meilleure_cote": best[0], "meilleure_un_sur": round(1 / best[2]),
                                      "cote2_un_sur": round(1 / P[0][2]), "rang_cote_2_sur": f"{sorted(P, key=lambda x: x[2]).index(P[0]) + 1}/{len(P)}",
                                      "non_monotone": bool(any(P[i + 1][2] < P[i][2] for i in range(len(P) - 1)) and any(P[i + 1][2] > P[i][2] for i in range(len(P) - 1)))}
    # à cote variable (empirique), l'espérance dépend de la cote : la conclusion dépend des données, pas seulement de la théorie
    out["conclusion"] = ("Démontré (calcul exact, tickets indépendants, cote constante) : sur la grille 2,00–12,00, la cote 2 est la plus défavorable pour 1 M€ à espérance égale, "
                         "car le coffre absorbe les 4 premiers gains sans faire monter le capital. Non démontré : que ce soit vrai à cote variable, ni à espérance différente selon la cote ; "
                         "la relation n'est pas monotone (paliers discrets du nombre de gains), et en pratique l'espérance se dégrade aux cotes élevées.")
    return out


# --------------------------------------------------------------------------- 2. univers de tickets candidats (effet structurel)
def candidate_universe(U, t0, t1, book="B365", pairs_per_slot=400, seed=0):
    """À chaque créneau de relevé (vendredi et mardi 18:00 Paris), tous les simples et un échantillon de doubles (2 matchs distincts) chez un bookmaker."""
    rng = np.random.default_rng(seed)
    rows = []
    a, b = pd.Timestamp(t0, tz="UTC"), pd.Timestamp(t1, tz="UTC")
    d = a.tz_convert(PAR).date()
    p3, pou = U.probs["prop"]; c3, cou = U.refs["principale"]
    while d <= b.date():
        if d.weekday() in (1, 4):
            s = int(datetime(d.year, d.month, d.day, 18, 0, tzinfo=PAR).timestamp())
            idx = [j for j in U.order if s + 1800 < U.ko[j] <= s + 72 * 3600 and U.collect[j] <= s]
            legs = []
            for j in idx:
                o = U.odds[book][j]
                if np.all(np.isfinite(o)):
                    for i in range(3):
                        legs.append((j, "1N2", i, o[i], p3[j, i], c3[j, i], U.res[j] == i, 1 / o.sum() if False else (1 / o).sum() - 1))
                ou = U.odds_ou.get(book)
                if ou is not None and np.all(np.isfinite(ou[j])) and np.all(np.isfinite(pou[j])):
                    for i in range(2):
                        won = U.goals[j] > 2.5 if i == 0 else U.goals[j] < 2.5
                        legs.append((j, "OU", i, ou[j, i], pou[j, i], cou[j, i], bool(won), (1 / ou[j]).sum() - 1))
            for L in legs:
                if np.isfinite(L[5]):
                    rows.append({"slot": s, "n": 1, "odds": L[3], "p": L[4], "q": L[5], "won": bool(L[6]), "margin": L[7], "mk": L[1], "comp": U.comp[L[0]], "same_comp": np.nan, "same_day": np.nan, "fav": L[4] >= 0.5})
            if len(legs) > 1:
                for _ in range(pairs_per_slot):
                    x, y = rng.choice(len(legs), 2, replace=False); A_, B_ = legs[x], legs[y]
                    if A_[0] == B_[0] or not (np.isfinite(A_[5]) and np.isfinite(B_[5])):
                        continue
                    rows.append({"slot": s, "n": 2, "odds": A_[3] * B_[3], "p": A_[4] * B_[4], "q": A_[5] * B_[5], "won": bool(A_[6] and B_[6]), "margin": (1 + A_[7]) * (1 + B_[7]) - 1,
                                 "mk": "+".join(sorted([A_[1], B_[1]])), "comp": U.comp[A_[0]], "same_comp": U.comp[A_[0]] == U.comp[B_[0]],
                                 "same_day": abs(int(U.ko[A_[0]]) - int(U.ko[B_[0]])) < 12 * 3600, "fav": A_[4] >= 0.5 and B_[4] >= 0.5,
                                 "p1": A_[4], "p2": B_[4], "w1": bool(A_[6]), "w2": bool(B_[6]), "q1": A_[5], "q2": B_[5]})
        d += timedelta(days=1)
    df = pd.DataFrame(rows)
    df["ev"] = df.odds * df.q - 1
    df["week"] = pd.to_datetime(df.slot, unit="s").dt.strftime("%G-%V")
    return df


def structural(df):
    """Effet du nombre de sélections à cote totale et marge comparables (régression pondérée sur l'univers)."""
    out = {}
    df = df[(df.odds >= 2) & (df.odds <= 10)].copy()
    df["lo"] = np.log(df.odds); df["lm"] = np.log1p(df.margin); df["two"] = (df.n == 2).astype(float)
    import numpy.linalg as la
    def ols(cols):
        X = np.c_[np.ones(len(df)), df[cols].to_numpy()]; y = df.ev.to_numpy()
        b = la.lstsq(X, y, rcond=None)[0]
        # IC par bootstrap en blocs hebdomadaires
        rng = np.random.default_rng(1); weeks = df.week.unique(); g = {w: np.where(df.week.to_numpy() == w)[0] for w in weeks}; bs = []
        for _ in range(300):
            ii = np.concatenate([g[w] for w in rng.choice(weeks, len(weeks))]); bs.append(la.lstsq(X[ii], y[ii], rcond=None)[0])
        bs = np.array(bs)
        return {c: {"coef": round(float(b[i + 1]), 4), "ic95": [round(float(np.quantile(bs[:, i + 1], 0.025)), 4), round(float(np.quantile(bs[:, i + 1], 0.975)), 4)]} for i, c in enumerate(cols)}
    out["sans_controle"] = ols(["two"]); out["controle_cote"] = ols(["two", "lo"]); out["controle_cote_et_marge"] = ols(["two", "lo", "lm"])
    # par bande de cote totale
    bands = [(2, 2.3), (2.3, 3), (3, 5), (5, 10)]
    out["par_bande"] = {}
    for a, b in bands:
        s = df[(df.odds >= a) & (df.odds < b)]
        r = {}
        for n in (1, 2):
            t = s[s.n == n]
            if len(t) > 30:
                mu, lo, hi, _ = block_boot_mean(t.ev.to_numpy(), t.week.to_numpy(), reps=500, seed=2)
                r[str(n)] = {"n": len(t), "ev": round(mu, 4), "ic95": [round(lo, 4), round(hi, 4)], "marge_moy": round(float(t.margin.mean()), 4), "taux": round(float(t.won.mean()), 4), "attendu": round(float(t.q.mean()), 4)}
        out["par_bande"][f"{a}-{b}"] = r
    out["par_marche"] = {mk: {"n": int(len(t)), "ev": round(float(t.ev.mean()), 4), "marge_moy": round(float(t.margin.mean()), 4)} for mk, t in df.groupby("mk") if len(t) > 100}
    return out


def dependence(df):
    """Fréquence observée des doubles gagnants rapportée au produit des chances (clôture), par sous-groupe ; IC bootstrap hebdomadaire."""
    D = df[df.n == 2].copy()
    def ratio(t):
        if len(t) < 200:
            return None
        obs, exp = t.won.to_numpy().astype(float), t.q.to_numpy()
        rng = np.random.default_rng(3); weeks = t.week.unique(); g = {w: np.where(t.week.to_numpy() == w)[0] for w in weeks}; bs = []
        for _ in range(400):
            ii = np.concatenate([g[w] for w in rng.choice(weeks, len(weeks))]); bs.append(obs[ii].sum() / exp[ii].sum())
        # covariance des résidus (indépendance ⇒ 0)
        r1 = t.w1.astype(float) - t.q1; r2 = t.w2.astype(float) - t.q2
        return {"n": int(len(t)), "observe_sur_attendu": round(float(obs.sum() / exp.sum()), 4), "ic95": [round(float(np.quantile(bs, 0.025)), 4), round(float(np.quantile(bs, 0.975)), 4)],
                "correlation_residus": round(float(np.corrcoef(r1, r2)[0, 1]), 4)}
    out = {"tous": ratio(D), "meme_championnat": ratio(D[D.same_comp == True]), "championnats_differents": ratio(D[D.same_comp == False]),
           "meme_jour": ratio(D[D.same_day == True]), "jours_differents": ratio(D[D.same_day == False]), "deux_favoris": ratio(D[D.fav == True])}
    for mk, t in D.groupby("mk"):
        out[f"marches {mk}"] = ratio(t)
    for c, t in D[D.same_comp == True].groupby("comp"):
        out[f"championnat {c}"] = ratio(t)
    D["saison"] = pd.to_datetime(D.slot, unit="s").dt.year
    for y, t in D.groupby("saison"):
        out[f"année {y}"] = ratio(t)
    return out


def calibration(df):
    """Calibration des chances avant-match (Pinnacle sans marge) : simples contre doubles, par tranche."""
    out = {}
    for n in (1, 2):
        t = df[df.n == n]
        b = np.minimum((t.p * 10).astype(int), 9)
        out[str(n)] = [{"tranche": f"{k / 10:.1f}-{(k + 1) / 10:.1f}", "n": int((b == k).sum()), "annonce": round(float(t.p[b == k].mean()), 4), "observe": round(float(t.won[b == k].mean()), 4)} for k in range(10) if (b == k).sum() > 100]
        out[f"ece_{n}"] = round(float(sum(r["n"] * abs(r["annonce"] - r["observe"]) for r in out[str(n)]) / max(1, sum(r["n"] for r in out[str(n)]))), 4)
    return out


# --------------------------------------------------------------------------- 3. groupes A / B / C
def groups():
    base = dict(pmin=0.3, books=("B365", "BW", "WH"))
    G = {}
    for obj, src, lab in (("p", "prop", "chance maximale"), ("ev", "shin", "espérance maximale")):
        G[f"A_{obj}"] = Rule(f"A_{obj}", f"A — exactement 1 sélection, {lab}", objective=obj, prob=src, max_legs=1, min_legs=1, **base)
        G[f"B_{obj}"] = Rule(f"B_{obj}", f"B — exactement 2 sélections, {lab}", objective=obj, prob=src, max_legs=2, min_legs=2, **base)
        G[f"C_{obj}"] = Rule(f"C_{obj}", f"C — 1 ou 2 sélections, {lab}", objective=obj, prob=src, max_legs=2, min_legs=1, **base)
    return G


def slot_paired(U, ra, rb, t0, t1, keep=None):
    """À chaque créneau (sans tenir compte du ticket ouvert), meilleur ticket de ra et de rb sur les mêmes matchs : différence appariée d'espérance."""
    a = int(pd.Timestamp(t0, tz="UTC").timestamp()); b = int(pd.Timestamp(t1, tz="UTC").timestamp())
    kos = U.ko[U.order]; rows = []
    d = datetime.fromtimestamp(a, sim.UTC).astimezone(PAR).date()
    while d <= datetime.fromtimestamp(b, sim.UTC).astimezone(PAR).date():
        for hh in (9, 18):
            s = int(datetime(d.year, d.month, d.day, hh, 0, tzinfo=PAR).timestamp())
            if s < a or s >= b:
                continue
            lo_i = np.searchsorted(kos, s + 1800, side="right"); hi_i = np.searchsorted(kos, s + 72 * 3600, side="right")
            idx = [j for j in U.order[lo_i:hi_i] if U.collect[j] <= s and (keep is None or keep[j])]
            ev = []
            for r in (ra, rb):
                best = None
                for bk in r.books:
                    t = sim.best_ticket(U.legs(idx, bk, r), r)
                    if t:
                        pj = float(np.prod([x[4] for x in t])); oj = float(np.prod([x[3] for x in t]))
                        sc = pj * oj if r.objective == "ev" else pj
                        if best is None or sc > best[0]:
                            q = 1.0
                            for x in t:
                                q *= U.refs["principale"][0][x[0], x[2]] if x[1] == "1N2" else U.refs["principale"][1][x[0], x[2]]
                            best = (sc, oj * q - 1, oj, len(t))
                ev.append(best)
            if ev[0] and ev[1] and np.isfinite(ev[0][1]) and np.isfinite(ev[1][1]):
                rows.append({"t": s, "ev_a": ev[0][1], "ev_b": ev[1][1], "odds_a": ev[0][2], "odds_b": ev[1][2]})
        d += timedelta(days=1)
    df = pd.DataFrame(rows)
    if df.empty:
        return None
    df["d"] = df.ev_b - df.ev_a; wk = pd.to_datetime(df.t, unit="s").dt.strftime("%G-%V").to_numpy()
    mu, lo, hi, _ = block_boot_mean(df.d.to_numpy(), wk, reps=2000, seed=4)
    rng = np.random.default_rng(5); u = np.unique(wk); S = np.array([df.d.to_numpy()[wk == w].sum() for w in u]); C = np.array([(wk == w).sum() for w in u])
    bs = np.array([S[k].sum() / C[k].sum() for k in (rng.integers(0, len(u), len(u)) for _ in range(2000))])
    return {"creneaux": len(df), "ev_premier": round(float(df.ev_a.mean()), 4), "ev_second": round(float(df.ev_b.mean()), 4), "difference": round(mu, 4), "ic95": [round(lo, 4), round(hi, 4)],
            "p_second_meilleur": round(float(np.mean(bs <= 0)), 4), "cote_moy": [round(float(df.odds_a.mean()), 3), round(float(df.odds_b.mean()), 3)]}


def effective_n(T):
    """Taille effective d'un échantillon de tickets (autocorrélation de l'espérance par ticket, estimateur de Bartlett tronqué)."""
    d = pd.DataFrame(T); x = (d.q_principale * d.odds - 1).dropna().to_numpy()
    n = len(x)
    if n < 20:
        return {"n": n, "n_effectif": n, "ecart_type": None, "effet_detectable_80": None}
    x = x - x.mean(); v = x.var(); rho = [np.dot(x[:-k], x[k:]) / ((n - k) * v) for k in range(1, min(10, n // 4))]
    s = 1 + 2 * sum(r * (1 - k / (len(rho) + 1)) for k, r in enumerate(rho, 1) if r > 0)
    ne = n / max(1.0, s); sd = float(np.sqrt(v))
    return {"n": n, "n_effectif": round(ne, 1), "ecart_type": round(sd, 4), "effet_detectable_80": round(2.8 * sd / math.sqrt(ne), 4)}


def summarize(U, r, t0, t1, **kw):
    T, nd = sim.run(U, r, t0, t1, seed=SEED, **kw)
    if not T:
        return {"nom": r.name, "tickets": 0}, T
    s = sim.ticket_stats(T); p = sim.parcours(T)
    df = pd.DataFrame(T)
    lost = []
    cap = 100.0
    for t in T:  # distribution des pertes (capital perdu par ticket perdant)
        if t["won"]:
            cap = cap * t["odds"]  # approximation pour la distribution seulement ; la comptabilité exacte est sim.parcours
        else:
            lost.append(cap); cap = 100.0
    return {"nom": r.name, "decisions": nd, "abstentions": nd - len(T), **s, "selections": {str(k): int(v) for k, v in df.n.value_counts().sort_index().items()},
            "parcours": p, "taille_effective": effective_n(T),
            "pertes": {"median": round(float(np.median(lost)), 1) if lost else None, "p90": round(float(np.quantile(lost, 0.9)), 1) if lost else None, "max": round(float(max(lost)), 1) if lost else None},
            "extremes": {"gains_cote_5_plus": int(((df.odds >= 5) & df.won).sum()), "series_5_gains": int(p["victoires_consecutives_max"] >= 5)}}, T


def counter(U, r, t0, t1, Tbase):
    st = lambda T: (lambda s: {k: s.get(k) for k in ("tickets", "taux", "ev_cloture", "ev_cloture_ic95", "rendement_moyen_par_ticket")})(sim.ticket_stats(T)) if T else {"tickets": 0}
    out = {}
    for h in (0.03, 0.05):
        out[f"cotes −{int(h * 100)} %"] = st(sim.run(U, r.with_(haircut_pre=h), t0, t1, seed=SEED)[0])
    out["probabilités +5 %"] = st(sim.run(U, r.with_(p_over=0.05), t0, t1, seed=SEED)[0])
    out["stress combiné (−3 %, +5 %)"] = st(sim.run(U, r.with_(haircut_pre=0.03, p_over=0.05), t0, t1, seed=SEED)[0])
    out["conditions cumulées (−3 %, +5 %, 24 h de retard, 10 % de matchs en moins)"] = st(sim.run(U, r.with_(haircut_pre=0.03, p_over=0.05, delay_h=24, drop_frac=0.1), t0, t1, seed=SEED)[0])
    out["couverture réduite (20 % de matchs en moins)"] = st(sim.run(U, r.with_(drop_frac=0.2), t0, t1, seed=SEED)[0])
    out["retard de 24 h"] = st(sim.run(U, r.with_(delay_h=24), t0, t1, seed=SEED)[0])
    for src in ("prop", "shin", "add", "power", "median"):
        if src != r.prob:
            out[f"retrait de marge {src}"] = st(sim.run(U, r.with_(prob=src), t0, t1, seed=SEED)[0])
    if r.max_legs >= 2:  # hypothèse de dépendance : chance jointe majorée / minorée de 5 % (relatif) pour la sélection
        out["dépendance supposée +5 %"] = st(sim.run(U, r.with_(p_over=0.025), t0, t1, seed=SEED)[0])
        out["dépendance supposée −5 %"] = st(sim.run(U, r.with_(p_over=-0.025), t0, t1, seed=SEED)[0])
    for c in sorted(set(U.comp)):
        out[f"sans {c}"] = st(sim.run(U, r, t0, t1, seed=SEED, comps_out=(c,))[0])
    ts = pd.to_datetime([t["t"] for t in Tbase], unit="s", utc=True)
    yrs = sorted(set(ts.year))
    for lab, f in [("1re moitié", lambda x: x.month >= 7), ("2e moitié", lambda x: x.month < 7)]:
        out[lab] = st([t for t, x in zip(Tbase, ts) if f(x)])
    for q, months in [("T1", (7, 8, 9)), ("T2", (10, 11, 12)), ("T3", (1, 2, 3)), ("T4", (4, 5, 6))]:
        out[q] = st([t for t, x in zip(Tbase, ts) if x.month in months])
    wins = sorted([i for i, t in enumerate(Tbase) if t["won"]], key=lambda i: -Tbase[i]["odds"])
    for n in (1, 3, 5):
        drop = set(wins[:n]); T2 = [t for i, t in enumerate(Tbase) if i not in drop]
        out[f"sans les {n} plus gros gains"] = {**st(T2), "bilan_net": sim.parcours(T2)["bilan_net"]}
    runs, cur = [], []
    for i, t in enumerate(Tbase):
        cur.append(i)
        if not t["won"]:
            runs.append(cur); cur = []
    if cur:
        runs.append(cur)
    pk = sorted(range(len(runs)), key=lambda k: -sim.parcours([Tbase[i] for i in runs[k]])["capital_max"])[:3]
    for n in (1, 3):
        drop = set(i for k in pk[:n] for i in runs[k]); T3 = [t for i, t in enumerate(Tbase) if i not in drop]
        out[f"sans les {n} meilleurs parcours"] = {**st(T3), "bilan_net": sim.parcours(T3)["bilan_net"]}
    return out


def main():
    t0 = time.time()
    m = pd.read_pickle("out/matches.pkl")
    res = {}
    say("audit de la campagne 1")
    res["audit_campagne1"] = audit_previous(m)
    U = universe(m)
    # ------------------------------------------------ développement (7 championnats, 2023-24 + 2024-25)
    DEV = ("2023-07-01", "2025-07-01")
    say("univers de tickets candidats (développement)")
    cu = candidate_universe(U, *DEV, seed=SEED); cu.to_csv(f"{O}/univers_dev.csv.gz", index=False)
    res["dev"] = {"univers": {"simples": int((cu.n == 1).sum()), "doubles": int((cu.n == 2).sum())}, "structure": structural(cu), "dependance": dependence(cu), "calibration": calibration(cu)}
    G = groups(); res["dev"]["groupes"] = {}; Tdev = {}
    for k, r in G.items():
        res["dev"]["groupes"][k], Tdev[k] = summarize(U, r, *DEV); say("dev", k, res["dev"]["groupes"][k].get("tickets"), res["dev"]["groupes"][k].get("ev_cloture"))
    pairs = [("A_p", "B_p"), ("A_ev", "B_ev"), ("A_p", "C_p"), ("A_ev", "C_ev"), ("C_p", "B_p"), ("C_ev", "B_ev")]
    res["dev"]["apparie"] = {f"{a} vs {b}": slot_paired(U, G[a], G[b], *DEV) for a, b in pairs}
    # bande de cote identique : simple vs double à cote totale 2–2,3 et 2,3–3
    for lo_, hi_ in ((2.0, 2.3), (2.3, 3.0), (3.0, 5.0)):
        ra = G["A_p"].with_(lo=lo_, hi=hi_); rb = G["B_p"].with_(lo=lo_, hi=hi_)
        res["dev"]["apparie"][f"A vs B, cote {lo_}–{hi_}, chance maximale"] = slot_paired(U, ra, rb, *DEV)
    H = holm({k: v["p_second_meilleur"] for k, v in res["dev"]["apparie"].items() if v})
    for k in H:
        res["dev"]["apparie"][k]["holm"] = H[k]
    # ------------------------------------------------ gel
    hyp = {"date": time.strftime("%Y-%m-%dT%H:%M:%S"), "graine": SEED,
           "hypotheses": {"H1": "À créneau égal, un ticket à 2 sélections a une espérance à la clôture inférieure à un ticket à 1 sélection (comparaison appariée A vs B, chance maximale et espérance maximale).",
                          "H2": "À cote totale et marge cumulée égales, le nombre de sélections n'a pas d'effet propre sur l'espérance (coefficient « deux sélections » nul dans la régression contrôlée).",
                          "H3": "La chance jointe de deux matchs distincts est le produit des chances (rapport observé/attendu = 1).",
                          "H4": "Le groupe C (1 ou 2) choisit presque toujours 1 sélection et ne diffère pas de A."},
           "groupes": {k: asdict(r) for k, r in G.items()}, "critere": "espérance moyenne à la clôture (Pinnacle sinon consensus hors Pinnacle), comparaisons appariées par créneau, Holm",
           "echantillons_independants": {"I1": "7 championnats, 2021-22 et 2022-23", "I2": "10 autres championnats, 2023-24 à 2025-26"}, "exploratoire": "7 championnats 2025-26 (déjà consulté)"}
    blob = json.dumps(hyp, ensure_ascii=False, indent=1, sort_keys=True, default=str); open(f"{O}/gel_campagne2.json", "w").write(blob)
    sha = hashlib.sha256(blob.encode()).hexdigest(); open(f"{O}/gel_campagne2.sha256", "w").write(sha + "  gel_campagne2.json\n"); res["gel_sha256"] = sha
    say("GEL", sha)
    json.dump(res, open(f"{O}/resultats_dev.json", "w"), ensure_ascii=False, indent=1, default=str)
    # ------------------------------------------------ échantillons indépendants et exploratoire
    mn = load_new(); mn.to_pickle(f"{O}/matches_nouveaux.pkl"); Un = universe(mn)
    res["audit_nouveaux"] = {k: v for k, v in audit_mod.run(mn).items() if k in ("matchs", "resultat_manquant", "doublons", "incoherences_score_resultat", "marges_medianes_avant_match", "couverture_cotes")}
    samples = {"I1 (7 championnats, 2021-23)": (U, "2021-07-01", "2023-07-01"), "I2 (10 autres championnats, 2023-26)": (Un, "2023-07-01", "2026-07-01"),
               "Exploratoire (7 championnats, 2025-26)": (U, "2025-07-01", "2026-07-01")}
    for lab, (UU, a, b) in samples.items():
        say("échantillon", lab)
        cu = candidate_universe(UU, a, b, seed=SEED + 1)
        R = {"univers": {"simples": int((cu.n == 1).sum()), "doubles": int((cu.n == 2).sum())}, "structure": structural(cu), "dependance": dependence(cu), "calibration": calibration(cu), "groupes": {}}
        Ts = {}
        for k, r in G.items():
            R["groupes"][k], Ts[k] = summarize(UU, r, a, b); say(lab, k, R["groupes"][k].get("tickets"), R["groupes"][k].get("ev_cloture"))
        R["apparie"] = {f"{x} vs {y}": slot_paired(UU, G[x], G[y], a, b) for x, y in pairs}
        for lo_, hi_ in ((2.0, 2.3), (2.3, 3.0), (3.0, 5.0)):
            R["apparie"][f"A vs B, cote {lo_}–{hi_}, chance maximale"] = slot_paired(UU, G["A_p"].with_(lo=lo_, hi=hi_), G["B_p"].with_(lo=lo_, hi=hi_), a, b)
        Hh = holm({k: v["p_second_meilleur"] for k, v in R["apparie"].items() if v})
        for k in Hh:
            R["apparie"][k]["holm"] = Hh[k]
        R["contre_tests"] = {k: counter(UU, G[k], a, b, Ts[k]) for k in ("A_ev", "B_ev", "C_ev", "B_p")}
        R["paliers"] = {k: {x: d["proba"] for x, d in sim.milestone_probs(Ts[k], paths=100_000, boot=30, seed=SEED).items()} for k in ("A_p", "A_ev", "B_p", "B_ev", "C_ev") if len(Ts[k]) > 20}
        R["bootstrap"] = {k: [sim.block_bootstrap(Ts[k], b_, 10_000, SEED, stationary=st_) for b_, st_ in ((5, False), (10, False), (10, True))] for k in ("A_ev", "B_ev", "C_ev")}
        for k, T in Ts.items():
            pd.DataFrame(T).assign(groupe=k, echantillon=lab).to_csv(f"{O}/tickets_{lab.split()[0]}_{k}.csv", index=False)
        res[lab] = R
    res["nb_configurations"] = {"groupes": len(G), "comparaisons_appariees_par_echantillon": len(pairs) + 3, "contre_tests_par_echantillon": "≈ 30 × 4 règles", "echantillons": 1 + len(samples)}
    res["secondes"] = round(time.time() - t0)
    json.dump(res, open(f"{O}/resultats.json", "w"), ensure_ascii=False, indent=1, default=str)
    say("fin", res["secondes"], "s")


if __name__ == "__main__":
    main()
