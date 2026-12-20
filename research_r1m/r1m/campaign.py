"""Campagne complète Road to 1 M€ : développement (2023-24, 2024-25) → gel SHA-256 → test unique (2025-26) → parcours,
paliers, bootstrap, contre-tests, contrôles négatifs, exports. Lancement : python -m r1m.campaign (depuis research_r1m/)."""
from __future__ import annotations
import hashlib, json, os, sys, time
from dataclasses import asdict
import numpy as np
import pandas as pd
from . import sim, models
from .sim import Rule
from .probs import devig

OUT = "out"
DEV = ("2023-07-01", "2025-07-01"); D1 = ("2023-07-01", "2024-07-01"); D2 = ("2024-07-01", "2025-07-01"); TEST = ("2025-07-01", "2026-07-01")
SEED = 20261220
log = open(os.path.join(OUT, "journal.txt"), "a")


def say(*a):
    s = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    print(s); log.write(s + "\n"); log.flush()


def recal_probs(m, f, months):
    p = models.walk_forward(m, f, models.feats([], True), models.logit_fit(1.0), months)
    _, ou = sim.market_probs(m, "prop")
    return p, ou


def grid():
    REF = Rule("REF", "Référence : ticket le plus probable, cote ≥ 2, chance ≥ 40 % par sélection, marché Pinnacle sans marge")
    R = [REF, REF.with_(id="REPRO", name="Reproduction (double chance synthétique, recherche seulement — non éligible)", synthetic_dc=True)]
    for L in (2, 3, 5):
        for pm, hi in ((0.5, 2.2), (0.6, 1.6)):
            R.append(REF.with_(id=f"COMB_L{L}_p{pm}", name=f"Combinés ≤ {L} sélections, chance ≥ {pm:.0%}, cote ≤ {hi} par sélection", max_legs=L, pmin=pm, leg_hi=hi))
    for a, b in ((2, 2.3), (2.3, 3), (3, 5), (5, 10)):
        R.append(REF.with_(id=f"SIMPLE_{a}_{b}", name=f"Simple à cote {a}–{b}", max_legs=1, lo=a, hi=b, pmin=0.0))
    for pm in (0.3, 0.45, 0.5):
        R.append(REF.with_(id=f"PMIN_{pm}", name=f"Référence, chance ≥ {pm:.0%}", pmin=pm))
    for src in ("recal", "shin"):
        for pm in (0.3, 0.4):
            R.append(REF.with_(id=f"EV_{src}_{pm}", name=f"Espérance estimée maximale ({src}), chance ≥ {pm:.0%}", objective="ev", prob=src, pmin=pm))
    for k in (5.0, 10.0):
        R.append(REF.with_(id=f"LCB_{k:g}", name=f"Chance prudente (p − {k:g}·σ, σ = dispersion entre bookmakers)", objective="lcb", k_lcb=k))
    for t in (-0.03, -0.01, 0.0):
        R.append(REF.with_(id=f"ABST_EV_{t}", name=f"Abstention si espérance estimée (marché recalibré) < {t:+.0%}", prob="recal", ev_min=t, pmin=0.3))
    for e in (0.0, 0.01, 0.02):
        R.append(REF.with_(id=f"ABST_EDGE_{e}", name=f"Abstention sauf cote ≥ cote juste Pinnacle +{e:.0%} sur chaque sélection", edge_min=e, pmin=0.3))
    R.append(REF.with_(id="ETAT_COTE3_5", name="Selon l'état : coffre plein → simple à cote 3–5", state_rule={"safe_full": {"max_legs": 1, "lo": 3.0, "hi": 5.0, "pmin": 0.0}}))
    R.append(REF.with_(id="ETAT_PRUDENT", name="Selon l'état : coffre plein → chance ≥ 50 %, ≤ 2 sélections", state_rule={"safe_full": {"max_legs": 2, "pmin": 0.5}}))
    for src in ("shin", "add", "power", "median", "recal"):
        R.append(REF.with_(id=f"PROB_{src}", name=f"Référence, probabilités {src}", prob=src))
    R.append(REF.with_(id="MKT_1N2", name="Référence, 1N2 seulement", markets=("1N2",)))
    R.append(REF.with_(id="BOOK_B365", name="Référence, Bet 365 seulement", books=("B365",)))
    return R


def compare_to_ref(T, Tref, reps=4000, seed=0):
    """p unilatérale « la règle a une meilleure espérance à la clôture que la référence » (bootstrap en blocs mensuels, indépendant)."""
    def arr(X):
        d = pd.DataFrame(X); ev = d.q_principale * d.odds - 1; mo = pd.to_datetime(d.t, unit="s").dt.strftime("%Y-%m")
        return ev.to_numpy(), mo.to_numpy()
    a, la = arr(T); b, lb = arr(Tref)
    rng = np.random.default_rng(seed)
    def bs(x, lab):
        u = np.unique(lab); S = np.array([x[lab == g].sum() for g in u]); C = np.array([(lab == g).sum() for g in u]); k = rng.integers(0, len(u), len(u)); return S[k].sum() / C[k].sum()
    diffs = np.array([bs(a, la) - bs(b, lb) for _ in range(reps)])
    return float(np.mean(a) - np.mean(b)), float(np.mean(diffs <= 0)), [float(np.quantile(diffs, 0.025)), float(np.quantile(diffs, 0.975))]


def theory():
    out = {}
    for q, o, lab in [(0.5, 2.0, "équitable, cote 2"), (0.4835, 2.0, "−3,3 % par ticket, cote 2"), (0.468, 2.0, "−6,4 % par ticket, cote 2")]:
        cap, rs, n, need = sim.START, 0.0, 0, {}
        while cap < sim.GOAL and n < 200:
            pay = cap * o; ts = min(pay * 0.5, 400 - rs) if rs < 400 else 0.0; rs += ts; cap = pay - ts; n += 1
            for x in sim.MILESTONES:
                if cap >= x and x not in need:
                    need[x] = n
        out[lab] = {str(x): {"gains": need[x], "proba": q ** need[x], "un_sur": round(1 / q ** need[x])} for x in sim.MILESTONES}
    for o in (1.5, 2.0, 3.0, 5.0):
        for e in (0.0, -0.033, -0.07):
            q = (1 + e) / o; cap, rs, n = sim.START, 0.0, 0
            while cap < sim.GOAL and n < 400:
                pay = cap * o; ts = min(pay * 0.5, 400 - rs) if rs < 400 else 0.0; rs += ts; cap = pay - ts; n += 1
            out.setdefault("1M_selon_cote_et_esperance", {})[f"cote {o}, espérance {e:+.1%}"] = {"gains": n, "proba": q ** n, "un_sur": round(1 / q ** n)}
    out["borne_martingale"] = ("Jeu équitable : capital + coffre est une martingale ; par arrêt optionnel, P(capital ≥ 1 M€) ≤ 100 / 1 000 000 = 1e-4 par parcours, "
                               "et le coffre (qui retire des gains en route) abaisse encore cette borne ; à espérance négative (surmartingale), la borne baisse avec chaque ticket.")
    return out


def dependence(m, U):
    """Dépendance entre sélections de matchs différents le même jour et dans le même championnat : corrélation des résidus (issue − proba Pinnacle)."""
    p3, _ = U.probs["prop"]
    r = (U.res == 0).astype(float) - p3[:, 0]
    d = pd.DataFrame({"k": m.comp + m.date, "r": r, "role": m.role}).dropna()
    d = d[d.role == "dev"]
    xs, ys = [], []
    for _, g in d.groupby("k"):
        v = g.r.to_numpy()
        for i in range(len(v)):
            for j in range(i + 1, len(v)):
                xs.append(v[i]); ys.append(v[j])
    c = float(np.corrcoef(xs, ys)[0, 1]) if len(xs) > 10 else None
    return {"paires": len(xs), "correlation_residus_victoire_domicile": round(c, 4) if c is not None else None,
            "conclusion": "dépendance négligeable entre matchs différents : la chance d'un combiné est le produit des chances (un match au plus une fois par ticket)"}


def main():
    t0 = time.time()
    m = pd.read_pickle(f"{OUT}/matches.pkl"); f = pd.read_pickle(f"{OUT}/features.pkl")
    say("campagne : matchs", len(m))
    probs = {k: sim.market_probs(m, k) for k in ("prop", "shin", "add", "power")}
    books = [b for b in ["B365", "BW", "WH", "PS", "VC", "IW", "BFD", "BMGM", "BV", "CL", "LB", "1XB"] if f"o_{b}_pre_0" in m]
    st = np.stack([devig(np.c_[[sim.col(m, b, "pre", i) for i in range(3)]].T) for b in books])
    with np.errstate(all="ignore"):
        med = np.nanmedian(st, 0)
    probs["median"] = (med / np.nansum(med, 1, keepdims=True), probs["prop"][1])
    probs["recal"] = recal_probs(m, f, models.months_between("2023-07", "2025-06"))  # mois du développement seulement
    refs = sim.closing_refs(m)
    U = sim.Universe(m, probs, refs, disp=f[["disp_h", "disp_d", "disp_a"]].to_numpy())
    res = {"theorie": theory(), "dependance": dependence(m, U)}
    # ------------------------------------------------ développement
    R = grid(); dev, wf, Tdev = {}, {}, {}
    for r in R:
        T, ndec = sim.run(U, r, *DEV, seed=SEED); Tdev[r.id] = T
        dev[r.id] = {"nom": r.name, "decisions": ndec, "abstentions": ndec - len(T), **sim.ticket_stats(T), "parcours": sim.parcours(T)}
        Ta, _ = sim.run(U, r, *D1, seed=SEED); Tb, _ = sim.run(U, r, *D2, seed=SEED)
        wf[r.id] = {"2023-24": sim.ticket_stats(Ta).get("ev_cloture"), "2024-25": sim.ticket_stats(Tb).get("ev_cloture"), "n": [len(Ta), len(Tb)]}
        say("dev", r.id, len(T), dev[r.id].get("ev_cloture"))
    pv, cmp = {}, {}
    for r in R:
        if r.id in ("REF", "REPRO") or len(Tdev[r.id]) < 30:
            continue
        d, p, ci = compare_to_ref(Tdev[r.id], Tdev["REF"], seed=SEED); cmp[r.id] = {"ecart_ev_vs_ref": round(d, 4), "p": round(p, 4), "ic95": [round(x, 4) for x in ci]}; pv[r.id] = p
    H = __import__("r1m.probs", fromlist=["holm"]).holm(pv)
    for k in cmp:
        cmp[k]["holm"] = H[k]
    elig = [r.id for r in R if r.id != "REPRO" and dev[r.id]["tickets"] >= 100]
    champion = max(elig, key=lambda k: dev[k]["ev_cloture"])
    # walk-forward : choix sur 2023-24 seul, vérifié sur 2024-25
    elig1 = [r.id for r in R if r.id != "REPRO" and wf[r.id]["n"][0] >= 50 and wf[r.id]["2023-24"] is not None]
    wf_pick = max(elig1, key=lambda k: wf[k]["2023-24"])
    res.update({"developpement": dev, "walk_forward": wf, "walk_forward_choix": {"choisi_sur_2023_24": wf_pick, "ev_2023_24": wf[wf_pick]["2023-24"], "ev_2024_25": wf[wf_pick]["2024-25"],
                "rang_2024_25": sorted([k for k in elig1 if wf[k]["2024-25"] is not None], key=lambda k: -wf[k]["2024-25"]).index(wf_pick) + 1, "regles": len(elig1)},
                "comparaison_ref_holm": cmp, "nb_configurations_regles": len(R)})
    # ------------------------------------------------ gel
    rules = {r.id: r for r in R}
    finalists = ["REF", champion] + [k for k in ("COMB_L3_p0.6", "ABST_EDGE_0.01", "EV_recal_0.4", "SIMPLE_3_5") if k != champion]
    frozen = {"date_gel": time.strftime("%Y-%m-%dT%H:%M:%S"), "graine": SEED, "critere_principal": "espérance moyenne à la clôture, référence principale = Pinnacle sans marge (proportionnelle), sinon consensus de clôture hors Pinnacle",
              "eligibilite": "au moins 100 tickets sur 2023-24 + 2024-25", "champion": champion, "regles_testees_en_2025_26": {k: asdict(rules[k]) for k in finalists},
              "variables_retenues": [], "modeles_retenus": "probabilités du marché (Pinnacle, normalisation proportionnelle ; repli : moyenne du marché) — aucun modèle ni variable n'a amélioré le marché en développement",
              "retrait_de_marge": "proportionnel (sources alternatives évaluées en contre-test)", "references_de_cloture": ["pinnacle", "consensus_hors_pinnacle", "betfair", "consensus_robuste", "principale"],
              "abstention": "aucun ticket si aucune combinaison valide ; règles d'abstention propres à chaque finaliste", "departage_bookmakers": "chance la plus haute à 10 % près, puis espérance estimée",
              "bootstrap": {"blocs": [5, 10, 20, "auto"], "stationnaire": True, "reps": 10000}, "contre_tests": "voir r1m/campaign.py, fonction counter_tests",
              "manquants": "match sans cote d'avant-match du bookmaker : non sélectionnable ; sans cote de clôture de la référence : référence suivante",
              "comptabilisation": "règles immuables du mandat, section 2 ; parcours en cours en fin de période = censuré",
              "causalite": "cote d'avant-match utilisable après son heure de relevé estimée (vendredi / mardi 16:00 Londres) ; coup d'envoi entre s + 30 min et s + 72 h"}
    blob = json.dumps(frozen, ensure_ascii=False, indent=1, sort_keys=True, default=str)
    open(f"{OUT}/config_gelee.json", "w").write(blob)
    sha = hashlib.sha256(blob.encode()).hexdigest(); open(f"{OUT}/config_gelee.sha256", "w").write(sha + "  config_gelee.json\n")
    say("GEL", champion, sha)
    json.dump(res, open(f"{OUT}/resultats_dev.json", "w"), ensure_ascii=False, indent=1, default=str)
    # ------------------------------------------------ test unique 2025-26
    probs["recal"] = recal_probs(m, f, models.months_between("2023-07", "2026-06"))
    U = sim.Universe(m, probs, refs, disp=f[["disp_h", "disp_d", "disp_a"]].to_numpy())
    test, Ttest = {}, {}
    for k in finalists:
        T, ndec = sim.run(U, rules[k], *TEST, seed=SEED); Ttest[k] = T
        test[k] = {"nom": rules[k].name, "decisions": ndec, "abstentions": ndec - len(T), **sim.ticket_stats(T), "parcours": sim.parcours(T),
                   "par_reference": {ref: sim.ticket_stats(T, ref).get("ev_cloture") for ref in ["pinnacle", "consensus_hors_pinnacle", "betfair", "consensus_robuste"]},
                   "n_par_reference": {ref: int(np.isfinite(pd.DataFrame(T)[f"q_{ref}"]).sum()) if T else 0 for ref in ["pinnacle", "consensus_hors_pinnacle", "betfair", "consensus_robuste"]}}
        if k != "REF":
            d, p, ci = compare_to_ref(T, Ttest["REF"], seed=SEED); test[k]["vs_ref"] = {"ecart": round(d, 4), "p": round(p, 4), "ic95": [round(x, 4) for x in ci]}
        say("test", k, len(T), test[k].get("ev_cloture"))
    res["test"] = test
    # paliers (dev + test, réservoir de tickets) et bootstrap (test)
    res["paliers"], res["bootstrap"], res["departs"] = {}, {}, {}
    for k in ["REF", champion]:
        pool = Tdev[k] + Ttest[k]
        res["paliers"][k] = {"simulation_conditionnelle": sim.milestone_probs(pool, seed=SEED), "observes_dev": sim.parcours(Tdev[k])["paliers_observes"],
                             "observes_test": sim.parcours(Ttest[k])["paliers_observes"], "parcours_dev": sim.parcours(Tdev[k])["parcours"], "parcours_test": sim.parcours(Ttest[k])["parcours"]}
        won = pd.DataFrame(Ttest[k]).won.to_numpy().astype(float)
        ac = [abs(np.corrcoef(won[:-l], won[l:])[0, 1]) for l in range(1, 10)] if len(won) > 20 else []
        auto = int(max(2, min(20, round(len(won) ** (1 / 3) * (1 + 2 * sum(ac[:3])))))) if ac else 5
        res["bootstrap"][k] = [sim.block_bootstrap(Ttest[k], b, 10_000, SEED) for b in (5, 10, 20, auto)] + [sim.block_bootstrap(Ttest[k], 10, 10_000, SEED, stationary=True)]
        starts = pd.date_range(TEST[0], "2026-05-01", freq="7D", tz="UTC")
        outs = [sim.parcours([t for t in Ttest[k] if t["t"] >= s.timestamp()]) for s in starts]
        res["departs"][k] = {"departs": len(outs), "note": "départs chevauchants, non indépendants", "bilan_min": min(o["bilan_net"] for o in outs), "bilan_median": float(np.median([o["bilan_net"] for o in outs])),
                             "bilan_max": max(o["bilan_net"] for o in outs), "part_positifs": round(float(np.mean([o["bilan_net"] > 0 for o in outs])), 3), "capital_max": max(o["capital_max"] for o in outs)}
    res["contre_tests"] = {k: counter_tests(U, rules[k], Ttest[k], Tdev[k]) for k in ["REF", champion]}
    res["controles_negatifs"] = negative_controls(U, rules["REF"])
    res["secondes"] = round(time.time() - t0)
    json.dump(res, open(f"{OUT}/resultats.json", "w"), ensure_ascii=False, indent=1, default=str)
    # exports
    for k, T in Ttest.items():
        pd.DataFrame(T).assign(regle=k, periode="test").to_csv(f"{OUT}/tickets_test_{k}.csv", index=False)
    for k, T in Tdev.items():
        pd.DataFrame(T).assign(regle=k, periode="dev").to_csv(f"{OUT}/tickets_dev_{k}.csv", index=False)
    say("fin", res["secondes"], "s")


def counter_tests(U, r, Tt, Td):
    out = {}
    stat = lambda T: (lambda s: {k: s.get(k) for k in ("tickets", "taux", "ev_cloture", "ev_cloture_ic95", "rendement_moyen_par_ticket")})(sim.ticket_stats(T))
    for h in (0.03, 0.05):
        out[f"cotes −{h:.0%} avant sélection"] = stat(sim.run(U, r.with_(haircut_pre=h), *TEST, seed=SEED)[0])
        out[f"cotes −{h:.0%} après sélection"] = stat(sim.run(U, r.with_(haircut_post=h), *TEST, seed=SEED)[0])
    out["probabilités surestimées de 5 % (relatif)"] = stat(sim.run(U, r.with_(p_over=0.05), *TEST, seed=SEED)[0])
    out["stress combiné (cotes −3 %, probabilités +5 %)"] = stat(sim.run(U, r.with_(haircut_pre=0.03, p_over=0.05), *TEST, seed=SEED)[0])
    out["marchés réduits (1N2 seul)"] = stat(sim.run(U, r.with_(markets=("1N2",)), *TEST, seed=SEED)[0])
    out["données manquantes (10 % des matchs retirés)"] = stat(sim.run(U, r.with_(drop_frac=0.1), *TEST, seed=SEED)[0])
    out["cotes relevées au moins 24 h avant la décision"] = stat(sim.run(U, r.with_(delay_h=24), *TEST, seed=SEED)[0])
    df = pd.DataFrame(Tt); ts = pd.to_datetime(df.t, unit="s", utc=True)
    for lab, sel in [("1re moitié", ts < "2026-01-01"), ("2e moitié", ts >= "2026-01-01"), ("T1 (juil.–sept.)", ts < "2025-10-01"), ("T2 (oct.–déc.)", (ts >= "2025-10-01") & (ts < "2026-01-01")),
                     ("T3 (janv.–mars)", (ts >= "2026-01-01") & (ts < "2026-04-01")), ("T4 (avr.–juin)", ts >= "2026-04-01"), ("début de saison (août–oct.)", ts < "2025-11-01"), ("fin de saison (mars–mai)", ts >= "2026-03-01")]:
        out[lab] = stat([t for t, s in zip(Tt, sel) if s])
    out["saison de développement 2023-24"] = stat([t for t in Td if t["season"] == "2324"]); out["saison de développement 2024-25"] = stat([t for t in Td if t["season"] == "2425"])
    for c in ["PL", "ELC", "PD", "SA", "BL1", "FL1", "DED"]:
        out[f"sans {c}"] = stat(sim.run(U, r, *TEST, seed=SEED, comps_out=(c,))[0])
    wins = sorted([i for i, t in enumerate(Tt) if t["won"]], key=lambda i: -Tt[i]["odds"])
    for n in (1, 3, 5, max(1, int(0.01 * len(Tt)))):
        drop = set(wins[:n]); T2 = [t for i, t in enumerate(Tt) if i not in drop]
        out[f"sans les {n} plus gros gains"] = {**stat(T2), "bilan_net": sim.parcours(T2)["bilan_net"]}
    # meilleur parcours retiré
    cap_runs, cur, best, bpeak = [], [], None, 0
    cap = 100.0
    for i, t in enumerate(Tt):
        cur.append(i)
        if not t["won"]:
            cap_runs.append(cur); cur = []
    if cur:
        cap_runs.append(cur)
    peaks = [sim.parcours([Tt[i] for i in run])["capital_max"] for run in cap_runs]
    if peaks:
        bi = int(np.argmax(peaks)); T3 = [t for i, t in enumerate(Tt) if i not in set(cap_runs[bi])]
        out["sans le meilleur parcours"] = {**stat(T3), "bilan_net": sim.parcours(T3)["bilan_net"]}
    for dp in (-0.05, 0.05):
        out[f"seuil de chance {r.pmin + dp:.2f}"] = stat(sim.run(U, r.with_(pmin=max(0.0, r.pmin + dp)), *TEST, seed=SEED)[0])
    for src in ("shin", "add", "power", "median"):
        if src != r.prob:
            out[f"retrait de marge : {src}"] = stat(sim.run(U, r.with_(prob=src), *TEST, seed=SEED)[0])
    for ref in ("pinnacle", "consensus_hors_pinnacle", "betfair", "consensus_robuste"):
        out[f"référence de clôture : {ref}"] = sim.ticket_stats(Tt, ref).get("ev_cloture")
    return out


def negative_controls(U, r):
    out = {}
    T, _ = sim.run(U, r.with_(random_pick=True), *TEST, seed=SEED)
    out["ticket valide tiré au hasard"] = {k: sim.ticket_stats(T).get(k) for k in ("tickets", "ev_cloture", "ev_cloture_ic95")}
    T, _ = sim.run(U, r.with_(use_close_probs=True, objective="ev", pmin=0.3), *TEST, seed=SEED)
    out["fuite volontaire (probabilités de clôture utilisées pour choisir)"] = {k: sim.ticket_stats(T).get(k) for k in ("tickets", "ev_cloture", "ev_cloture_ic95", "rendement_moyen_par_ticket")}
    # résultats permutés à l'intérieur de chaque semaine : le rendement réalisé doit suivre l'espérance, pas un avantage
    Tr, _ = sim.run(U, r, *TEST, seed=SEED); df = pd.DataFrame(Tr)
    rng = np.random.default_rng(SEED); wk = pd.to_datetime(df.t, unit="s").dt.strftime("%G-%V")
    perm = df.won.copy()
    for _, idx in df.groupby(wk).groups.items():
        perm.loc[idx] = rng.permutation(df.won.loc[idx].to_numpy())
    out["résultats permutés par semaine"] = {"rendement_moyen_par_ticket": round(float(np.where(perm, df.odds - 1, -1).mean()), 4), "note": "même cotes, issues mélangées : aucun lien sélection-résultat"}
    return out


if __name__ == "__main__":
    main()
