"""Rapport final (campagne 3) : synthèse d'une page, rapport consolidé des trois campagnes, audit contradictoire, registre, preuves de reproductibilité."""
from __future__ import annotations
import csv, glob, hashlib, json, os, subprocess
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
from .report import FONT, FONTB, pc, pp, num, ci, rare

O = "out3"
GROUPS = ["A_p", "B_p", "C_p", "A_ev", "B_ev", "C_ev", "BONS_PRIX"]

OBJECTIONS = [
    ("Les résultats des campagnes 1 et 2 sont-ils reproductibles ?", "16 configurations rejouées (graines figées) : nombres de tickets, espérances et bilans identiques au centime.", "Levée."),
    ("La recherche en faisceau rate-t-elle les meilleurs tickets ?", "Comparaison à une recherche exhaustive sur ~400 créneaux : B_ev 100 % d'optimum exact ; B_p 99 % (écart moyen 0,4 pt de chance) ; C_ev 95 % (0,6 pt).", "Levée (effet négligeable sur les conclusions)."),
    ("La distribution des pertes de la campagne 2 est fausse.", "Exact : elle ignorait le coffre. Recalculée ici (tableau 2.3) ; la médiane reste 100 €, le 90e centile baisse.", "Erreur reconnue, corrigée, sans effet sur les verdicts."),
    ("« Dépendance ±5 % » de la campagne 2 mal nommée.", "Implémentée comme ±2,5 points de chance par sélection, pas ±5 % relatifs. Ordre de grandeur voisin ; libellé corrigé.", "Erreur de libellé reconnue."),
    ("La comparaison à la référence de la campagne 1 n'était pas appariée.", "Exact. Les campagnes 2 et 3 utilisent des comparaisons appariées par créneau, qui confirment le sens de l'écart.", "Reconnue ; corrigée depuis."),
    ("Les intervalles des paliers sont trop étroits.", "Ils ne couvrent que l'échantillonnage du réservoir de tickets. Section 6 : ajout de l'incertitude de calibration, de la dépendance et d'une dégradation ; l'incertitude réelle est d'un facteur 2 à 10, pas ±10 %.", "Reconnue ; élargie."),
    ("L'espérance positive de I3 est un artefact de la référence de clôture.", "Pour A_ev, B_ev et C_ev, oui : positive contre Pinnacle, négative contre le consensus. Pour « bons prix », positive contre les trois références.", "Partiellement fondée."),
    ("« Bons prix » positif sur I3 = un échantillon favorable choisi après coup.", "Hypothèse V6 gelée avant ouverture de I3. Mais la réplication complémentaire est hétérogène (I1 −0,9 %, test ≈ 0) : p d'hétérogénéité 0,001.", "Partiellement fondée : effet moyen positif, instable."),
    ("L'espérance à la clôture n'est pas un gain.", "Exact : en gains réels, 968 tickets « bons prix » donnent +1,7 % ± 4,3 % (erreur-type). Il faudrait ~96 000 tickets pour le confirmer par les gains.", "Fondée : avantage non démontré en argent."),
    ("Les cotes « avant-match » ne sont pas horodatées.", "Exact : relevé supposé vendredi/mardi 16:00 Londres. Sans horodatage, la causalité est une approximation documentée (0,6 % des matchs relevés la veille).", "Incertitude irréductible avec données gratuites."),
    ("Les cotes Pinnacle d'avant-match ne sont plus disponibles.", "API publique fermée le 23/07/2025, colonne PS absente de football-data après mi-janvier 2026. La règle « bons prix » ne peut être alimentée gratuitement que par The Odds API (quota limité).", "Fondée : limite d'exploitation."),
    ("Doublons détectés dans I3.", "Faux positif : en Écosse les équipes se rencontrent 3 à 4 fois par saison. Aucun doublon date-équipe.", "Levée."),
    ("I4 ne teste pas l'espérance à la clôture.", "Exact : fichiers à cotes de clôture seulement, la décision est supposée au coup d'envoi ; seuls les gains réels sont testables, et la règle « bons prix » y est tautologique.", "Fondée : I4 sert de contrôle de calibration, pas de test d'avantage."),
    ("Les tickets successifs sont dépendants, ce qui change les paliers.", "Rapport gain-après-gain de 0,81 à 1,19 selon les réservoirs, sans signe stable ; V5 : comptes observés de 500/1 000/5 000 € compatibles avec le modèle indépendant.", "Levée aux paliers observables ; non vérifiable à 1 M€."),
]


def build():
    R = json.load(open(f"{O}/resultats.json")); sha3 = R["gel_sha256"]
    sha1 = open("out/config_gelee.sha256").read().split()[0]; sha2 = open("out2/gel_campagne2.sha256").read().split()[0]
    R2 = json.load(open("out2/resultats.json")); R1 = json.load(open("out/resultats.json"))
    ss = getSampleStyleSheet()
    H1 = ParagraphStyle("h1", parent=ss["Heading1"], fontName=FONTB, fontSize=15, spaceAfter=6); H2 = ParagraphStyle("h2", parent=ss["Heading2"], fontName=FONTB, fontSize=11.5, spaceAfter=4)
    B = ParagraphStyle("b", parent=ss["BodyText"], fontName=FONT, fontSize=9, leading=12); S = ParagraphStyle("s", parent=B, fontSize=7.3, leading=9.2)
    st = []
    h1 = lambda t: st.append(Paragraph(t, H1)); h2 = lambda t: st.append(Paragraph(t, H2)); p = lambda t: st.append(Paragraph(t, B))
    def tab(rows, w=None, small=True, into=None):
        t = Table([[Paragraph(str(c), S if small else B) for c in r] for r in rows], colWidths=w, repeatRows=1)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e0e0e0")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        (into if into is not None else st).extend([t, Spacer(1, 6)])
    I3 = R["I3"]; G3 = I3["groupes"]; C = R["complements"]; M = C["bons_prix_meta"]; V5 = R["V5"]; RS = R["risque_structurel"]; MA = R["mathematiques"]
    ER = R["evenements_rares"]; rep = R["reproduction"]; P9 = R["parcours_90k"]
    ap = I3["apparie"]; holm = R["V2_holm"]; stc = I3["structure"]["controle_cote_et_marge"]; dep = I3["dependance"]["tous"]
    # --------------------------------------------------------------- verdicts V1–V6
    V = [
        ("V1", "Aucune règle n'a une espérance à la clôture positive.", f"Rejetée sur I3 : « bons prix » {pc(G3['BONS_PRIX']['ev_cloture'])} {ci(G3['BONS_PRIX']['ev_cloture_ic95'])} et B_ev {pc(G3['B_ev']['ev_cloture'])} {ci(G3['B_ev']['ev_cloture_ic95'])}. "
         f"B_ev n'est positif que contre Pinnacle ({pc(C['robustesse_I3']['B_ev']['par_reference']['consensus_hors_pinnacle'])} contre le consensus).", "rejetée (partiellement)"),
        ("V2", "À créneau égal, B (deux sélections) est moins bon que A (une).", f"Chance maximale : {pc(ap['A_p vs B_p']['difference'])} {ci(ap['A_p vs B_p']['ic95'])}, et dans les trois bandes de cote (Holm : 4 rejets sur 5). "
         f"Espérance maximale : {pc(ap['A_ev vs B_ev']['difference'])} {ci(ap['A_ev vs B_ev']['ic95'])}, non significatif.", "confirmée pour la chance, non pour l'espérance"),
        ("V3", "L'espérance suit la marge cumulée (coefficient ≈ −1) ; l'effet « deux sélections » disparaît.", f"Coefficient de marge {num(stc['lm']['coef'], 3)} [{num(stc['lm']['ic95'][0], 3)} ; {num(stc['lm']['ic95'][1], 3)}] ; "
         f"effet « deux sélections » à cote et marge égales {pc(stc['two']['coef'])} {ci(stc['two']['ic95'])}.", "confirmée (effet résiduel < 0,5 pt)"),
        ("V4", "La chance jointe de deux matchs distincts est le produit des chances.", f"Observé / attendu {num(dep['observe_sur_attendu'], 3)} [{num(dep['ic95'][0], 3)} ; {num(dep['ic95'][1], 3)}] sur {num(dep['n'])} doubles ; I4 : {num(R['I4']['dependance']['observe_sur_attendu'], 3)}.", "confirmée"),
        ("V5", "Le modèle d'événements rares prédit les franchissements observés de 500, 1 000 et 5 000 €.", "; ".join(f"{k} € : prédit {num(v['predit'], 1)}, observé {v['observe']} (intervalle {v['intervalle_poisson_95'][0]}–{v['intervalle_poisson_95'][1]})" for k, v in V5.items()) + ".", "confirmée"),
        ("V6", "La règle « bons prix » a une espérance positive.", f"I3 : {pc(G3['BONS_PRIX']['ev_cloture'])} {ci(G3['BONS_PRIX']['ev_cloture_ic95'])}, positive contre les trois références. Réplication complémentaire (non gelée) hétérogène : "
         f"méta-analyse {pc(M['effets_aleatoires'])} {ci(M['ic95'])}, hétérogénéité p = {num(M['p_heterogeneite'], 3)}, intervalle de prédiction pour une nouvelle saison {ci(M['intervalle_de_prediction_nouvelle_saison'])}.", "confirmée sur I3 ; instable"),
    ]
    R["verdicts"] = {v[0]: {"hypothese": v[1], "resultat": v[2], "verdict": v[3]} for v in V}
    R["objections"] = [{"objection": a, "reponse": b, "statut": c} for a, b, c in OBJECTIONS]
    json.dump(R, open(f"{O}/resultats.json", "w"), ensure_ascii=False, indent=1, default=str)
    b_ev = ER["B_ev I3"]["simulation_conditionnelle"]["1000000"]; a_p = ER["A_p I3"]["simulation_conditionnelle"]["1000000"]; bp = C["bons_prix_paliers_I3"]["1000000"]
    # --------------------------------------------------------------- synthèse d'une page
    one = []
    one.append(Paragraph("Road to 1 M€ — synthèse décisionnelle (trois campagnes)", H1))
    one.append(Paragraph("<b>Verdict : NON VALIDÉ.</b> L'objectif « 100 € → 1 M€ avec au plus deux sélections, cote ≥ 2, coffre de 400 € » n'est pas scientifiquement défendable. "
                         "Aucune règle testée ne rend cet objectif plausible, et l'avantage le plus solide trouvé est trop petit, trop instable et trop peu mesurable pour changer l'ordre de grandeur.", B))
    rows = [["Question", "Réponse"],
            ["Avantage démontré ?", f"Pas en argent. À la clôture, seule la règle « bons prix » (cote d'un gros bookmaker ≥ cote juste Pinnacle) est positive : {pc(M['effets_aleatoires'])} en moyenne {ci(M['ic95'])}, mais instable d'une saison à l'autre. Les modèles et variables sportives ne battent pas le marché."],
            ["Résultats reproductibles ?", f"Oui : {sum(v['identique'] for v in rep.values())}/{len(rep)} configurations rejouées à l'identique ; gels SHA-256 avant chaque échantillon indépendant."],
            ["Événements rares fiables ?", "Aux paliers observables (500 à 5 000 €), oui : le modèle prédit les comptes observés (V5). À 1 M€, non vérifiable : incertitude d'un facteur 2 à 10."],
            ["Limites théoriques ?", "Sur des paris sans avantage, la chance d'atteindre X est au plus 100/X (1 sur 10 000 pour 1 M€) ; avec coffre et marge, de 1 sur 40 000 à 1 sur 450 000 par parcours."],
            ["Le 90 414 € ?", f"Une série de {P9['gains']} gains (cotes {', '.join(num(x, 2) for x in P9['cotes_gagnees'])}) de probabilité {pp(P9['proba_de_cette_serie'], 3)} : de la chance, attendue environ une fois sur huit échantillons de cette taille."],
            ["Incertitudes irréductibles ?", "Heure exacte des cotes, cotes Pinnacle d'avant-match disparues en 2025-26, dépendance aux paliers extrêmes, puissance statistique (~96 000 tickets pour confirmer +1,2 % par les gains)."],
            ["Objectif défendable ?", f"Non. Meilleur cas mesuré : B_ev {rare(b_ev['p'])} par parcours, soit ≈ {num(100 / b_ev['p'] / 1e6, 1)} M€ injectés en moyenne avant un succès ; « bons prix » {rare(bp['p'])}."]]
    tab(rows, [3.6 * cm, 13.9 * cm], small=False, into=one)
    one.append(Paragraph("<b>Hypothèses gelées (V1–V6) :</b> " + " ; ".join(f"{v[0]} {v[3]}" for v in V) + ".", B))
    one.append(Paragraph("<b>Décision recommandée.</b> Garder la Simulation Claude comme expérience fictive et ne pas présenter 1 M€ comme un objectif atteignable. Seule piste à suivre : mesurer en continu la valeur à la clôture des « bons prix » dans l'appli (alertes existantes), sans attente de gain. Aucun pari réel.", B))
    one.append(Paragraph(f"<font size=7>Gels : campagne 1 {sha1[:16]}…, campagne 2 {sha2[:16]}…, campagne 3 {sha3[:16]}…. Données : football-data.co.uk (gratuit). Budget : 0 €.</font>", B))
    SimpleDocTemplate(f"{O}/synthese_decisionnelle_1_page.pdf", pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm, topMargin=1.4 * cm, bottomMargin=1.2 * cm,
                      title="Road to 1 M€ — synthèse décisionnelle").build(list(one))
    # --------------------------------------------------------------- rapport final
    st.extend(one); st.append(PageBreak())
    h1("Road to 1 M€ — campagne finale de recherche et de validation")
    p("Ce document consolide les trois campagnes. Les pages qui suivent ce rapport reproduisent intégralement les rapports des campagnes 1 (règles et modèles, test 2025-26) et 2 (une ou deux sélections). "
      f"Les hypothèses de la campagne 3 ont été gelées avant toute ouverture des nouvelles données (SHA-256 <font size=7>{sha3}</font>, graine 20261222). "
      "Les analyses ajoutées après lecture des résultats (sections 5.3 à 5.5) sont signalées comme telles et ne servent pas à trancher les hypothèses gelées.")
    h1("1. Rappel des campagnes 1 et 2")
    T1 = R1["test"]; rows = [["Campagne", "Règle", "Tickets", "Espérance clôture", "IC 95 %", "Bilan net", "Capital max"]]
    for k in ("REF", "EV_shin_0.3"):
        v = T1[k]; rows.append(["1 — test 2025-26", k, v["tickets"], pc(v["ev_cloture"]), ci(v["ev_cloture_ic95"]), num(v["parcours"]["bilan_net"]), num(v["parcours"]["capital_max"])])
    for lab in ("I1 (7 championnats, 2021-23)", "I2 (10 autres championnats, 2023-26)"):
        for k in ("A_p", "A_ev", "B_ev"):
            v = R2[lab]["groupes"][k]; rows.append([f"2 — {lab.split(' (')[0]}", k, v["tickets"], pc(v["ev_cloture"]), ci(v["ev_cloture_ic95"]), num(v["parcours"]["bilan_net"]), num(v["parcours"]["capital_max"])])
    tab(rows, [3.2 * cm, 2.2 * cm, 1.4 * cm, 2.3 * cm, 3.4 * cm, 2.2 * cm, 2.2 * cm])
    p("Conclusions héritées : aucun modèle ni variable sportive ne bat les probabilités du marché ; deux sélections coûtent plus cher qu'une à cause de la marge payée deux fois ; aucune dépendance entre matchs ; aucune règle à espérance positive en échantillon indépendant.")
    # --------------------------------------------------------------- audit
    h1("2. Audit intégral des campagnes 1 et 2")
    h2("2.1 Reproduction")
    rows = [["Configuration", "Publié (tickets, espérance, bilan)", "Rejoué", "Identique"]]
    for k, v in rep.items():
        rows.append([k, f"{v['publie'][0]} ; {pc(v['publie'][1], 2)} ; {num(v['publie'][2], 2)}", f"{v['rejoue'][0]} ; {pc(v['rejoue'][1], 2)} ; {num(v['rejoue'][2], 2)}", "oui" if v["identique"] else "NON"])
    tab(rows, [5.5 * cm, 4.8 * cm, 4.8 * cm, 1.6 * cm])
    p(f"Empreintes SHA-256 de {len(R['empreintes_sorties_publiees'])} sorties publiées des campagnes 1 et 2 : fichier empreintes.csv de l'archive.")
    h2("2.2 Contrôle de la recherche de tickets")
    rows = [["Groupe", "Recherches", "Optimum exact trouvé", "Écart moyen de l'objectif quand raté"]]
    for k, v in R["controle_recherche"].items():
        rows.append([k, v["recherches"], f"{v['optimum_exact_trouve']} ({pp(v['optimum_exact_trouve'] / v['recherches'])})", num(v["ecart_moyen_objectif"], 4)])
    tab(rows, [3 * cm, 3 * cm, 4.5 * cm, 6 * cm])
    h2("2.3 Erreurs trouvées et corrigées")
    p("(1) Distribution des pertes de la campagne 2 calculée sans le coffre (surestimée) ; recalculée exactement ci-dessous. (2) « Dépendance ±5 % » implémentée comme ±2,5 points de chance par sélection. "
      "(3) Comparaison à la référence non appariée en campagne 1. (4) Intervalles des paliers limités à l'échantillonnage du réservoir. (5) Phrase « la cote 2 est la plus défavorable » trop générale (déjà corrigée en campagne 2). "
      "(6) Audit des doublons : faux positifs en Écosse (rencontres multiples). Aucune de ces erreurs ne change un verdict.")
    rows = [["Échantillon / groupe", "Pertes : médiane", "90e centile", "Max", "Tickets perdants"]]
    for k, v in R["pertes_campagne2_corrigees"].items():
        if k.startswith("I"):
            rows.append([k, num(v["median"], 2), num(v["p90"], 2), num(v["max"], 2), v["n"]])
    tab(rows, [4.5 * cm, 3 * cm, 3 * cm, 3 * cm, 3 * cm])
    # --------------------------------------------------------------- 90k
    h1("3. Le parcours à 90 414 € (I2, groupe B_ev)")
    rows = [["Date de décision", "Sélections (cote, score)", "Cote", "Chance clôture", "Résultat", "Capital avant → après", "Coffre"]]
    for t in P9["tickets"]:
        rows.append([t["date"], "<br/>".join(t["selections"]), num(t["cote"], 2), pp(t["chance_cloture"]), t["resultat"], f"{num(t['capital_avant'], 2)} → {num(t['capital_apres'], 2)}", num(t["coffre_apres"])])
    tab(rows, [2.2 * cm, 6.8 * cm, 1.1 * cm, 1.4 * cm, 1.3 * cm, 3.2 * cm, 1.1 * cm])
    p(f"Formation : cinq gains consécutifs entre le 26/12/2023 et le 04/01/2024, dont deux à cote élevée (10,72 puis 6,66). Le coffre est plein dès le premier gain (400 €) ; tout le reste est réinvesti. "
      f"Probabilité de cette série selon les chances de clôture : {pp(P9['proba_de_cette_serie'], 3)} (1 sur {num(1 / P9['proba_de_cette_serie'])}). "
      f"Sur {P9['parcours_dans_l_echantillon']} parcours, on attend {num(P9['esperance_nombre_de_series_aussi_rares'], 2)} série aussi improbable : un événement de chance, ni un signal ni une anomalie. "
      "Le ticket perdant (nul Giannina–Asteras + Sporting, cote 4,06, chance 24 %) engageait 90 414 € : la règle ne prévoit aucune sortie, d'où la perte totale hors coffre.")
    # --------------------------------------------------------------- maths
    h1("4. Démonstrations mathématiques")
    p("<b>Notations.</b> Un parcours part de 100 €, mise tout le capital c sur un ticket de cote o et de chance q (indépendant du passé conditionnellement à l'information de décision), verse au coffre 50 % du retour jusqu'à 400 €, et s'arrête à la première perte. Espérance du ticket : e = q·o − 1.")
    p("<b>Théorème 1 (borne universelle).</b> Si chaque ticket vérifie q·o ≤ 1, la richesse W = capital + coffre est une surmartingale positive : E[W<sub>k+1</sub> | passé] = s + q·o·c ≤ s + c = W<sub>k</sub> (seul le capital c est misé). "
      "Par l'inégalité maximale de Doob (ou arrêt optionnel), P(sup W ≥ X) ≤ W<sub>0</sub>/X = 100/X. Comme capital ≥ X implique W ≥ X, P(atteindre 1 M€) ≤ 1/10 000, quelle que soit la règle de choix. "
      f"Vérification numérique : {len(MA['table'])} cas (cotes 2 à 8, espérance 0 et −3 %), borne violée {MA['borne_violee']} fois.")
    p("<b>Théorème 2 (cote constante).</b> Avec o et q constants, le capital après k gains suit une récurrence déterministe ; si n(X) est le nombre de gains nécessaires, P(atteindre X) = q<sup>n(X)</sup> exactement (loi géométrique du nombre de gains avant la première perte). "
      "Le coffre augmente n(X) : à cote 2, 18 gains au lieu de 14 sans coffre, soit un facteur q<sup>4</sup> ≈ 1/16 à 1/19.")
    rows = [["Cote", "Espérance", "Palier", "Gains (avec coffre)", "Probabilité", "Sans coffre : gains / probabilité", "Borne 100/X", "Injection moyenne avant succès"]]
    for r in MA["table"]:
        if r["palier"] == 1e6:
            rows.append([num(r["cote"], 1), pc(r["esperance"]), "1 M€", r["gains"], rare(r["proba"]), f"{r['sans_coffre_gains']} / {rare(r['sans_coffre_proba'])}", "1 sur 10 000", f"{num(r['injection_moyenne_pour_1_succes'] / 1e6, 1)} M€"])
    tab(rows, [1.1 * cm, 1.6 * cm, 1.3 * cm, 1.9 * cm, 2.6 * cm, 3.6 * cm, 2 * cm, 2.6 * cm])
    p("<b>Théorème 3 (coût attendu).</b> Le bilan moyen d'un parcours vaut e × E[somme des mises], où E[somme des mises] = Σ<sub>k</sub> q<sup>k</sup>·c<sub>k</sub>. Les parcours étant indépendants, le nombre de parcours avant un succès est géométrique de moyenne 1/P : l'injection moyenne avant succès est 100/P. "
      + " ; ".join(f"cote {num(x['cote'], 1)}, e = {pc(x['esperance_ticket'])} : mises moyennes {num(x['mises_moyennes_par_parcours'])} €, bilan moyen {num(x['bilan_moyen_par_parcours'], 2)} € par parcours" for x in MA["esperance_par_parcours"]) + ".")
    p("<b>Théorème 4 (loi du pic).</b> P(pic ≥ c<sub>k</sub>) = q<sup>k</sup> : le pic suit une loi à queue de Pareto, P(pic ≥ x) ≈ (100/x)<sup>α</sup> avec α = ln(1/q)/ln(o) sans coffre. "
      "À cote juste (q·o = 1), α = 1 et la borne du théorème 1 est atteinte ; toute marge donne α > 1. La variance du pic est infinie pour α ≤ 2 : la moyenne empirique des pics n'est pas un indicateur fiable, d'où l'usage des probabilités de palier.")
    p("<b>Proposition 5 (dépendance et erreur d'estimation).</b> Si la chance réelle vaut (1+δ)·q à chaque ticket, ou si un gain multiplie la chance du ticket suivant par r, la probabilité d'atteindre 1 M€ est multipliée par (1+δ)<sup>n</sup> ou r<sup>n−1</sup>, avec n ≈ 10 à 18 gains. "
      "Une erreur de ±5 % sur les chances donne un facteur 0,4 à 2,4 ; c'est la principale incertitude irréductible des estimations extrêmes.")
    o_ = MA["optimum_cote"]
    p("<b>Proposition 6 (cote optimale).</b> À espérance égale et cote constante, la probabilité d'atteindre 1 M€ n'est pas monotone en la cote ; sur la grille 2–20 elle est maximale vers " +
      "; ".join(f"e = {k} : cote {num(v['cote'], 2)}, 1 sur {num(v['un_sur'])} (cote 2 : 1 sur {num(v['cote2_un_sur'])})" for k, v in o_.items()) +
      ". En pratique, la marge grandit avec la cote (biais des outsiders), ce qui annule une partie de ce gain théorique.")
    rows = [["Cote", "Chance", "Palier", "Analytique", "Monte-Carlo (2 M de parcours)", "IC 95 %"]]
    for x in MA["monte_carlo"]:
        rows.append([num(x["cote"], 1), pp(x["chance"], 2), num(x["palier"]), f"{x['analytique']:.2e}", f"{x['monte_carlo']:.2e}", f"[{x['ic95'][0]:.2e} ; {x['ic95'][1]:.2e}]"])
    tab(rows, [1.4 * cm, 1.6 * cm, 1.6 * cm, 2.6 * cm, 4 * cm, 5 * cm])
    p("Le Monte-Carlo direct retrouve l'analytique aux paliers modérés ; à 1 M€ il faudrait des milliards de parcours, d'où la simulation conditionnelle pondérée (section 6).")
    # --------------------------------------------------------------- données
    h1("5. Validation indépendante")
    h2("5.1 Données gratuites disponibles (inventaire)")
    rows = [["Source", "Contenu", "Horodatage", "Usage ici"],
            ["football-data.co.uk (championnats principaux)", "1N2, plus/moins 2,5, handicap asiatique ; cotes d'avant-match et de clôture (depuis 2019-20) ; Pinnacle, Bet365, Bwin, William Hill, Betfair, max, moyenne", "Non : relevé d'avant-match vendredi/mardi après-midi, clôture au coup d'envoi", "Base des trois campagnes ; I3"],
            ["football-data.co.uk (fichiers « new », 16 pays)", "1N2 de clôture seulement (Pinnacle, Bet365, Betfair, max, moyenne)", "Clôture", "I4"],
            ["Pinnacle (API publique)", "Cotes en direct", "Oui", "Fermée le 23/07/2025 ; colonne PS absente après mi-janvier 2026"],
            ["The Odds API (offre gratuite)", "Cotes actuelles de nombreux bookmakers dont Pinnacle (selon région)", "Oui", "Utilisée par l'appli ; quota mensuel limité ; pas d'historique gratuit"],
            ["API-Football (offre gratuite)", "Calendrier, résultats, statistiques, quelques cotes", "Partiel", "Utilisée par l'appli ; quota quotidien limité"],
            ["Double chance, BTTS", "Aucune source gratuite historique de cotes réelles trouvée", "—", "Exclues (pas de cotes inventées)"],
            ["Statistiques avancées (xG)", "Sources gratuites partielles ; le scraping de sites est exclu par les règles du projet", "—", "Non utilisées en campagne 3"]]
    tab(rows, [3.6 * cm, 6 * cm, 3.6 * cm, 4.3 * cm])
    h2("5.2 Échantillon I3 (jamais consulté) : 17 championnats 2019-21, 10 championnats 2021-23")
    a3 = R["audit_I3"]
    p(f"Matchs par saison : {', '.join(f'{k} : {num(v)}' for k, v in a3['matchs'].items())} ; résultats manquants {a3['resultat_manquant']} ; incohérences score/résultat {a3['incoherences_score_resultat']}.")
    rows = [["Groupe", "Tickets", "Taux (attendu)", "Cote moy.", "Espérance clôture", "IC 95 %", "Rend. réalisé", "IC 95 %", "Bilan net", "Capital max"]]
    for g in GROUPS:
        v = G3[g]; q = v["parcours"]
        rows.append([g, v["tickets"], f"{pp(v['taux'])} ({pp(v['taux_attendu_reference'])})", num(v["cote_moy"], 2), pc(v["ev_cloture"]), ci(v["ev_cloture_ic95"]), pc(v["rendement_moyen_par_ticket"]), ci(v["rendement_ic95"]), num(q["bilan_net"]), num(q["capital_max"])])
    tab(rows, [1.7 * cm, 1.2 * cm, 2 * cm, 1.2 * cm, 1.5 * cm, 2.4 * cm, 1.5 * cm, 2.4 * cm, 1.5 * cm, 1.6 * cm])
    rows = [["Comparaison appariée (B − A)", "Créneaux", "Différence", "IC 95 %", "Holm"]]
    for k, v in ap.items():
        rows.append([k, v["creneaux"], pc(v["difference"]), ci(v["ic95"]), "rejet de « pas pire »" if holm.get(k, {}).get("rejet") else "non significatif"])
    tab(rows, [5 * cm, 2 * cm, 2.5 * cm, 4 * cm, 4 * cm])
    h2("5.3 Robustesse de l'espérance positive de I3 (analyse ajoutée après lecture)")
    rows = [["Groupe", "Pinnacle", "Consensus hors Pinnacle", "Consensus robuste", "Par saison", "Par bookmaker (tickets, espérance)"]]
    for g in ("A_ev", "B_ev", "C_ev", "BONS_PRIX"):
        v = C["robustesse_I3"][g]
        rows.append([g, pc(v["par_reference"]["pinnacle"]), pc(v["par_reference"]["consensus_hors_pinnacle"]), pc(v["par_reference"]["consensus_robuste"]),
                     ", ".join(f"{k} {pc(x)}" for k, x in v["par_saison"].items()), ", ".join(f"{k} {x[0]} / {pc(x[1])}" for k, x in v["par_bookmaker"].items())])
    tab(rows, [1.8 * cm, 1.6 * cm, 2.2 * cm, 2 * cm, 4.6 * cm, 5.3 * cm])
    p("Lecture : pour les règles à espérance estimée maximale, le signe dépend de la référence de clôture (positif contre Pinnacle, négatif contre le consensus) : ce n'est pas un avantage robuste. "
      "La règle « bons prix » reste positive contre les trois références, sur chaque saison et chaque bookmaker.")
    h2("5.4 Règle « bons prix » : réplication complémentaire et méta-analyse (ajoutées après lecture)")
    rows = [["Échantillon", "Tickets", "Espérance clôture", "IC 95 %", "Consensus hors Pinnacle", "Rend. réalisé", "Bilan net"]]
    rows.append(["I3 (gelé)", G3["BONS_PRIX"]["tickets"], pc(G3["BONS_PRIX"]["ev_cloture"]), ci(G3["BONS_PRIX"]["ev_cloture_ic95"]), pc(C["robustesse_I3"]["BONS_PRIX"]["par_reference"]["consensus_hors_pinnacle"]), pc(G3["BONS_PRIX"]["rendement_moyen_par_ticket"]), num(G3["BONS_PRIX"]["parcours"]["bilan_net"])])
    for k, v in C["bons_prix_replication"].items():
        rows.append([k, v["tickets"], pc(v["ev_cloture"]), ci(v["ev_cloture_ic95"]), pc(v["par_reference"]["consensus_hors_pinnacle"]), pc(v["rendement_moyen_par_ticket"]), num(v["bilan_net"])])
    tab(rows, [2.5 * cm, 1.5 * cm, 2.4 * cm, 3.4 * cm, 2.8 * cm, 2.2 * cm, 2 * cm])
    p(f"Méta-analyse à effets aléatoires sur {M['k']} strates saison × échantillon ({num(M['tickets'])} tickets) : {pc(M['effets_aleatoires'])} {ci(M['ic95'])} ; hétérogénéité Q = {num(M['Q'], 1)}, p = {num(M['p_heterogeneite'], 4)}, τ = {pp(M['tau'])} ; "
      f"intervalle de prédiction pour une nouvelle saison {ci(M['intervalle_de_prediction_nouvelle_saison'])}. En gains réels : {pc(M['rendement_realise'])} ± {pp(M['rendement_realise_erreur_type'])} (erreur-type). "
      f"Avec un écart-type de {num(M['ecart_type_par_ticket'], 2)} par ticket, il faudrait environ {num(M['tickets_necessaires_pour_detecter_l_effet_en_gains_reels'])} tickets pour détecter l'effet moyen par les gains (puissance 80 %).")
    h2("5.5 Échantillon I4 (16 championnats hors Europe principale, clôture seulement)")
    I4 = R["I4"]; rows = [["Ensemble", "Paris", "Espérance annoncée", "Rendement réalisé", "IC 95 %", "Taux (attendu)"]]
    for k, v in I4.items():
        if isinstance(v, dict) and "rendement_realise" in v:
            rows.append([k, num(v["n"]), pc(v["esperance_annoncee"]), pc(v["rendement_realise"]), ci(v["ic95"]), f"{pp(v['taux'])} ({pp(v['attendu'])})"])
    tab(rows, [5.5 * cm, 1.4 * cm, 2.4 * cm, 2.4 * cm, 3.4 * cm, 2.4 * cm])
    p(f"{num(I4['matchs'])} matchs ({I4['periode'][0]} – {I4['periode'][1]}), cotes Bet365 et Pinnacle de clôture disponibles sur une partie seulement. La décision étant supposée au coup d'envoi, l'espérance à la clôture n'est pas testable "
      "et la ligne « bons prix » est sélectionnée sur l'information de clôture elle-même (tautologique). I4 sert de contrôle : les chances de clôture sont bien calibrées et les rendements réalisés suivent la marge.")
    h2("5.6 Verdicts des hypothèses gelées")
    tab([["", "Hypothèse", "Résultat", "Verdict"]] + [list(v) for v in V], [0.9 * cm, 4.2 * cm, 9.2 * cm, 3.2 * cm])
    # --------------------------------------------------------------- rare events
    h1("6. Événements rares : comparaison des méthodes")
    rows = [["Réservoir", "Tickets", "Analytique (constante)", "Simulation conditionnelle (IC)", "Ajust. dépendance", "Calibration (IC) → fourchette", "Chances −5 %"]]
    for k, v in ER.items():
        if k.split()[1] in ("I2", "I3"):
            sc = v["simulation_conditionnelle"]["1000000"]; u = v["incertitude_probabilites"]
            rows.append([k, v["tickets"], rare(v["analytique_constant"]["1000000.0"] if "1000000.0" in v["analytique_constant"] else v["analytique_constant"].get("1000000")),
                         f"{rare(sc['p'])} [{sc['ic'][0]:.1e} ; {sc['ic'][1]:.1e}]", f"×{num(v['markov']['ratio_apres_gain'], 2)}/gain → {rare(v['markov']['palier_1M_si_ratio_applique'])}",
                         f"{num(u['calibration_gains_sur_attendus'], 2)} [{num(u['ic95'][0], 2)} ; {num(u['ic95'][1], 2)}] → {rare(u['palier_1M_bas'])} à {rare(u['palier_1M_haut'])}", rare(v["degradation"]["chance −5 %"])])
    tab(rows, [1.9 * cm, 1.2 * cm, 2.2 * cm, 3.4 * cm, 2.7 * cm, 4 * cm, 2.1 * cm])
    p("Méthodes : analytique à cote et chance constantes (moyennes du réservoir) ; simulation conditionnelle pondérée (tirages dans le réservoir, poids Π q, sans biais sous indépendance) ; bootstrap en blocs de la séquence historique "
      "(n'atteint jamais 1 M€ sur des périodes de 2 à 4 ans : inutilisable pour ce palier) ; ajustement de dépendance (rapport de réussite après un gain, appliqué n−1 fois) ; incertitude de calibration (gains / attendus) et dégradation. "
      "Conclusion : la simulation conditionnelle est la seule méthode utilisable à 1 M€ ; son intervalle bootstrap (±10 %) sous-estime fortement l'incertitude réelle, qui est d'un facteur 2 à 10 selon la calibration et la dépendance.")
    rows = [["Palier", "Prédit (somme sur 15 réservoirs)", "Observé", "Intervalle de Poisson 95 %", "Compatible"]]
    for k, v in V5.items():
        rows.append([f"{k} €", num(v["predit"], 1), v["observe"], f"{v['intervalle_poisson_95'][0]}–{v['intervalle_poisson_95'][1]}", "oui" if v["compatible"] else "non"])
    tab(rows, [2.5 * cm, 4.5 * cm, 2 * cm, 4 * cm, 2.5 * cm])
    # --------------------------------------------------------------- structural
    h1("7. Décomposition structurelle du risque")
    for g, v in RS.items():
        h2(g + " (tickets I1 + I2 + I3)")
        rows = [["Variante", "Probabilité 1 M€ par parcours", "Espérance ticket", "Mises moyennes / parcours", "Bilan moyen / parcours", "Injection moyenne avant succès"]]
        for k, x in v.items():
            rows.append([k, rare(x["proba_1M_par_parcours"]), pc(x["esperance_ticket"]), num(x["mises_moyennes_par_parcours"], 1) + " €", num(x["bilan_moyen_par_parcours"], 1) + " €", (num(x["injection_moyenne_avant_succes"] / 1e6, 1) + " M€") if x["injection_moyenne_avant_succes"] else "—"])
        tab(rows, [5 * cm, 3 * cm, 2 * cm, 2.6 * cm, 2.4 * cm, 2.6 * cm])
    p("Lecture : le coffre est le mécanisme qui pèse le plus sur la probabilité d'atteindre 1 M€ (facteur 2 à 14 selon la règle) ; il protège le bilan en contrepartie. "
      "Supprimer toute marge change peu la probabilité (facteur 1 à 2 : le gain d'espérance est petit devant la structure tout-ou-rien). Une erreur de calibration de 3 % ou des cotes 5 % plus basses la réduisent d'un facteur 1,2 à 3,6. "
      "Ce qui domine l'échec est donc la structure du parcours (nombre de gains consécutifs nécessaires), pas le choix des matchs.")
    # --------------------------------------------------------------- contre-expertise
    h1("8. Contre-expertise (chercheur contre auditeur)")
    tab([["Objection de l'auditeur", "Réponse du chercheur (preuve)", "Statut"]] + [list(o) for o in OBJECTIONS], [5 * cm, 9.3 * cm, 3.2 * cm])
    # --------------------------------------------------------------- answers
    h1("9. Réponses aux questions du mandat et verdict")
    qa = [["Question", "Réponse"],
          ["Existe-t-il un avantage statistique démontré ?", "Non au sens fort. Seule la règle « bons prix » montre une valeur moyenne positive à la clôture (+1,2 %), hétérogène et non confirmée par les gains. Aucun modèle ne bat le marché."],
          ["Les résultats sont-ils reproductibles ?", "Oui : rejeu identique, gels horodatés, code et graines publiés, tests automatiques."],
          ["Les estimations d'événements rares sont-elles fiables ?", "Aux paliers observables oui (V5) ; à 1 M€ seulement à un facteur 2 à 10 près."],
          ["Quelles sont les limites théoriques ?", "1 sur 10 000 au mieux sans avantage (théorème 1) ; avec les règles et marges réelles, 1 sur 40 000 à 1 sur 450 000 par parcours."],
          ["Quelle part relève du hasard ?", "Les pics observés (90 414 €, 155 515 € sur I3) sont expliqués par la chance : leur fréquence est celle prédite par le modèle sans avantage."],
          ["Quelles incertitudes sont irréductibles ?", "Heure des cotes, disparition des cotes Pinnacle d'avant-match, dépendance et calibration aux paliers extrêmes, puissance statistique."],
          ["L'objectif est-il scientifiquement défendable ?", "Non."],
          ["Verdict", "<b>NON VALIDÉ</b> pour l'objectif 1 M€ ; <b>INCONCLUSIF</b> pour l'avantage « bons prix » (positif en moyenne à la clôture, non démontré en gains, instable)."]]
    tab(qa, [5 * cm, 12.5 * cm], small=False)
    # --------------------------------------------------------------- reproducibility
    h1("10. Reproductibilité")
    p("Commandes : <font face='Courier'>bash run_all.sh</font> rejoue les trois campagnes (données gratuites téléchargées automatiquement). Campagne 3 seule : <font face='Courier'>python3 -m r1m.campaign3 &amp;&amp; python3 -m r1m.report3</font>. "
      f"Graines : campagne 1 20261220, campagne 2 20261221, campagne 3 20261222. Durée de la campagne 3 : {R['secondes']} s. Gels : campagne 1 {sha1}, campagne 2 {sha2}, campagne 3 {sha3}. "
      "Empreintes des données sources, des sorties et du code : empreintes.csv. Aucun pari réel, aucune donnée payante, aucune cote inventée.")
    SimpleDocTemplate(f"{O}/rapport_campagne_finale.pdf", pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm, topMargin=1.4 * cm, bottomMargin=1.4 * cm,
                      title="Road to 1 M€ — campagne finale").build(st)


def consolidate():
    from pypdf import PdfWriter
    w = PdfWriter()
    for f in (f"{O}/rapport_campagne_finale.pdf", "out/rapport_road_to_1M.pdf", "out2/rapport_road_to_1M_une_ou_deux_selections.pdf"):
        w.append(f)
    w.write(f"{O}/rapport_consolide_road_to_1M.pdf")


def exports():
    R = json.load(open(f"{O}/resultats.json"))
    # registre exhaustif des trois campagnes
    rows = []
    for f, camp in (("out/registre_recherches.csv", "1"), ("out2/registre_experiences.csv", "2")):
        for r in csv.DictReader(open(f)):
            rows.append({"campagne": camp, "piste": r.get("piste"), "hypothese": r.get("hypothese"), "methode": r.get("methode_configuration") or r.get("methode"), "resultat": r.get("resultat"),
                         "incertitude": r.get("incertitude"), "decision": r.get("decision"), "justification": r.get("justification")})
    for k, v in R["verdicts"].items():
        rows.append({"campagne": "3", "piste": k, "hypothese": v["hypothese"], "methode": "gelée avant ouverture de I3/I4", "resultat": v["resultat"], "incertitude": "IC 95 % bootstrap en blocs", "decision": v["verdict"], "justification": "section 5.6"})
    for k, lab in (("audit", "Audit et reproduction des campagnes 1-2"), ("recherche", "Recherche en faisceau contre exhaustive"), ("90k", "Reconstruction du parcours 90 414 €"),
                   ("maths", "Bornes et lois exactes"), ("rares", "Comparaison des méthodes d'événements rares"), ("risque", "Décomposition structurelle du risque"),
                   ("robustesse", "Robustesse de l'espérance I3 (après lecture)"), ("meta", "Réplication et méta-analyse « bons prix » (après lecture)")):
        rows.append({"campagne": "3", "piste": lab, "hypothese": "—", "methode": "voir rapport", "resultat": "voir rapport", "incertitude": "—", "decision": "documenté", "justification": "rapport_campagne_finale.pdf"})
    pd.DataFrame(rows).to_csv(f"{O}/registre_exhaustif_3_campagnes.csv", index=False)
    pd.DataFrame(R["objections"]).to_csv(f"{O}/audit_contradictoire.csv", index=False)
    rows = []
    for v in R["mathematiques"]["table"]:
        rows.append(v)
    pd.DataFrame(rows).to_csv(f"{O}/demonstrations_verification_numerique.csv", index=False)
    # empreintes
    H = []
    files = sorted(set(glob.glob("cache*/*.csv") + glob.glob("r1m/*.py") + glob.glob("tests/*.py") + glob.glob("out*/*.json") + glob.glob("out*/*.csv") + glob.glob("out*/*.pdf") + glob.glob("out*/*.sha256")))
    for f in files:
        if "empreintes" in f:
            continue
        H.append({"fichier": f, "sha256": hashlib.sha256(open(f, "rb").read()).hexdigest(), "octets": os.path.getsize(f)})
    pd.DataFrame(H).to_csv(f"{O}/empreintes.csv", index=False)


if __name__ == "__main__":
    build(); consolidate(); exports()
