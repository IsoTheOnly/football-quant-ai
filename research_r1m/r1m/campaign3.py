"""Campagne 3 (finale) Road to 1 M€ : audit intégral, reproduction, mathématiques, événements rares, risque structurel,
validation sur données jamais consultées (I3, I4) gelée avant ouverture (out3/gel_campagne3.json).
Lancement : python -m r1m.campaign3 (depuis research_r1m/)."""
from __future__ import annotations
import glob, hashlib, json, math, os, time
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
from . import data, sim, campaign2 as c2
from .sim import Rule
from .probs import devig, block_boot_mean, holm

O = "out3"; os.makedirs(O, exist_ok=True)
SEED = 20261222
LOG = open(os.path.join(O, "journal.txt"), "a")
TEN = c2.NEW
SEVEN = {"E0": "PL", "E1": "ELC", "SP1": "PD", "I1": "SA", "D1": "BL1", "F1": "FL1", "N1": "DED"}


def say(*a):
    s = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a); print(s, flush=True); LOG.write(s + "\n"); LOG.flush()


def load(leagues, seasons, cache):
    old = (data.LEAGUES, data.SEASONS, data.ROLE)
    data.LEAGUES, data.SEASONS, data.ROLE = leagues, seasons, {s: "ind3" for s in seasons}
    try:
        return data.load(cache)
    finally:
        data.LEAGUES, data.SEASONS, data.ROLE = old


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


# =========================================================================== 1. audit et reproduction
def reproduce():
    R = {}
    m = pd.read_pickle("out/matches.pkl"); U = c2.universe(m)
    # campagne 1 : référence et champion, développement et test
    R1 = json.load(open("out/resultats.json")); cfg = json.load(open("out/config_gelee.json"))["regles_testees_en_2025_26"]
    for k in ["REF", "EV_shin_0.3"]:
        rule = Rule(**{a: (tuple(v) if isinstance(v, list) else v) for a, v in cfg[k].items() if a in Rule.__dataclass_fields__})
        for per, (a, b), pub in [("dev", ("2023-07-01", "2025-07-01"), R1["developpement"][k]), ("test", ("2025-07-01", "2026-07-01"), R1["test"][k])]:
            T, _ = sim.run(U, rule, a, b, seed=20261220)
            s = sim.ticket_stats(T)
            R[f"campagne1 {k} {per}"] = {"publie": [pub["tickets"], pub["ev_cloture"], pub["parcours"]["bilan_net"]], "rejoue": [s["tickets"], s["ev_cloture"], sim.parcours(T)["bilan_net"]]}
    # campagne 2 : six groupes, développement, I2
    R2 = json.load(open("out2/resultats.json")); G = c2.groups()
    mn = pd.read_pickle("out2/matches_nouveaux.pkl"); Un = c2.universe(mn)
    for lab, UU, a, b in [("dev", U, "2023-07-01", "2025-07-01"), ("I2 (10 autres championnats, 2023-26)", Un, "2023-07-01", "2026-07-01")]:
        for g, r in G.items():
            T, _ = sim.run(UU, r, a, b, seed=c2.SEED); s = sim.ticket_stats(T); pub = R2[lab]["groupes"][g]
            R[f"campagne2 {g} {lab.split()[0]}"] = {"publie": [pub["tickets"], pub["ev_cloture"], pub["parcours"]["bilan_net"]], "rejoue": [s["tickets"], s["ev_cloture"], sim.parcours(T)["bilan_net"]]}
    for k, v in R.items():
        v["identique"] = v["publie"][0] == v["rejoue"][0] and abs(v["publie"][1] - v["rejoue"][1]) < 1e-6 and abs(v["publie"][2] - v["rejoue"][2]) < 0.01
    # empreintes des sorties publiées
    files = sorted(glob.glob("out/*.json") + glob.glob("out2/*.json") + glob.glob("out/*.pdf") + glob.glob("out2/*.pdf"))
    return R, {os.path.basename(os.path.dirname(f)) + "/" + os.path.basename(f): sha(f) for f in files}, U, Un, m, mn


def beam_vs_exhaustive(U, rule, t0, t1, limit=400):
    """Contrôle de programmation : pour ≤ 2 sélections, la recherche en faisceau trouve-t-elle l'optimum exact ?"""
    a = int(pd.Timestamp(t0, tz="UTC").timestamp()); kos = U.ko[U.order]; same = diff = 0; gaps = []
    d = datetime.fromtimestamp(a, sim.UTC).astimezone(c2.PAR).date(); n = 0
    while n < limit:
        for hh in (9, 18):
            s = int(datetime(d.year, d.month, d.day, hh, 0, tzinfo=c2.PAR).timestamp())
            lo = np.searchsorted(kos, s + 1800, side="right"); hi = np.searchsorted(kos, s + 72 * 3600, side="right")
            idx = [j for j in U.order[lo:hi] if U.collect[j] <= s]
            for bk in rule.books:
                L = U.legs(idx, bk, rule)
                if not L:
                    continue
                t = sim.best_ticket(L, rule)
                score = (lambda T: (np.prod([x[4] for x in T]) * (np.prod([x[3] for x in T]) if rule.objective == "ev" else 1)) if T else -1)
                best = -1
                for i in range(len(L)):
                    if rule.min_legs <= 1 and L[i][3] >= rule.lo:
                        best = max(best, score([L[i]]))
                    if rule.max_legs >= 2:
                        for j in range(i + 1, len(L)):
                            if L[i][0] != L[j][0] and L[i][3] * L[j][3] >= rule.lo:
                                best = max(best, score([L[i], L[j]]))
                if best < 0 and not t:
                    continue
                n += 1; sc = score(t)
                if abs(sc - best) < 1e-12:
                    same += 1
                else:
                    diff += 1; gaps.append(best - sc)
        d += timedelta(days=1)
    return {"recherches": same + diff, "optimum_exact_trouve": same, "ecarts": diff, "ecart_moyen_objectif": float(np.mean(gaps)) if gaps else 0.0}


def exact_losses(T):
    """Correction d'une erreur de la campagne 2 : capital réellement perdu par ticket perdant (avec coffre)."""
    cap, rs, lost = 100.0, 0.0, []
    for t in T:
        if t["won"]:
            pay = cap * t["odds"]; ts = min(pay * 0.5, 400 - rs) if rs < 400 else 0.0; rs += ts; cap = pay - ts
        else:
            lost.append(cap); cap, rs = 100.0, 0.0
    return {"median": round(float(np.median(lost)), 2), "p90": round(float(np.quantile(lost, 0.9)), 2), "max": round(float(max(lost)), 2), "n": len(lost)} if lost else {}


def story_90k(mn):
    """Reconstruction du parcours monté à 90 414 € (I2, groupe B_ev, campagne 2)."""
    T = pd.read_csv("out2/tickets_I2_B_ev.csv").to_dict("records")
    cap, rs, runs, cur = 100.0, 0.0, [], []
    for t in T:
        rec = {"t": t["t"], "odds": t["odds"], "won": t["won"], "q": t["q_principale"], "p": t["p"], "mids": str(t["mids"]), "markets": t["markets"], "leg_odds": str(t["leg_odds"]), "cap_avant": cap, "coffre_avant": rs}
        if t["won"]:
            pay = cap * t["odds"]; ts = min(pay * 0.5, 400 - rs) if rs < 400 else 0.0; rs += ts; cap = pay - ts
        else:
            cap, rs = 100.0, 0.0
        rec["cap_apres"], rec["coffre_apres"] = cap, rs; cur.append(rec)
        if not t["won"]:
            runs.append(cur); cur = []
    if cur:
        runs.append(cur)
    best = max(runs, key=lambda R: max(x["cap_avant"] for x in R))
    mi = mn.set_index("mid")
    lab = {("1N2", "0"): "victoire domicile", ("1N2", "1"): "nul", ("1N2", "2"): "victoire extérieur", ("OU", "0"): "plus de 2,5 buts", ("OU", "1"): "moins de 2,5 buts"}
    rows = []
    for x in best:
        legs = []
        for mid, mk, lo in zip(x["mids"].split("+"), x["markets"].split("+"), x["leg_odds"].split("+")):
            r = mi.loc[int(mid)]; k = tuple(mk.split(":"))
            legs.append(f"{r.comp} {r.home} – {r.away} ({r.ko.strftime('%d/%m/%Y')}) : {lab.get(k, mk)} @ {lo}, score {int(r.fthg)}-{int(r.ftag)}")
        rows.append({"date": datetime.utcfromtimestamp(x["t"]).strftime("%d/%m/%Y %H:%M"), "selections": legs, "cote": round(x["odds"], 2), "chance_cloture": round(x["q"], 4) if np.isfinite(x["q"]) else None,
                     "resultat": "gagné" if x["won"] else "perdu", "capital_avant": round(x["cap_avant"], 2), "capital_apres": round(x["cap_apres"], 2), "coffre_apres": round(x["coffre_apres"], 2)})
    wins = [x for x in best if x["won"]]
    pq = float(np.prod([x["q"] for x in wins])); n_runs = sum(1 for t in T if not t["won"]) + 1
    return {"tickets": rows, "gains": len(wins), "proba_de_cette_serie": pq, "parcours_dans_l_echantillon": n_runs, "esperance_nombre_de_series_aussi_rares": round(pq * n_runs, 3),
            "cotes_gagnees": [round(x["odds"], 2) for x in wins]}


# =========================================================================== 2. mathématiques
def n_wins(o, X, start=100.0, cap_safe=400.0, share=0.5, safe=True):
    c, s, n = start, 0.0, 0
    while c < X and n < 10_000:
        pay = c * o; ts = min(pay * share, cap_safe - s) if (safe and s < cap_safe) else 0.0; s += ts; c = pay - ts; n += 1
    return n


def math_results():
    M = {}
    # Théorème 1 (borne de surmartingale) vérifié numériquement : P(atteindre X) = q^n(X) ≤ 100/X quand q·o ≤ 1
    rows = []
    for o in (2.0, 2.5, 3.0, 4.0, 5.0, 8.0):
        for e in (0.0, -0.03):
            q = (1 + e) / o
            for X in (1000, 10000, 1e6):
                n = n_wins(o, X); P = q ** n
                rows.append({"cote": o, "esperance": e, "palier": X, "gains": n, "proba": P, "borne_100_sur_X": 100 / X, "borne_respectee": P <= 100 / X + 1e-15,
                             "sans_coffre_gains": n_wins(o, X, safe=False), "sans_coffre_proba": q ** n_wins(o, X, safe=False), "injection_moyenne_pour_1_succes": 100 / P})
    M["table"] = rows
    M["borne_violee"] = sum(not r["borne_respectee"] for r in rows)
    # Monte-Carlo naïf contre analytique (paliers modérés), tickets indépendants à chance et cote constantes
    rng = np.random.default_rng(SEED); mc = []
    for o, q in ((2.0, 0.4835), (3.0, 0.3223)):
        L = rng.geometric(1 - q, 2_000_000) - 1  # nombre de gains avant la première perte
        for X in (500, 1000, 5000, 10000):
            n = n_wins(o, X); emp = float(np.mean(L >= n)); se = math.sqrt(emp * (1 - emp) / len(L))
            mc.append({"cote": o, "chance": q, "palier": X, "gains": n, "analytique": q ** n, "monte_carlo": emp, "ic95": [emp - 1.96 * se, emp + 1.96 * se]})
    M["monte_carlo"] = mc
    # espérance du bilan par parcours (tickets constants) : E[profit] = e × E[mises du parcours]
    ex = []
    for o, e in ((2.0, -0.033), (2.7, -0.012), (5.0, -0.02)):
        q = (1 + e) / o; c, s, stake, Pk, Es = 100.0, 0.0, 0.0, 1.0, 0.0
        for k in range(200):
            Es += Pk * c; pay = c * o; ts = min(pay * 0.5, 400 - s) if s < 400 else 0.0; s += ts; c = pay - ts; Pk *= q
            if c >= 1e6:
                break
        ex.append({"cote": o, "esperance_ticket": e, "mises_moyennes_par_parcours": round(Es, 2), "bilan_moyen_par_parcours": round(e * Es, 2), "bilan_moyen_pour_100_injectes": round(e * Es, 2)})
    M["esperance_par_parcours"] = ex
    # optimum théorique de cote à espérance fixée (pas de 0,01, cote 2–20)
    opt = {}
    for e in (0.0, -0.02, -0.05):
        best = max(((o, ((1 + e) / o) ** n_wins(o, 1e6)) for o in np.round(np.arange(2.0, 20.0, 0.01), 2)), key=lambda x: x[1])
        opt[f"{e:+.0%}"] = {"cote": best[0], "un_sur": round(1 / best[1]), "cote2_un_sur": round(1 / (((1 + e) / 2) ** n_wins(2.0, 1e6)))}
    M["optimum_cote"] = opt
    return M


# =========================================================================== 3. événements rares
def rare_events(pools, observed):
    """pools : {nom: tickets} ; observed : {nom: (parcours, {palier: franchissements})}."""
    out = {}
    for name, T in pools.items():
        df = pd.DataFrame(T); df = df[np.isfinite(df.q_principale)]
        q, o, w = df.q_principale.to_numpy(), df.odds.to_numpy(), df.won.to_numpy().astype(float)
        r = {"tickets": len(df)}
        qm, og = float(q.mean()), float(np.exp(np.log(o).mean()))
        r["analytique_constant"] = {str(X): qm ** n_wins(og, X) for X in sim.MILESTONES}
        mp = sim.milestone_probs(T, paths=100_000, boot=50, seed=SEED)
        r["simulation_conditionnelle"] = {X: {"p": v["proba"], "ic": v["ic95"]} for X, v in mp.items()}
        # dépendance temporelle : chance après un gain / après une perte (résidus)
        res = w - q; after_win = res[1:][w[:-1] == 1]; after_loss = res[1:][w[:-1] == 0]
        ratio = float((w[1:][w[:-1] == 1].mean()) / max(1e-9, q[1:][w[:-1] == 1].mean())) if (w[:-1] == 1).any() else 1.0
        r["markov"] = {"ratio_apres_gain": round(ratio, 3), "residu_apres_gain": round(float(after_win.mean()), 4), "residu_apres_perte": round(float(after_loss.mean()), 4),
                       "palier_1M_si_ratio_applique": mp["1000000"]["proba"] * ratio ** max(0, (mp["1000000"]["gains_necessaires_median"] or n_wins(og, 1e6)) - 1)}
        # incertitude des probabilités : calibration observée gains/attendus, IC binomial → facteur sur q
        cal = w.sum() / q.sum(); se = math.sqrt(max(1e-9, (q * (1 - q)).sum())) / q.sum()
        nmed = mp["1000000"]["gains_necessaires_median"] or n_wins(og, 1e6)
        r["incertitude_probabilites"] = {"calibration_gains_sur_attendus": round(cal, 3), "ic95": [round(cal - 1.96 * se, 3), round(cal + 1.96 * se, 3)],
                                         "palier_1M_bas": mp["1000000"]["proba"] * max(0.0, cal - 1.96 * se) ** nmed, "palier_1M_haut": mp["1000000"]["proba"] * (cal + 1.96 * se) ** nmed}
        r["degradation"] = {"chance −2 %": mp["1000000"]["proba"] * 0.98 ** nmed, "chance −5 %": mp["1000000"]["proba"] * 0.95 ** nmed}
        # bootstrap en blocs de la séquence historique : fréquence par parcours de franchissement (observable seulement pour les paliers modérés)
        bb = sim.block_bootstrap(T, 10, 5000, SEED)
        r["bootstrap_blocs"] = bb["proba_palier_sur_la_periode"]
        out[name] = r
    # V5 : prédiction du nombre de parcours franchissant 500 / 1 000 / 5 000 € contre l'observé, toutes règles et échantillons cumulés
    pred = {X: 0.0 for X in (500, 1000, 5000)}; obs = {X: 0 for X in (500, 1000, 5000)}
    for name, (nruns, hits) in observed.items():
        mp = out.get(name, {}).get("simulation_conditionnelle")
        if not mp:
            continue
        for X in pred:
            pred[X] += nruns * mp[str(X)]["p"]; obs[X] += hits.get(str(X), hits.get(X, 0))
    from scipy.stats import poisson
    v5 = {}
    for X in pred:
        lo, hi = poisson.ppf(0.025, pred[X]), poisson.ppf(0.975, pred[X])
        v5[str(X)] = {"predit": round(pred[X], 1), "observe": obs[X], "intervalle_poisson_95": [int(lo), int(hi)], "compatible": bool(lo <= obs[X] <= hi)}
    return out, v5


# =========================================================================== 4. risque structurel
def structural_risk(pool, label):
    df = pd.DataFrame(pool); df = df[np.isfinite(df.q_principale)]
    q, o = df.q_principale.to_numpy(), df.odds.to_numpy()
    def P1M_and_net(qv, ov, safe=True, share=0.5, paths=60_000, seed=1):
        rng = np.random.default_rng(seed)
        cap = np.full(paths, 100.0); rs = np.zeros(paths); w = np.ones(paths); hit = np.zeros(paths); stake = np.zeros(paths); alive = np.ones(paths)
        for _ in range(60):
            j = rng.integers(0, len(qv), paths)
            stake += alive * cap  # mises espérées : pondérées par la chance d'être encore en vie
            pay = cap * ov[j]; ts = np.where(safe & (rs < 400), np.minimum(pay * share, 400 - rs), 0.0); rs += ts; cap = pay - ts
            alive = alive * qv[j]; w = w * qv[j]
            new = (cap >= 1e6) & (hit == 0); hit[new] = w[new]
        e = float(np.mean(qv * ov) - 1)
        return float(hit.mean()), e, float(stake.mean())
    S = {}
    base = P1M_and_net(q, o)
    S["règles actuelles"] = base
    S["sans coffre (réinvestissement intégral)"] = P1M_and_net(q, o, safe=False)
    S["coffre à 100 % du retour jusqu'à 400 €"] = P1M_and_net(q, o, share=1.0)
    S["sans marge (cotes justes)"] = P1M_and_net(q, 1 / q)
    S["chances surestimées de 3 % (calibration)"] = P1M_and_net(q * 0.97, o)
    S["cotes −5 % (marges françaises)"] = P1M_and_net(q, o * 0.95)
    out = {}
    for k, (p, e, st) in S.items():
        out[k] = {"proba_1M_par_parcours": p, "un_sur": round(1 / p) if p > 0 else None, "esperance_ticket": round(e, 4), "mises_moyennes_par_parcours": round(st, 1),
                  "bilan_moyen_par_parcours": round(e * st, 1), "injection_moyenne_avant_succes": round(100 / p) if p > 0 else None}
    return out


# =========================================================================== 5. nouvelles données
def load_new_closing():
    rows = []
    for f in sorted(glob.glob("cache3/new_*.csv")):
        d = pd.read_csv(f, encoding="utf-8-sig", on_bad_lines="skip")
        d = d[d.Home.notna() & d.Res.isin(["H", "D", "A"])]
        for c in ["PSCH", "PSCD", "PSCA", "B365CH", "B365CD", "B365CA", "AvgCH", "AvgCD", "AvgCA", "HG", "AG"]:
            d[c] = pd.to_numeric(d.get(c), errors="coerce")
        d["comp"] = os.path.basename(f)[4:7]; d["date"] = pd.to_datetime(d.Date, dayfirst=True, errors="coerce"); rows.append(d)
    d = pd.concat(rows, ignore_index=True)
    d = d[d.date >= "2012-01-01"]
    return d


def closing_universe(d, pairs_per_day=60, seed=0):
    """I4 : décision au coup d'envoi ; probabilités et référence = Pinnacle à la clôture ; jugement = résultat réalisé."""
    rng = np.random.default_rng(seed)
    ps = devig(d[["PSCH", "PSCD", "PSCA"]].to_numpy()); bo = d[["B365CH", "B365CD", "B365CA"]].to_numpy(); res = d.Res.map({"H": 0, "D": 1, "A": 2}).to_numpy()
    ok = np.all(np.isfinite(ps), 1) & np.all(np.isfinite(bo), 1)
    legs = []
    for i in np.where(ok)[0]:
        for k in range(3):
            legs.append((i, d.date.iloc[i], d.comp.iloc[i], bo[i, k], ps[i, k], res[i] == k, (1 / bo[i]).sum() - 1))
    L = pd.DataFrame(legs, columns=["i", "date", "comp", "odds", "q", "won", "margin"])
    singles = L.assign(n=1, ev=L.odds * L.q - 1, edge=L.odds * L.q - 1)
    dbl = []
    for dt, g in L.groupby("date"):
        if g.i.nunique() < 2:
            continue
        a = g.to_numpy()
        for _ in range(pairs_per_day):
            x, y = rng.choice(len(a), 2, replace=False)
            if a[x][0] == a[y][0]:
                continue
            dbl.append({"date": dt, "n": 2, "odds": a[x][3] * a[y][3], "q": a[x][4] * a[y][4], "won": bool(a[x][5] and a[y][5]), "margin": (1 + a[x][6]) * (1 + a[y][6]) - 1,
                        "same_comp": a[x][2] == a[y][2], "q1": a[x][4], "q2": a[y][4], "w1": bool(a[x][5]), "w2": bool(a[y][5])})
    D = pd.DataFrame(dbl); D["ev"] = D.odds * D.q - 1
    U = pd.concat([singles[["date", "n", "odds", "q", "won", "margin", "ev"]], D], ignore_index=True)
    U["week"] = pd.to_datetime(U.date).dt.strftime("%G-%V"); U["roi"] = np.where(U.won, U.odds - 1, -1.0)
    return U


def summarize_closing(U):
    out = {}
    for lab, s in [("simples", U[U.n == 1]), ("doubles", U[U.n == 2]), ("simples cote 2–10", U[(U.n == 1) & (U.odds >= 2) & (U.odds <= 10)]), ("doubles cote 2–10", U[(U.n == 2) & (U.odds >= 2) & (U.odds <= 10)]),
                   ("bons prix : simples à cote ≥ cote juste Pinnacle (clôture)", U[(U.n == 1) & (U.ev >= 0)]), ("bons prix, cote 2–10", U[(U.n == 1) & (U.ev >= 0) & (U.odds >= 2) & (U.odds <= 10)])]:
        if len(s) < 30:
            out[lab] = {"n": len(s)}; continue
        mu, lo, hi, _ = block_boot_mean(s.roi.to_numpy(), s.week.to_numpy(), reps=800, seed=7)
        out[lab] = {"n": len(s), "esperance_annoncee": round(float(s.ev.mean()), 4), "rendement_realise": round(mu, 4), "ic95": [round(lo, 4), round(hi, 4)], "taux": round(float(s.won.mean()), 4), "attendu": round(float(s.q.mean()), 4)}
    dd = U[U.n == 2]
    out["dependance"] = {"observe_sur_attendu": round(float(dd.won.sum() / dd.q.sum()), 4), "meme_championnat": round(float(dd[dd.same_comp == True].won.sum() / dd[dd.same_comp == True].q.sum()), 4)}
    return out


def sample_eval(UU, a, b, lab, G, edge_rule):
    R = {}
    cu = c2.candidate_universe(UU, a, b, seed=SEED)
    R["univers"] = {"simples": int((cu.n == 1).sum()), "doubles": int((cu.n == 2).sum())}
    R["structure"] = c2.structural(cu); R["dependance"] = c2.dependence(cu); R["calibration"] = c2.calibration(cu)
    R["groupes"], Ts = {}, {}
    for k, r in list(G.items()) + [("BONS_PRIX", edge_rule)]:
        R["groupes"][k], Ts[k] = c2.summarize(UU, r, a, b)
        if Ts[k]:
            R["groupes"][k]["pertes_exactes"] = exact_losses(Ts[k])
        say(lab, k, R["groupes"][k].get("tickets"), R["groupes"][k].get("ev_cloture"))
    R["apparie"] = {f"{x} vs {y}": c2.slot_paired(UU, G[x], G[y], a, b) for x, y in [("A_p", "B_p"), ("A_ev", "B_ev")]}
    for lo_, hi_ in ((2.0, 2.3), (2.3, 3.0), (3.0, 5.0)):
        R["apparie"][f"A vs B, cote {lo_}–{hi_}"] = c2.slot_paired(UU, G["A_p"].with_(lo=lo_, hi=hi_), G["B_p"].with_(lo=lo_, hi=hi_), a, b)
    return R, Ts


BIG = {"PL", "ELC", "PD", "SA", "BL1", "FL1", "DED"}
REFS = ["pinnacle", "consensus_hors_pinnacle", "consensus_robuste"]


def supplements(res, U, Un):
    """Analyses ajoutées après lecture des résultats gelés (signalées comme non prévues au gel) :
    robustesse de l'espérance positive observée sur I3, réplication de la règle « bons prix » sur les échantillons antérieurs, méta-analyse, puissance."""
    from scipy.stats import chi2
    S = {}
    rob = {}
    for g in ("A_ev", "B_ev", "C_ev", "BONS_PRIX", "A_p", "B_p"):
        d = pd.read_csv(f"{O}/tickets_I3_{g}.csv")
        rob[g] = {"par_reference": {r: round(float(np.nanmean(d["q_" + r] * d.odds - 1)), 4) for r in REFS},
                  "par_saison": {str(k): round(float(v), 4) for k, v in (d.q_principale * d.odds - 1).groupby(d.season).mean().items()},
                  "par_bookmaker": {k: [int(len(x)), round(float((x.q_principale * x.odds - 1).mean()), 4)] for k, x in d.groupby("book")}}
    S["robustesse_I3"] = rob
    edge = Rule("BONS_PRIX", "Bons prix", edge_min=0.0, pmin=0.3)
    rep, frames = {}, [pd.read_csv(f"{O}/tickets_I3_BONS_PRIX.csv").assign(lab="I3")]
    for lab, UU, a, b in [("I1", U, "2021-07-01", "2023-07-01"), ("dev", U, "2023-07-01", "2025-07-01"), ("I2", Un, "2023-07-01", "2026-07-01"), ("test", U, "2025-07-01", "2026-07-01")]:
        T, _ = sim.run(UU, edge, a, b, seed=c2.SEED)
        s_ = sim.ticket_stats(T); p_ = sim.parcours(T); d = pd.DataFrame(T)
        rep[lab] = {k: s_[k] for k in ("tickets", "taux", "taux_attendu_reference", "cote_moy", "ev_cloture", "ev_cloture_ic95", "rendement_moyen_par_ticket", "rendement_ic95")} | {
            "par_reference": {r: round(float(np.nanmean(d["q_" + r] * d.odds - 1)), 4) for r in REFS}, "bilan_net": p_["bilan_net"], "capital_max": p_["capital_max"]}
        d.to_csv(f"{O}/tickets_complementaire_BONS_PRIX_{lab}.csv", index=False); frames.append(d.assign(lab=lab))
    S["bons_prix_replication"] = rep
    D = pd.concat(frames, ignore_index=True); D["ev"] = D.q_principale * D.odds - 1; D["roi"] = np.where(D.won, D.odds - 1, -1.0)
    g = D.groupby(["lab", "season"]).ev.agg(["count", "mean", "sem"])
    w = 1 / g["sem"] ** 2; fe = float((g["mean"] * w).sum() / w.sum()); Q = float(((g["mean"] - fe) ** 2 * w).sum()); k = len(g)
    tau2 = max(0.0, (Q - (k - 1)) / float(w.sum() - (w ** 2).sum() / w.sum())); wr = 1 / (g["sem"] ** 2 + tau2)
    re = float((g["mean"] * wr).sum() / wr.sum()); se = float(np.sqrt(1 / wr.sum()))
    S["bons_prix_meta"] = {"strates": {f"{a} {b}": [int(r["count"]), round(float(r["mean"]), 4), round(float(r["sem"]), 4)] for (a, b), r in g.iterrows()},
                           "effet_fixe": round(fe, 4), "Q": round(Q, 2), "k": k, "p_heterogeneite": round(float(1 - chi2.cdf(Q, k - 1)), 4), "tau": round(float(np.sqrt(tau2)), 4),
                           "effets_aleatoires": round(re, 4), "ic95": [round(re - 1.96 * se, 4), round(re + 1.96 * se, 4)],
                           "intervalle_de_prediction_nouvelle_saison": [round(re - 1.96 * float(np.sqrt(se ** 2 + tau2)), 4), round(re + 1.96 * float(np.sqrt(se ** 2 + tau2)), 4)],
                           "tickets": int(len(D)), "rendement_realise": round(float(D.roi.mean()), 4), "rendement_realise_erreur_type": round(float(D.roi.std() / np.sqrt(len(D))), 4),
                           "ecart_type_par_ticket": round(float(D.roi.std()), 3),
                           "tickets_necessaires_pour_detecter_l_effet_en_gains_reels": int((2.8 * D.roi.std() / max(1e-9, re)) ** 2)}
    mp = sim.milestone_probs(pd.read_csv(f"{O}/tickets_I3_BONS_PRIX.csv").to_dict("records"), paths=100_000, boot=50, seed=SEED)
    S["bons_prix_paliers_I3"] = {X: {"p": v["proba"], "ic": v["ic95"]} for X, v in mp.items()}
    res["complements"] = S


def main():
    t0 = time.time(); res = {"gel_sha256": open(f"{O}/gel_campagne3.sha256").read().split()[0]}
    say("reproduction")
    rep, hashes, U, Un, m, mn = reproduce(); res["reproduction"] = rep; res["empreintes_sorties_publiees"] = hashes
    G = c2.groups()
    res["controle_recherche"] = {k: beam_vs_exhaustive(U, G[k], "2023-08-01", "2025-06-01") for k in ("B_p", "B_ev", "C_ev")}
    res["pertes_campagne2_corrigees"] = {}
    for f in sorted(glob.glob("out2/tickets_*_*.csv")):
        k = os.path.basename(f)[8:-4]; res["pertes_campagne2_corrigees"][k] = exact_losses(pd.read_csv(f).to_dict("records"))
    say("parcours 90 414 €"); res["parcours_90k"] = story_90k(mn)
    say("mathématiques"); res["mathematiques"] = math_results()
    # ------------------------------------------------ nouvelles données (gelées avant)
    edge = Rule("BONS_PRIX", "Bons prix : chaque sélection à cote ≥ cote juste Pinnacle (campagne 1, ABST_EDGE_0.0)", edge_min=0.0, pmin=0.3)
    say("I3 : chargement")
    m3a = load(SEVEN, ["1920", "2021"], "cache3"); m3b = load(TEN, ["1920", "2021", "2122", "2223"], "cache3")
    m3 = pd.concat([m3a, m3b], ignore_index=True).sort_values("ko").reset_index(drop=True); m3["mid"] = np.arange(len(m3))
    from . import audit as A
    res["audit_I3"] = {k: v for k, v in A.run(m3).items() if k in ("matchs", "resultat_manquant", "doublons", "incoherences_score_resultat")}
    U3 = c2.universe(m3)
    res["I3"], T3 = sample_eval(U3, "2019-07-01", "2023-07-01", "I3", G, edge)
    for k, T in T3.items():
        pd.DataFrame(T).assign(groupe=k).to_csv(f"{O}/tickets_I3_{k}.csv", index=False)
    say("I4 : clôture hors Europe")
    d4 = load_new_closing(); U4 = closing_universe(d4, seed=SEED); res["I4"] = {"matchs": int(len(d4)), "periode": [str(d4.date.min().date()), str(d4.date.max().date())], **summarize_closing(U4)}
    # ------------------------------------------------ V2 Holm, V1, V6
    pv = {k: 1 - v["p_second_meilleur"] for k, v in res["I3"]["apparie"].items() if v}
    res["V2_holm"] = holm(pv)
    # ------------------------------------------------ événements rares (pools : toutes données hors développement)
    pools, observed = {}, {}
    def addpool(name, T):
        pools[name] = T; p = sim.parcours(T); observed[name] = (p["parcours"], p["paliers_observes"])
    for g in ("A_p", "A_ev", "B_p", "B_ev", "C_ev"):
        for f, lab in [(f"out2/tickets_I1_{g}.csv", "I1"), (f"out2/tickets_I2_{g}.csv", "I2"), (f"{O}/tickets_I3_{g}.csv", "I3")]:
            if os.path.exists(f):
                addpool(f"{g} {lab}", pd.read_csv(f).to_dict("records"))
    say("événements rares")
    res["evenements_rares"], res["V5"] = rare_events(pools, observed)
    say("risque structurel")
    res["risque_structurel"] = {g: structural_risk(pd.concat([pd.read_csv(f) for f in glob.glob(f"out2/tickets_I[12]_{g}.csv") + glob.glob(f"{O}/tickets_I3_{g}.csv")]).to_dict("records"), g) for g in ("A_p", "A_ev", "B_ev")}
    say("compléments"); supplements(res, U, Un)
    res["secondes"] = round(time.time() - t0)
    json.dump(res, open(f"{O}/resultats.json", "w"), ensure_ascii=False, indent=1, default=str)
    say("fin", res["secondes"], "s")


if __name__ == "__main__":
    main()
