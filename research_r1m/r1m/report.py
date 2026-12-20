"""Rapport PDF et exports CSV de la campagne Road to 1 M€ (lit les sorties de out/)."""
from __future__ import annotations
import csv, json, os
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.fonts import addMapping
_D = "/usr/share/fonts/truetype/dejavu/"
try:
    for n, f in [("DV", "DejaVuSans.ttf"), ("DV-B", "DejaVuSans-Bold.ttf"), ("DV-I", "DejaVuSans-Oblique.ttf"), ("DV-BI", "DejaVuSans-BoldOblique.ttf")]:
        pdfmetrics.registerFont(TTFont(n, _D + f))
    addMapping("DV", 0, 0, "DV"); addMapping("DV", 1, 0, "DV-B"); addMapping("DV", 0, 1, "DV-I"); addMapping("DV", 1, 1, "DV-BI")
    FONT, FONTB = "DV", "DV-B"
except Exception:
    FONT, FONTB = "Helvetica", "Helvetica-Bold"

O = "out"
J = lambda f: json.load(open(os.path.join(O, f)))
pc = lambda x, d=1: "—" if x is None else f"{100 * x:+.{d}f} %".replace(".", ",")
pp = lambda x, d=1: "—" if x is None else f"{100 * x:.{d}f} %".replace(".", ",")
num = lambda x, d=0: "—" if x is None else f"{x:,.{d}f}".replace(",", " ").replace(".", ",")
ci = lambda c: "—" if not c else f"[{pc(c[0])} ; {pc(c[1])}]"
def rare(p):
    if not p:
        return "0"
    n = 1 / p
    mag = 10 ** (len(str(int(n))) - 2)
    return f"≈ 1 sur {num(round(n / mag) * mag)}"


def build():
    A, MD, MT, R = J("audit.json"), J("models_dev.json"), J("models_test.json"), J("resultats.json")
    sha = open(os.path.join(O, "config_gelee.sha256")).read().split()[0]
    frozen = J("config_gelee.json"); champ = frozen["champion"]
    PD = J("paliers_dev_par_regle.json"); P35 = J("paliers_SIMPLE_3_5.json"); TH = J("theorie_cotes.json")
    ss = getSampleStyleSheet()
    H1 = ParagraphStyle("h1", parent=ss["Heading1"], fontName=FONTB, fontSize=15, spaceAfter=6); H2 = ParagraphStyle("h2", parent=ss["Heading2"], fontName=FONTB, fontSize=12, spaceAfter=4)
    B = ParagraphStyle("b", parent=ss["BodyText"], fontName=FONT, fontSize=9, leading=12); S = ParagraphStyle("s", parent=B, fontSize=7.5, leading=9.5)
    story = []
    def h1(t): story.append(Paragraph(t, H1))
    def h2(t): story.append(Paragraph(t, H2))
    def p(t): story.append(Paragraph(t, B))
    def tab(rows, widths=None, small=True):
        st = S if small else B
        data = [[Paragraph(str(c), st) for c in r] for r in rows]
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e0e0e0")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(t); story.append(Spacer(1, 6))
    ref, ch = R["test"]["REF"], R["test"][champ]
    # ---------------------------------------------------------------- résumé
    h1("Road to 1 M€ — campagne de recherche (décembre 2026)")
    p(f"<b>Verdict : NO GO</b> pour un avantage sur le marché. Aucun modèle, aucune variable et aucune règle n'a produit une espérance positive confirmée sur le test 2025-26. "
      f"Une amélioration relative existe : la règle retenue avant le test (<i>{R['test'][champ]['nom']}</i>) perd {pc(ch['ev_cloture'])} par ticket face à la clôture "
      f"{ci(ch['ev_cloture_ic95'])}, contre {pc(ref['ev_cloture'])} {ci(ref['ev_cloture_ic95'])} pour la référence, écart {pc(ch['vs_ref']['ecart'])} {ci(ch['vs_ref']['ic95'])} (p = {ch['vs_ref']['p']}). "
      "L'écart est statistiquement fragile sur le test (son intervalle touche 0) et ne rend pas le jeu favorable.")
    mp_ref = R["paliers"]["REF"]["simulation_conditionnelle"]; mp_ch = R["paliers"][champ]["simulation_conditionnelle"]
    p(f"<b>Découverte structurelle :</b> à espérance égale, la cote 2 est la pire cote pour viser 1 M€. Avec le coffre (50 % du retour jusqu'à 400 €), les quatre premiers gains à cote 2 "
      "laissent le capital à 100 € : il faut 18 gains d'affilée, contre 10 à cote 3 et 8 à cote 4. Théorie (jeu équitable, tickets indépendants) : 1 sur 262 144 à cote 2, 1 sur 59 049 à cote 3. "
      f"Mesuré sur les tickets simulés : 1 M€ {rare(mp_ref['1000000']['proba'])} par parcours pour la référence, {rare(mp_ch['1000000']['proba'])} pour la règle retenue (cote moyenne {num(ch['cote_moy'], 2)}).")
    p("<b>Conséquence pratique :</b> la meilleure piste n'est pas de « mieux prédire » (le marché n'est pas battu), mais de jouer des simples à cote plus élevée (environ 2,5 à 5) "
      "là où la marge est faible, ce qui multiplie par 3 à 4 la chance d'atteindre les hauts paliers à perte égale ou moindre. Cela reste une loterie à espérance négative.")
    # ---------------------------------------------------------------- méthodologie
    h1("1. Méthodologie")
    p("Données gratuites football-data.co.uk, 7 championnats (PL, Championship, Liga, Serie A, Bundesliga, Ligue 1, Eredivisie), saisons 2021-22 à 2025-26. "
      "2021-22 et 2022-23 initialisent les variables (Elo, formes, historique) ; 2023-24 et 2024-25 servent à tout le développement (prévisions hors échantillon par réentraînement mensuel) ; "
      "2025-26 est le test final, ouvert une seule fois après le gel de la configuration "
      f"(SHA-256 <font size=7>{sha}</font>). Décisions simulées à 09:00 et 18:00 (Europe/Paris), un ticket à la fois, matchs des 72 heures suivantes, règles immuables du mandat. "
      f"Critère principal fixé avant le test : espérance moyenne à la clôture (cote prise × probabilité juste de clôture − 1). Graine aléatoire : {frozen['graine']}.")
    p("<b>Causalité.</b> Les cotes d'avant-match de football-data ne sont pas horodatées par ligne ; le fournisseur indique un relevé le vendredi après-midi (week-end) et le mardi après-midi (semaine). "
      "Hypothèse retenue : relevé à 16:00 (Londres) ce jour-là ; un match n'est sélectionnable qu'après ce relevé. Le backtest est donc une <b>approximation causale documentée</b>, pas une validation opérationnelle. "
      "Contre-test : n'utiliser que des cotes relevées au moins 24 h avant la décision.")
    p("<b>Marchés.</b> Aucune cote réelle n'existe dans les données gratuites pour « les deux équipes marquent » ni pour la double chance : conformément au mandat, ces marchés ne sont pas simulés comme transactions "
      "(une reproduction avec double chance synthétique est montrée à titre de comparaison seulement). Les tickets utilisent le 1N2 (Bet 365, Bwin, William Hill) et le plus/moins de 2,5 buts (Bet 365).")
    # ---------------------------------------------------------------- audit
    h1("2. Audit des données")
    tab([["Saison", "Matchs"]] + [[k, v] for k, v in A["matchs"].items()], [4 * cm, 3 * cm])
    p(f"Résultats manquants : {A['resultat_manquant']} ; heures manquantes : {A['heure_manquante']} ; doublons : {A['doublons']} ; incohérences score/résultat : {A['incoherences_score_resultat']} ; "
      f"équipes distinctes : {A['nombre_equipes_distinctes']} (les noms sont stables à l'intérieur de la source ; changements de championnat = promotions/relégations). "
      "Heures converties de l'heure de Londres vers l'UTC avec changements d'heure. Reports : aucun indicateur dans la source, les matchs apparaissent à leur date réelle ; la neutralisation (cote 1) ne peut pas être observée, aucun ticket neutralisé n'est donc compté.")
    cov = A["couverture_cotes"]
    rows = [["Cotes", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26"]]
    for k in ["1N2 PS pre", "1N2 PS cl", "1N2 B365 pre", "1N2 BW pre", "1N2 WH pre", "1N2 BFE pre", "+/-2,5 B365 pre", "+/-2,5 PS pre", "+/-2,5 BFE pre"]:
        if k in cov:
            rows.append([k] + [pp(cov[k].get(s), 0) for s in ["2122", "2223", "2324", "2425", "2526"]])
    tab(rows)
    pin = A["pinnacle"]
    p(f"<b>Anomalie Pinnacle.</b> {pin['source']} Dans football-data, Pinnacle reste complet d'août à décembre 2025, partiel en novembre (78 %) et janvier 2026 (40 %), puis disparaît (dernier match : {pin['biais_selection']['dernier_match_avec_pinnacle'][:10]}). "
      f"Sur 2025-26, l'écart moyen entre Pinnacle et la moyenne du marché à la clôture passe de {pin['ecart_pinnacle_moyenne_cloture_2024_25']['ecart_abs_moyen_victoire_dom']} (2024-25) à {pin['ecart_pinnacle_moyenne_cloture_2025_26']['ecart_abs_moyen_victoire_dom']} : "
      "les prix sont moins alignés après la fermeture de l'API (obsolescence possible). Biais de sélection faible (probabilité moyenne du favori "
      f"{pin['biais_selection']['proba_favori_moyenne_avec']} avec Pinnacle, {pin['biais_selection']['proba_favori_moyenne_sans']} sans). "
      "Quatre références de clôture sont donc présentées : Pinnacle, consensus hors Pinnacle (médiane des bookmakers), Betfair (bourse), consensus robuste ; la référence principale, fixée avant le test, est Pinnacle puis le consensus hors Pinnacle.")
    # ---------------------------------------------------------------- modèles
    h1("3. Probabilités : modèles étudiés")
    p(f"Développement, {MD['modeles'][0]['n']} matchs, prévisions hors échantillon (réentraînement mensuel). Écart de log loss face à Pinnacle sans marge (négatif = meilleur que le marché), intervalle à 95 % par bootstrap en blocs hebdomadaires. "
      "Les probabilités « brutes » (somme supérieure à 1) ne sont pas des probabilités : leur log loss plus bas est un artefact, leur Brier est moins bon.")
    sel = lambda xs: [x for x in xs if not x["modele"].endswith("· raw")]
    mt = {x["modele"]: x for x in MT["modeles"]}
    rows = [["Modèle", "Log loss", "Brier", "Écart au marché (dév.)", "IC 95 %", "Pente calib.", "Écart (test 25-26)"]]
    for x in sel(MD["modeles"]):
        t = mt.get(x["modele"], {})
        rows.append([x["modele"], num(x["logloss"], 4), num(x["brier"], 4), num(x["ecart_marche"], 4), f"[{num(x['ic95'][0], 4)} ; {num(x['ic95'][1], 4)}]", num(x["pente_calibration"], 2), num(t.get("ecart_marche"), 4)])
    tab(rows, [6.2 * cm, 1.5 * cm, 1.4 * cm, 2.2 * cm, 3.0 * cm, 1.5 * cm, 2.0 * cm])
    p("<b>Lecture.</b> Le marché (Pinnacle, retrait de marge additif, Shin ou power, ou recalibré) est la meilleure source ; les méthodes Shin et additive font très légèrement mieux que la normalisation proportionnelle "
      "(environ −0,0005 à −0,0008), confirmé sur le test pour Shin. Tous les modèles sportifs (Poisson, Dixon-Coles, Poisson bivarié, Elo, régressions, GAM, LightGBM) sont nettement moins bons (+0,012 à +0,023). "
      "Les hybrides (marché + variables, LightGBM résiduel, XGBoost, forêt aléatoire, ensemble) ne battent pas le marché. CatBoost n'a pas été installé (mêmes familles d'arbres déjà testées).")
    h2("Registre des variables (apport au-delà du marché, correction de Holm)")
    rows = [["Famille", "Apport (dév.)", "IC 95 %", "p", "Ablation", "R² avec le marché", "Couverture", "Apport (test)", "Décision"]]
    vt = MT["variables"]
    for k, v in MD["variables"].items():
        rows.append([k, num(v["apport_au_dela_du_marche"], 5), f"[{num(v['ic95'][0], 4)} ; {num(v['ic95'][1], 4)}]", v["p"], num(v["ablation_perte_si_retiree"], 5), v["redondance_R2_avec_marche"], pp(v["couverture"], 0), num(vt[k]["apport_au_dela_du_marche"], 5), v["decision"]])
    tab(rows)
    p("Apport négatif = amélioration. Aucune famille n'améliore le marché après correction de Holm, ni en développement ni sur le test ; plusieurs dégradent la prévision (surapprentissage). "
      "Les écarts entre bourse et Pinnacle ne couvrent que la moitié des matchs (Betfair absent avant 2024-25). xG et changements d'entraîneur : pas de source gratuite, historique et horodatée exploitable ; non testés. "
      f"Dépendance entre matchs différents (même jour, même championnat) : corrélation des résidus {R['dependance']['correlation_residus_victoire_domicile']} sur {num(R['dependance']['paires'])} paires, négligeable ; la chance d'un combiné est le produit des chances.")
    # ---------------------------------------------------------------- règles
    h1("4. Règles de tickets — développement (2023-24 et 2024-25)")
    rows = [["Règle", "Tickets", "Taux (attendu)", "Cote moy.", "Espérance à la clôture", "IC 95 %", "Rendement / ticket", "Capital max", "Bilan net (injecté)"]]
    for k, v in R["developpement"].items():
        rows.append([f"{k}<br/>{v['nom']}", v["tickets"], f"{pp(v.get('taux'))} ({pp(v.get('taux_attendu_reference'))})", num(v.get("cote_moy"), 2), pc(v.get("ev_cloture")), ci(v.get("ev_cloture_ic95")),
                     pc(v.get("rendement_moyen_par_ticket")), num(v["parcours"]["capital_max"]), f"{num(v['parcours']['bilan_net'])} ({num(v['parcours']['injecte'])})"])
    tab(rows, [5.5 * cm, 1.2 * cm, 2.0 * cm, 1.2 * cm, 1.7 * cm, 2.6 * cm, 1.5 * cm, 1.4 * cm, 2.2 * cm])
    holm = R["comparaison_ref_holm"]
    sig = [k for k, v in holm.items() if v["holm"]["rejet"]]
    p(f"{R['nb_configurations_regles']} règles évaluées (plus {MD['nb_configurations']} configurations de modèles et variables). Comparaison à la référence avec correction de Holm : "
      f"significativement meilleures en développement : {', '.join(sig) or 'aucune'}. Les règles « bons prix » (abstention sauf cote ≥ cote juste Pinnacle) sont les seules positives en développement "
      "(+1,6 à +1,8 %), mais avec moins de 100 tickets en deux ans elles n'étaient pas éligibles selon le critère fixé à l'avance. Walk-forward : la règle choisie sur 2023-24 seul "
      f"({R['walk_forward_choix']['choisi_sur_2023_24']}) reste première en 2024-25 ({pc(R['walk_forward_choix']['ev_2024_25'])}).")
    p(f"<b>Reproduction de la référence de l'utilisateur.</b> La règle de référence donne ici {pc(R['developpement']['REF']['ev_cloture'])} en développement (repère : −2,7 %) et {pc(ref['ev_cloture'])} sur le test (repère : −3,3 %), "
      f"avec plus de tickets ({R['developpement']['REF']['tickets']} contre 229 ; {ref['tickets']} contre 104). Écarts expliqués : décisions à 09:00 et 18:00 au lieu de 06:54 et 18:54, relevé des cotes contraint (vendredi/mardi), "
      "plus de double chance synthétique ni de « les deux équipes marquent », probabilités du marché au lieu du modèle de production, et référence de clôture Pinnacle absente après janvier 2026.")
    # ---------------------------------------------------------------- test
    h1("5. Test final hors échantillon (2025-26)")
    p(f"Configuration gelée le {frozen['date_gel']} (SHA-256 ci-dessus). Champion pré-enregistré : <b>{champ}</b> (meilleure espérance à la clôture en développement parmi les règles à au moins 100 tickets). Finalistes annoncés avant le gel : {', '.join(frozen['regles_testees_en_2025_26'])}.")
    rows = [["Règle", "Tickets (abst.)", "Taux (attendu)", "Cote moy. / méd.", "Espérance clôture", "IC 95 %", "Pinnacle / hors Pin. / Betfair / robuste", "Rendement", "vs référence"]]
    for k, v in R["test"].items():
        rr = v["par_reference"]
        rows.append([f"{k}<br/>{v['nom']}", f"{v['tickets']} ({v['abstentions']})", f"{pp(v.get('taux'))} ({pp(v.get('taux_attendu_reference'))})", f"{num(v.get('cote_moy'), 2)} / {num(v.get('cote_med'), 2)}",
                     pc(v.get("ev_cloture")), ci(v.get("ev_cloture_ic95")), " / ".join(pc(rr[x]) for x in ["pinnacle", "consensus_hors_pinnacle", "betfair", "consensus_robuste"]),
                     pc(v.get("rendement_moyen_par_ticket")), "—" if "vs_ref" not in v else f"{pc(v['vs_ref']['ecart'])} (p {v['vs_ref']['p']})"])
    tab(rows, [4.6 * cm, 1.6 * cm, 1.9 * cm, 1.7 * cm, 1.5 * cm, 2.4 * cm, 3.3 * cm, 1.4 * cm, 1.8 * cm])
    rows = [["Règle", "Parcours (censurés)", "Coffres partiels / pleins", "Coffres cumulés", "Injecté", "Capital max", "Bilan net", "Rendement pondéré", "Durée moy. / méd. (j)", "Victoires d'affilée max"]]
    for k, v in R["test"].items():
        q = v["parcours"]
        rows.append([k, f"{q['parcours']} ({q['parcours_censures']})", f"{q['coffres_partiels']} / {q['coffres_pleins']}", num(q["coffres_total"]), num(q["injecte"]), num(q["capital_max"]), num(q["bilan_net"]),
                     pc(q["rendement_pondere"]), f"{q['duree_parcours_moy_j']} / {q['duree_parcours_med_j']}", q["victoires_consecutives_max"]])
    tab(rows)
    # ---------------------------------------------------------------- paliers
    h1("6. Probabilités d'atteinte des paliers")
    p("Trois niveaux distincts. <b>Observé</b> : parcours ayant réellement franchi le palier dans le rejeu. <b>Simulation conditionnelle</b> : 200 000 chemins tirés dans le réservoir des tickets de la règle "
      "(développement + test), chaque chemin pondéré par le produit des probabilités justes de clôture — estimateur sans biais de la probabilité d'un événement rare, sous l'hypothèse de tickets tirés indépendamment "
      "dans ce réservoir ; l'intervalle (bootstrap du réservoir) ne couvre que cette incertitude d'échantillonnage, pas l'erreur de modèle : les ordres de grandeur comptent, pas les décimales. <b>Théorie</b> : cote et chance constantes.")
    rows = [["Palier", "Gains (cote 2)", "Théorie équitable cote 2", "REF observé dév./test", "REF simulé", f"{champ} observé dév./test", f"{champ} simulé", "SIMPLE_3_5 simulé"]]
    th = R["theorie"]["équitable, cote 2"]
    for x in ["500", "1000", "5000", "10000", "50000", "100000", "1000000"]:
        rows.append([num(int(x)), th[x]["gains"], rare(th[x]["proba"]), f"{R['paliers']['REF']['observes_dev'][x]} / {R['paliers']['REF']['observes_test'][x]} (sur {R['paliers']['REF']['parcours_dev']} / {R['paliers']['REF']['parcours_test']})",
                     rare(mp_ref[x]["proba"]), f"{R['paliers'][champ]['observes_dev'][x]} / {R['paliers'][champ]['observes_test'][x]}", rare(mp_ch[x]["proba"]), rare(P35[x]["proba"])])
    tab(rows)
    rows = [["Cote du ticket", "Gains pour 1 M€", "Espérance 0 %", "−2,5 %", "−4 %"]]
    for o in ["2", "2.5", "3", "3.5", "4", "5", "6", "8", "10"]:
        rows.append([o.replace(".", ","), TH[f"{o}|0.0"][0], f"1 sur {num(TH[f'{o}|0.0'][2])}", f"1 sur {num(TH[f'{o}|-0.025'][2])}", f"1 sur {num(TH[f'{o}|-0.04'][2])}"])
    tab(rows, [3 * cm, 3 * cm, 3.5 * cm, 3.5 * cm, 3.5 * cm])
    p("Théorie : à espérance égale, la cote 2 est la plus défavorable (le coffre absorbe les premiers gains sans faire monter le capital). Les cotes très élevées ont en pratique une espérance plus mauvaise "
      "(simples à cote 5–10 : −4,5 % en développement). Borne générale : " + R["theorie"]["borne_martingale"])
    rows = [["Règle", "Palier", "Probabilité simulée (développement seul)"]]
    for k, v in sorted(PD.items(), key=lambda kv: -kv[1]["1000000"])[:12]:
        rows.append([k, "1 M€", rare(v["1000000"])])
    tab(rows, [6 * cm, 2 * cm, 6 * cm])
    # ---------------------------------------------------------------- bootstrap
    h1("7. Incertitude : bootstrap et dates de départ (test 2025-26)")
    rows = [["Règle", "Bloc", "Stationnaire", "Bilan p5 / médian / p95", "P(bilan > 0)", "Capital max médian", "P(≥ 1 000 € sur la saison)", "P(≥ 10 000 €)"]]
    for k, L in R["bootstrap"].items():
        for b in L:
            rows.append([k, b["bloc"], "oui" if b["stationnaire"] else "non", f"{num(b['bilan_p05'])} / {num(b['bilan_median'])} / {num(b['bilan_p95'])}", pp(b["proba_bilan_positif"]), num(b["capital_max_median"]),
                         pp(b["proba_palier_sur_la_periode"]["1000"]), pp(b["proba_palier_sur_la_periode"]["10000"], 2)])
    tab(rows)
    for k, v in R["departs"].items():
        p(f"Dates de départ ({k}) : {v['departs']} départs hebdomadaires (chevauchants, non indépendants) ; bilan de {num(v['bilan_min'])} à {num(v['bilan_max'])} €, médian {num(v['bilan_median'])} € ; part de départs gagnants {pp(v['part_positifs'], 0)}.")
    p("Limite : 10 000 rééchantillonnages d'une saison ne peuvent pas estimer une probabilité de l'ordre de 1 sur 100 000 ; pour 1 M€, seule la simulation conditionnelle (section 6) est informative.")
    # ---------------------------------------------------------------- contre-tests
    h1("8. Contre-tests et contrôles négatifs (test 2025-26)")
    for k, v in R["contre_tests"].items():
        h2(k)
        rows = [["Contre-test", "Tickets", "Espérance clôture", "Rendement / ticket", "Bilan net"]]
        for a, b in v.items():
            if isinstance(b, dict):
                rows.append([a, b.get("tickets"), pc(b.get("ev_cloture")), pc(b.get("rendement_moyen_par_ticket")), num(b.get("bilan_net")) if b.get("bilan_net") is not None else "—"])
            else:
                rows.append([a, "", pc(b), "", ""])
        tab(rows, [8 * cm, 1.6 * cm, 2.4 * cm, 2.4 * cm, 2 * cm])
    nc = R["controles_negatifs"]
    p(f"Contrôles négatifs : ticket valide tiré au hasard {pc(nc['ticket valide tiré au hasard']['ev_cloture'])} (≈ la marge : la mesure ne crée pas d'avantage) ; fuite volontaire (choix avec les probabilités de clôture) "
      f"{pc(nc['fuite volontaire (probabilités de clôture utilisées pour choisir)']['ev_cloture'])} — la mesure détecte bien une fuite, et aucune règle réelle n'en approche ; résultats permutés par semaine : rendement "
      f"{pc(nc['résultats permutés par semaine']['rendement_moyen_par_ticket'])}. Tests unitaires de comptabilité et de causalité : tests/test_r1m.py.")
    # ---------------------------------------------------------------- limites, conclusion, audit
    h1("9. Limites et incertitudes")
    for t in ["Cotes d'avant-match non horodatées par ligne : heure de relevé supposée (vendredi/mardi 16:00 Londres). Approximation causale, pas validation opérationnelle.",
              "Pinnacle absent après mi-janvier 2026 : la référence principale bascule sur le consensus hors Pinnacle ; résultats présentés selon quatre références.",
              "Marchés « les deux équipes marquent » et double chance sans cotes réelles : non simulés comme transactions.",
              "Bookmakers historiques Bet 365, Bwin, William Hill (William Hill absent en 2025-26) ; les marges françaises plus fortes sont couvertes par les contre-tests −3 % et −5 %.",
              "Reports non identifiables dans la source : aucune neutralisation simulée.",
              "Environ 130 à 150 tickets par saison et par règle : rendements réalisés très incertains (±20 points) ; l'espérance à la clôture est la mesure fiable.",
              "Probabilités rares (1 M€) : ordres de grandeur sous hypothèse d'indépendance des tickets tirés ; pas de précision au-delà."]:
        p("• " + t)
    h1("10. Conclusions")
    p("1. Le marché (Pinnacle, retrait de marge Shin ou additif) reste la meilleure probabilité disponible gratuitement ; aucune variable sportive, de marché ou de contexte ne l'améliore de façon démontrée.")
    p(f"2. Aucune règle n'a d'espérance positive confirmée. La règle retenue ({champ}) améliore la référence (≈ +1,4 point par ticket sur le test, intervalle touchant 0) et, surtout, joue des cotes plus élevées, "
      "ce qui multiplie par environ 3,5 la chance d'atteindre 1 M€ (≈ 1 sur 90 000 au lieu de ≈ 1 sur 330 000) ; c'est une amélioration de la loterie, pas un avantage.")
    p("3. Les « bons prix » (cote d'un bookmaker au-dessus de la cote juste Pinnacle) sont la seule piste positive en développement ; trop rares pour le critère fixé et non confirmés sur 14 tickets en 2025-26 : à suivre en conditions réelles avant toute conclusion.")
    p("4. Recommandation : si Road to 1 M€ doit progresser, suivre en parallèle (paper trading) la règle " + champ + " — simple ou petit combiné maximisant l'espérance estimée, chance ≥ 30 % par sélection, cote totale ≥ 2 — "
      "face à la règle actuelle pendant au moins une demi-saison, en jugeant sur l'espérance à la clôture.")
    h1("11. Audit final (revue critique)")
    audit = [("Règles initiales respectées", "Oui : 100 €, tout misé, cote ≥ 2, 1 à 15 sélections, un match par ticket, un bookmaker, 72 h, coffre 50 % jusqu'à 400 €, nouveau parcours à 100 €, coffres jamais réinvestis (tests unitaires)."),
             ("Fuite de données", "Non détectée : variables calculées sur matchs terminés, réentraînement mensuel sur le passé, cotes de clôture jamais utilisées pour choisir ; le contrôle de fuite volontaire donne +10 %, aucune règle réelle n'en approche."),
             ("Cotes disponibles au moment supposé", "Approximation : heure de relevé supposée faute d'horodatage ; contre-test à 24 h de délai."),
             ("Références reproduites", "Oui, avec écarts expliqués (section 4)."), ("Anomalie Pinnacle", "Traitée : vérifiée à la source officielle, mesurée, quatre références."),
             ("Comparaisons équitables", "Mêmes matchs, mêmes périodes, même bootstrap ; Holm appliqué."), ("Variables évaluées", "16 familles, apport, ablation, redondance, stabilité ; xG et entraîneurs non disponibles."),
             ("Tests multiples", f"Holm ; {R['nb_configurations_regles']} règles et {MD['nb_configurations']} configurations de modèles comptées."), ("Test final préservé", "Oui : gel SHA-256 avant ouverture ; aucune règle modifiée ensuite."),
             ("Probabilités rares", "Simulation conditionnelle pondérée, présentées en ordres de grandeur."), ("Comptabilité", "Tests unitaires ; parcours en cours = censuré."),
             ("Conclusions justifiées", "NO GO sur l'avantage ; amélioration relative signalée comme fragile."), ("Piste oubliée", "Cotes horodatées multiples (mouvements de cotes) : aucune source gratuite ; à constituer en conditions réelles (la page relève déjà les cotes deux fois par jour)."),
             ("Reproductibilité", "run_all.sh, requirements.txt, graine fixe, journal out/journal.txt."), ("Limites exposées", "Section 9.")]
    tab([["Question", "Réponse"]] + [list(x) for x in audit], [5 * cm, 12 * cm], small=False)
    doc = SimpleDocTemplate(os.path.join(O, "rapport_road_to_1M.pdf"), pagesize=A4, leftMargin=1.4 * cm, rightMargin=1.4 * cm, topMargin=1.4 * cm, bottomMargin=1.4 * cm,
                            title="Road to 1 M€ — campagne de recherche", author="Claude")
    doc.build(story)
    exports(MD, MT, R)


def exports(MD, MT, R):
    pd.DataFrame(MD["modeles"]).to_csv(f"{O}/modeles_dev.csv", index=False); pd.DataFrame(MT["modeles"]).to_csv(f"{O}/modeles_test.csv", index=False)
    pd.DataFrame([{"famille": k, **{a: b for a, b in v.items() if not isinstance(b, (dict, list))}, "ic95": v["ic95"], "holm_rejet": v["holm"]["rejet"], "apport_test": MT["variables"][k]["apport_au_dela_du_marche"]} for k, v in MD["variables"].items()]).to_csv(f"{O}/registre_variables.csv", index=False)
    pd.DataFrame([{"regle": k, "nom": v["nom"], **{a: b for a, b in v.items() if a not in ("parcours", "nom")}, **{f"parcours_{a}": b for a, b in v["parcours"].items() if a != "paliers_observes"}} for k, v in R["developpement"].items()]).to_csv(f"{O}/regles_dev.csv", index=False)
    pd.DataFrame([{"regle": k, "nom": v["nom"], **{a: b for a, b in v.items() if a not in ("parcours", "nom", "par_reference", "n_par_reference", "vs_ref")}, **{f"parcours_{a}": b for a, b in v["parcours"].items() if a != "paliers_observes"}, **{f"ev_{a}": b for a, b in v["par_reference"].items()}} for k, v in R["test"].items()]).to_csv(f"{O}/regles_test.csv", index=False)
    pd.DataFrame([{"regle": k, **{a: b for a, b in x.items() if a != "proba_palier_sur_la_periode"}, **{f"palier_{a}": b for a, b in x["proba_palier_sur_la_periode"].items()}} for k, L in R["bootstrap"].items() for x in L]).to_csv(f"{O}/bootstrap.csv", index=False)
    rows = []
    for k, v in R["contre_tests"].items():
        for a, b in v.items():
            rows.append({"regle": k, "contre_test": a, **(b if isinstance(b, dict) else {"ev_cloture": b})})
    pd.DataFrame(rows).to_csv(f"{O}/contre_tests.csv", index=False)
    pd.DataFrame([{"regle": k, "palier": x, **d} for k, v in R["paliers"].items() for x, d in v["simulation_conditionnelle"].items()]).to_csv(f"{O}/paliers.csv", index=False)
    reg = [
        ("Retrait de marge", "Une méthode de retrait de marge décrit mieux les issues", "log loss hors échantillon, 5 méthodes × 3 sources", "Shin / additif ≈ −0,0006 vs proportionnel", "IC excluant 0 pour Shin (dév. et test)", "retenu en contre-test", "gain minime, sans effet sur les tickets"),
        ("Consensus multibookmaker", "Le consensus bat Pinnacle", "moyenne, médiane, pondéré 1/marge²", "+0,0004 à +0,0006 (moins bon)", "IC excluant 0", "rejeté", "Pinnacle reste la meilleure référence"),
        ("Betfair", "La bourse est plus juste", "commission 5 %", "+0,0011 (moins bon)", "IC touchant 0", "rejeté", "couverture 2024-25+ seulement"),
        ("Modèles sportifs", "Les statistiques prédisent mieux que le marché", "Poisson, Dixon-Coles, bivarié, Elo, multinomiale, L2, GAM, LightGBM", "+0,012 à +0,023", "IC excluant 0", "rejeté", "le marché intègre déjà l'information"),
        ("Hybrides et ML", "Le marché a des erreurs résiduelles explicables", "logistique, hiérarchique, LightGBM résiduel, XGBoost, forêt, ensemble", "−0,0001 à +0,007", "aucun significatif", "rejeté", "surapprentissage, pas de gain"),
        ("Variables (16 familles)", "Une famille apporte au-delà du marché", "apport, ablation, redondance, Holm", "aucune significative", "voir registre_variables.csv", "toutes rejetées", "Holm, test 2025-26 confirme"),
        ("Combinés", "Combiner des favoris augmente la chance", "2 à 5 sélections, chance ≥ 50–60 %", "≈ −6,3 % (dév.), −8,3 % (test)", "IC excluant la référence", "rejeté", "la marge est payée à chaque sélection"),
        ("Plages de cotes", "Une plage a une meilleure espérance", "simples 2–2,3 / 2,3–3 / 3–5 / 5–10", "3–5 : −2,1 % (dév.), −2,4 % (test)", "meilleure que la référence", "piste", "favorable aux paliers"),
        ("Espérance estimée", "Maximiser p × cote réduit la perte", "Shin et marché recalibré, chance ≥ 30–40 %", "champion EV_shin_0.3 : −1,3 % (dév.), −2,5 % (test)", "Holm significatif en dév., p = 0,03 en test", "retenu (champion)", "reste négatif"),
        ("Incertitude", "Pénaliser la dispersion entre bookmakers", "p − k·σ", "≈ −3,7 %", "pas de gain", "rejeté", ""),
        ("Abstention", "Ne jouer que si l'espérance estimée dépasse un seuil", "−3 %, −1 %, 0 %", "−2,1 à −2,9 % avec 47 à 190 tickets", "non significatif", "rejeté", "trop peu de tickets"),
        ("Bons prix", "Cote ≥ cote juste Pinnacle", "seuils 0, 1, 2 %", "+1,6 à +1,8 % (dév.)", "IC excluant 0 en dév.", "non éligible (< 100 tickets) ; 14 tickets en test : −0,6 %", "à suivre en réel"),
        ("Politique selon l'état", "Changer de règle quand le coffre est plein", "simple 3–5 ou prudent", "≈ −3,2 %", "pas de gain", "rejeté", ""),
        ("Marchés et bookmakers", "Restreindre au 1N2 ou à Bet 365", "", "≈ −3,7 %", "pas de gain", "rejeté", ""),
        ("Structure du jeu", "La cote du ticket change la chance d'atteindre 1 M€", "théorie + simulation conditionnelle", "cote 2 = la pire ; cote 3–5 ≈ ×4", "analytique", "retenu comme principe", "le coffre neutralise les premiers gains à cote 2"),
    ]
    with open(f"{O}/registre_recherches.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["piste", "hypothese", "methode_configuration", "resultat", "incertitude", "decision", "justification"]); w.writerows(reg)


if __name__ == "__main__":
    build()
