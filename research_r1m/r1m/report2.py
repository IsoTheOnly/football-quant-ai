"""Rapport PDF complémentaire (une ou deux sélections) et exports de la campagne 2."""
from __future__ import annotations
import csv, json, os
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from .report import FONT, FONTB, pc, pp, num, ci, rare
from .probs import holm

O = "out2"
SAMPLES = [("dev", "Développement — 7 championnats, 2023-25 (déjà utilisé en campagne 1)"), ("I1 (7 championnats, 2021-23)", "Indépendant I1 — 7 championnats, 2021-23"),
           ("I2 (10 autres championnats, 2023-26)", "Indépendant I2 — 10 autres championnats, 2023-26"), ("Exploratoire (7 championnats, 2025-26)", "Exploratoire — 7 championnats, 2025-26 (déjà consulté)")]
GROUPS = ["A_p", "B_p", "C_p", "A_ev", "B_ev", "C_ev"]


def build():
    R = json.load(open(f"{O}/resultats.json")); sha = open(f"{O}/gel_campagne2.sha256").read().split()[0]
    ss = getSampleStyleSheet()
    H1 = ParagraphStyle("h1", parent=ss["Heading1"], fontName=FONTB, fontSize=15, spaceAfter=6); H2 = ParagraphStyle("h2", parent=ss["Heading2"], fontName=FONTB, fontSize=12, spaceAfter=4)
    B = ParagraphStyle("b", parent=ss["BodyText"], fontName=FONT, fontSize=9, leading=12); S = ParagraphStyle("s", parent=B, fontSize=7.3, leading=9.2)
    st = []
    h1 = lambda t: st.append(Paragraph(t, H1)); h2 = lambda t: st.append(Paragraph(t, H2)); p = lambda t: st.append(Paragraph(t, B))
    def tab(rows, w=None, small=True):
        t = Table([[Paragraph(str(c), S if small else B) for c in r] for r in rows], colWidths=w, repeatRows=1)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e0e0e0")), ("VALIGN", (0, 0), (-1, -1), "TOP")])); st.append(t); st.append(Spacer(1, 6))
    # Holm dans le sens de H1 (B moins bon que A) sur les échantillons indépendants
    H1res = {}
    for key, lab in SAMPLES:
        ap = R[key]["apparie"]; pv = {k: 1 - v["p_second_meilleur"] for k, v in ap.items() if v and ("A_" in k.split(" vs ")[0] or k.startswith("A vs B")) and ("B" in k.split(" vs ")[1] if " vs " in k else True)}
        pv = {k: v for k, v in pv.items() if k.startswith("A_p vs B") or k.startswith("A_ev vs B") or k.startswith("A vs B")}
        H1res[key] = holm(pv)
    I1, I2 = R["I1 (7 championnats, 2021-23)"], R["I2 (10 autres championnats, 2023-26)"]
    h1("Road to 1 M€ — campagne complémentaire : une ou deux sélections")
    p("<b>Réponse courte.</b> Oui, le nombre de sélections a un effet identifiable et stable : à créneau égal, un ticket à deux sélections perd davantage qu'un simple "
      f"(chance maximale : {pc(I1['apparie']['A_p vs B_p']['difference'])} sur l'échantillon indépendant I1, {pc(I2['apparie']['A_p vs B_p']['difference'])} sur I2, intervalles excluant 0). "
      "Mais cet effet n'est pas propre au nombre de sélections : il s'explique entièrement par la marge, payée une fois par sélection. À cote totale et marge cumulée égales, "
      f"le coefficient « deux sélections » devient nul ou légèrement positif ({pc(I1['structure']['controle_cote_et_marge']['two']['coef'])} sur I1, {pc(I2['structure']['controle_cote_et_marge']['two']['coef'])} sur I2). "
      "Aucune dépendance robuste entre matchs n'a été trouvée, et les erreurs de calibration ne s'amplifient pas dans les doubles. Aucun groupe n'a d'espérance positive.")
    p(f"<b>Intégrité.</b> Les hypothèses et les six configurations ont été gelées (SHA-256 <font size=7>{sha}</font>) après le développement et avant d'ouvrir deux échantillons jamais utilisés : "
      "I1 (les 7 championnats en 2021-22 et 2022-23, qui ne servaient qu'à initialiser des variables sportives) et I2 (10 autres championnats, 2023-24 à 2025-26). "
      "La saison 2025-26 des 7 championnats, déjà consultée, est présentée comme exploratoire.")
    # ------------------------------------------------ audit
    h1("1. Audit de la campagne précédente")
    A = R["audit_campagne1"]
    rows = [["Point", "Constat"],
            ["Reproductibilité", f"Référence 2025-26 rejouée : {A['reproduction_REF_test']['rejoue'][0]} tickets, {pc(A['reproduction_REF_test']['rejoue'][1])} — identique au rapport : {'oui' if A['reproduction_REF_test']['identique'] else 'non'}."],
            ["Cohérence exports / rapport", f"tickets_test_REF.csv : {A['coherence_exports']['tickets_csv']} tickets, taux {pp(A['coherence_exports']['taux_csv'])} = rapport."],
            ["Causalité", f"{A['causalite']['releve_suppose_hors_vendredi_mardi']} matchs ({pp(A['causalite']['part'], 2)}) avec un relevé supposé la veille (vendredi ou mardi avant 16:00). " + A["causalite"]["cloture_jamais_utilisee_pour_choisir"] + "."],
            ["Disponibilité simultanée", "Les cotes d'un même relevé sont supposées simultanées (même fichier) ; non vérifiable sans horodatage."],
            ["Retrait de marge", "Proportionnel par défaut, Shin pour la règle à espérance maximale ; autres méthodes en contre-test."],
            ["Parcours et coffre", A["coffre"]],
            ["Indépendance", "Campagne 1 : une seule corrélation (victoires à domicile, même jour, même championnat). Insuffisant : approfondi ici (section 4)."],
            ["Intervalles", A["intervalles"]["esperance"] + " ; " + A["intervalles"]["comparaison_a_la_reference"] + " ; " + A["intervalles"]["paliers"] + "."],
            ["Pinnacle", A["pinnacle"] + "."],
            ["Rendements", f"Pondéré : {A['rendements']['pondere']}. Exemple 2025-26 (non pondéré / pondéré) : REF {pc(A['rendements']['exemple']['REF'][0])} / {pc(A['rendements']['exemple']['REF'][1])}, EV_shin_0.3 {pc(A['rendements']['exemple']['EV_shin_0.3'][0])} / {pc(A['rendements']['exemple']['EV_shin_0.3'][1])}."],
            ["Deux sélections déjà étudiées", " ; ".join(A["configurations_deux_selections_deja_etudiees"]) + ". Composition réelle : " + ", ".join(f"{k} {v}" for k, v in A["selections_par_ticket_campagne1"].items()) + "."]]
    tab(rows, [4 * cm, 13.5 * cm])
    c2 = A["affirmation_cote_2"]
    p("<b>Affirmation « la cote 2 est la plus défavorable ».</b> " + c2["conclusion"] + " Grille 2,00–12,00 par pas de 0,05 : " +
      "; ".join(f"{k} : pire {v['pire_cote']} (1 sur {num(v['pire_un_sur'])}), meilleure {v['meilleure_cote']} (1 sur {num(v['meilleure_un_sur'])})" for k, v in c2.items() if k != "conclusion") +
      ". La formulation du premier rapport est donc trop générale : elle vaut à espérance égale et cote constante, pas « systématiquement ».")
    # ------------------------------------------------ groupes
    h1("2. Les trois groupes")
    p("A : exactement une sélection. B : exactement deux sélections (deux matchs distincts). C : une ou deux. Chacun avec deux objectifs : chance maximale (_p, probabilités Pinnacle proportionnelles) et espérance estimée maximale (_ev, probabilités Shin). "
      "Chance minimale de 30 % par sélection, cote totale ≥ 2, Bet 365 / Bwin / William Hill, 1N2 et plus/moins de 2,5 buts (cotes réelles seulement).")
    for key, lab in SAMPLES:
        h2(lab)
        G = R[key]["groupes"]
        rows = [["Groupe", "Tickets (1/2 sél.)", "Taux (attendu)", "Cote moy. / méd.", "Espérance clôture", "IC 95 %", "Rend. non pondéré", "Rend. pondéré", "Parcours / coffres pleins", "Injecté", "Bilan net", "Capital max", "n effectif / effet détectable"]]
        for g in GROUPS:
            v = G[g]; q = v["parcours"]; s = v.get("selections", {})
            rows.append([g, f"{v['tickets']} ({s.get('1', 0)}/{s.get('2', 0)})", f"{pp(v['taux'])} ({pp(v['taux_attendu_reference'])})", f"{num(v['cote_moy'], 2)} / {num(v['cote_med'], 2)}", pc(v["ev_cloture"]), ci(v["ev_cloture_ic95"]),
                         pc(v["rendement_moyen_par_ticket"]), pc(q["rendement_pondere"]), f"{q['parcours']} / {q['coffres_pleins']}", num(q["injecte"]), num(q["bilan_net"]), num(q["capital_max"]),
                         f"{v['taille_effective']['n_effectif']} / ±{pp(v['taille_effective']['effet_detectable_80'])}"])
        tab(rows, [w * cm for w in (1.0, 1.5, 1.6, 1.4, 1.3, 2.1, 1.3, 1.3, 1.4, 1.1, 1.2, 1.2, 1.6)])
    p("« Effet détectable » : écart d'espérance par ticket que l'échantillon détecterait avec une puissance de 80 % (2,8 erreurs-types, taille effective corrigée de l'autocorrélation). "
      "Avec 100 à 550 tickets, seuls les écarts d'environ 1 à 2 points sont détectables : une absence de différence plus petite n'est pas une preuve d'absence.")
    # ------------------------------------------------ apparié
    h1("3. Comparaisons appariées par créneau")
    p("À chaque créneau de décision (09:00 et 18:00), on calcule le meilleur ticket de chaque groupe sur les mêmes matchs disponibles, sans tenir compte d'un ticket ouvert : la différence d'espérance est appariée. "
      "Intervalle à 95 % par bootstrap en blocs hebdomadaires ; correction de Holm sur les comparaisons A contre B de chaque échantillon (hypothèse H1 : B moins bon que A).")
    rows = [["Comparaison"] + [lab.split(" —")[0] for _, lab in SAMPLES]]
    keys = list(R["dev"]["apparie"].keys())
    for k in keys:
        row = [k]
        for key, _ in SAMPLES:
            v = R[key]["apparie"].get(k)
            if not v:
                row.append("—"); continue
            h = H1res[key].get(k)
            row.append(f"{pc(v['difference'])} {ci(v['ic95'])}<br/>cotes {num(v['cote_moy'][0], 2)} / {num(v['cote_moy'][1], 2)}, n = {v['creneaux']}" + (f"<br/>Holm : {'significatif' if h['rejet'] else 'non'}" if h else ""))
        rows.append(row)
    tab(rows, [4.2 * cm, 3.3 * cm, 3.3 * cm, 3.3 * cm, 3.3 * cm])
    p("Lecture : un chiffre négatif veut dire que le second groupe fait moins bien. B est moins bon que A dans presque tous les cas, y compris à cote totale identique (bandes 2–2,3 et 3–5), "
      "sauf trois cas non significatifs sur I1 (espérance maximale et bandes 2,3–3 et 3–5). C ne diffère pas de A : quand on autorise deux sélections, l'optimum reste presque toujours un simple.")
    # ------------------------------------------------ structure
    h1("4. Ce qui explique la différence")
    h2("Univers de tickets candidats (tous les simples, échantillon de doubles, à chaque relevé)")
    rows = [["Échantillon", "Simples / doubles", "Effet « deux sélections » brut", "à cote égale", "à cote et marge égales", "Coefficient de log(1 + marge)"]]
    for key, lab in SAMPLES:
        s = R[key]["structure"]; u = R[key]["univers"]
        rows.append([lab.split(" —")[0], f"{num(u['simples'])} / {num(u['doubles'])}", f"{pc(s['sans_controle']['two']['coef'])} {ci(s['sans_controle']['two']['ic95'])}", f"{pc(s['controle_cote']['two']['coef'])} {ci(s['controle_cote']['two']['ic95'])}",
                     f"{pc(s['controle_cote_et_marge']['two']['coef'])} {ci(s['controle_cote_et_marge']['two']['ic95'])}", f"{num(s['controle_cote_et_marge']['lm']['coef'], 2)}"])
    tab(rows)
    p("Mathématiquement, l'espérance d'un double vaut (1 + e₁)(1 + e₂) − 1 ≈ e₁ + e₂ : deux sélections à −5 % donnent environ −10 %. Le coefficient de la marge proche de −1 confirme que l'espérance suit la marge cumulée presque un pour un. "
      "Une fois la marge contrôlée, deux sélections ne coûtent rien de plus. La variance d'un double à cote égale est la même que celle d'un simple de même cote (un seul résultat gagnant ou perdant), mais l'erreur de probabilité se cumule : "
      "une surestimation de x % sur chaque sélection devient environ 2x % sur le double (contre-test « probabilités +5 % »).")
    h2("Par bande de cote totale et par marché (développement)")
    d = R["dev"]["structure"]
    rows = [["Bande", "Simples : n, espérance, marge", "Doubles : n, espérance, marge"]]
    for b, v in d["par_bande"].items():
        rows.append([b.replace(".", ","), *[f"{num(v[n]['n'])}, {pc(v[n]['ev'])}, marge {pp(v[n]['marge_moy'])}" if n in v else "—" for n in ("1", "2")]])
    tab(rows, [3 * cm, 7 * cm, 7 * cm])
    rows = [["Marché", "n", "Espérance à la clôture", "Marge moyenne (Bet 365)"]] + [[k, num(v["n"]), pc(v["ev"]), pp(v["marge_moy"])] for k, v in d["par_marche"].items()]
    tab(rows, [5 * cm, 3 * cm, 4 * cm, 4 * cm])
    p("1N2 et plus/moins de 2,5 buts ont des marges et des espérances voisines (environ −5,5 à −6 % pour un simple). Double chance et « les deux équipes marquent » : aucune cote historique réelle gratuite ; non étudiés comme transactions.")
    h2("Dépendance entre matchs")
    rows = [["Sous-groupe"] + [lab.split(" —")[0] for _, lab in SAMPLES]]
    for k in ["tous", "meme_championnat", "championnats_differents", "meme_jour", "jours_differents", "deux_favoris", "marches 1N2+1N2", "marches 1N2+OU", "marches OU+OU"]:
        rows.append([k.replace("_", " ")] + [(lambda v: "—" if not v else f"{num(v['observe_sur_attendu'], 3)} {('[' + num(v['ic95'][0], 3) + ' ; ' + num(v['ic95'][1], 3) + ']')}, ρ {num(v['correlation_residus'], 3)}")(R[key]["dependance"].get(k)) for key, _ in SAMPLES])
    tab(rows, [3.5 * cm, 3.5 * cm, 3.5 * cm, 3.5 * cm, 3.5 * cm])
    p("Rapport « doubles gagnés observés / attendus (produit des chances de clôture) » ; 1 = indépendance ; ρ = corrélation des résidus. Un seul sous-groupe s'écarte en développement (deux favoris, 1,08) et un en exploratoire (même championnat, 1,05) ; "
      "aucun des deux ne se retrouve sur les échantillons indépendants. Avec une vingtaine de sous-groupes par échantillon, un ou deux écarts sont attendus par hasard. Les résultats par championnat et par année sont dans resultats.json. "
      "Conclusion : aucune dépendance étayée ; l'hypothèse d'indépendance est conservée, avec un contre-test à ±5 % sur la chance jointe.")
    h2("Calibration : simples et doubles")
    rows = [["Échantillon", "Écart moyen de calibration — simples", "doubles"]] + [[lab.split(" —")[0], pp(R[key]["calibration"]["ece_1"], 2), pp(R[key]["calibration"]["ece_2"], 2)] for key, lab in SAMPLES]
    tab(rows, [6 * cm, 5 * cm, 5 * cm])
    p("Les doubles ne sont pas moins bien calibrés que les simples (le produit de deux chances bien calibrées reste bien calibré en l'absence de dépendance) : pas d'amplification observée des erreurs.")
    # ------------------------------------------------ robustesse
    h1("5. Contre-tests (échantillons indépendants)")
    for key in ["I1 (7 championnats, 2021-23)", "I2 (10 autres championnats, 2023-26)"]:
        h2(key)
        ct = R[key]["contre_tests"]; ks = list(ct["A_ev"].keys())
        rows = [["Contre-test", "A_ev", "B_ev", "C_ev", "B_p"]] + [[k, *[pc(ct[g].get(k, {}).get("ev_cloture")) for g in ["A_ev", "B_ev", "C_ev", "B_p"]]] for k in ks]
        tab(rows, [8 * cm, 2.3 * cm, 2.3 * cm, 2.3 * cm, 2.3 * cm])
    p("Le classement A ≈ C > B tient sous toutes les dégradations, y compris cumulées ; les doubles se dégradent environ deux fois plus vite quand les cotes baissent (la marge supplémentaire est payée deux fois). "
      "Seuls quelques trimestres isolés montrent B à égalité ou devant A, sans significativité.")
    # ------------------------------------------------ parcours
    h1("6. Parcours et paliers")
    rows = [["Échantillon", "Groupe", "1 000 €", "10 000 €", "1 M€"]]
    for key, lab in SAMPLES[1:3]:
        for g, v in R[key]["paliers"].items():
            rows.append([lab.split(" —")[0], g, rare(v["1000"]), rare(v["10000"]), rare(v["1000000"])])
    tab(rows, [5 * cm, 2 * cm, 3 * cm, 3 * cm, 3.5 * cm])
    p("Extrapolation, pas observation : simulation conditionnelle pondérée par les chances de clôture, tickets tirés indépendamment dans le réservoir de chaque groupe ; seuls les ordres de grandeur comptent. "
      "B_ev atteint les hauts paliers un peu plus souvent que A_ev (cotes plus hautes, environ 5 contre 2,7) malgré une espérance un peu moins bonne : c'est l'effet de structure du coffre (section 1), pas un avantage. "
      "Observé : capitaux maximaux par groupe dans les tableaux de la section 2.")
    rows = [["Échantillon", "Groupe", "Bloc", "P(bilan > 0)", "Bilan médian"]]
    for key, lab in SAMPLES[1:3]:
        for g, L in R[key]["bootstrap"].items():
            for b in L:
                rows.append([lab.split(" —")[0], g, f"{b['bloc']}{' stationnaire' if b['stationnaire'] else ''}", pp(b["proba_bilan_positif"], 2), num(b["bilan_median"])])
    tab(rows, [5 * cm, 2 * cm, 3 * cm, 3 * cm, 3 * cm])
    # ------------------------------------------------ comparaison campagne 1
    h1("7. Comparaison avec la campagne précédente (références inchangées)")
    E = R["Exploratoire (7 championnats, 2025-26)"]["groupes"]
    tab([["Indicateur (2025-26)", "REF", "EV_shin_0.3", "A_ev (expl.)", "B_ev (expl.)", "C_ev (expl.)"],
         ["Tickets", 153, 135, E["A_ev"]["tickets"], E["B_ev"]["tickets"], E["C_ev"]["tickets"]],
         ["Espérance", "−4,0 %", "−2,5 %", pc(E["A_ev"]["ev_cloture"]), pc(E["B_ev"]["ev_cloture"]), pc(E["C_ev"]["ev_cloture"])],
         ["Rendement non pondéré", "−10,1 %", "−2,8 %", pc(E["A_ev"]["rendement_moyen_par_ticket"]), pc(E["B_ev"]["rendement_moyen_par_ticket"]), pc(E["C_ev"]["rendement_moyen_par_ticket"])],
         ["Rendement pondéré", "−12,2 %", "−10,7 %", pc(E["A_ev"]["parcours"]["rendement_pondere"]), pc(E["B_ev"]["parcours"]["rendement_pondere"]), pc(E["C_ev"]["parcours"]["rendement_pondere"])],
         ["Bilan net", "−2 200 €", "−1 756 €", num(E["A_ev"]["parcours"]["bilan_net"]) + " €", num(E["B_ev"]["parcours"]["bilan_net"]) + " €", num(E["C_ev"]["parcours"]["bilan_net"]) + " €"],
         ["Capital maximal", "1 194 €", "509 €", num(E["A_ev"]["parcours"]["capital_max"]) + " €", num(E["B_ev"]["parcours"]["capital_max"]) + " €", num(E["C_ev"]["parcours"]["capital_max"]) + " €"]])
    p("C_ev est très proche de EV_shin_0.3 (limité à deux sélections au lieu de quinze) ; la petite différence vient des rares tickets à trois ou quatre sélections de la campagne 1. Résultats exploratoires : saison déjà consultée.")
    # ------------------------------------------------ conclusions
    h1("8. Réponses aux questions du mandat")
    qa = [("Le nombre de sélections a-t-il un effet identifiable ?", "Oui. Sur les 15 comparaisons A contre B hors développement, B est moins bon dans les 15 (de −0,7 à −4,4 points par ticket) ; 12 restent significatives après Holm. Les 3 non significatives sont sur I1 (espérance maximale, bandes de cote 2,3–3 et 3–5)."),
          ("Subsiste-t-il à caractéristiques comparables ?", "À cote totale égale, oui dans la plupart des bandes. À cote et marge cumulée égales, non : l'effet disparaît (coefficient nul ou légèrement positif)."),
          ("Les résultats précédents sur les combinés étaient-ils représentatifs ?", "Partiellement : ils ne portaient que sur des favoris. L'étude de doubles quelconques (univers de 47 000 à 83 000 doubles par échantillon) confirme la même conclusion : la marge cumulée domine."),
          ("Marges et calibration expliquent-elles les différences ?", "La marge, oui, presque entièrement (coefficient ≈ −0,9 sur log(1 + marge)). La calibration, non : pas d'amplification mesurable dans les doubles."),
          ("Les résultats résistent-ils aux contre-tests ?", "Oui : classement inchangé sous dégradation des cotes, probabilités surestimées, retards, couverture réduite, retrait des championnats, des gains extrêmes et des meilleurs parcours, et sous conditions cumulées."),
          ("Assez de données indépendantes pour conclure ?", "Pour l'effet structurel (marge cumulée), oui : deux échantillons indépendants concordants, plus de 130 000 tickets candidats. Pour des écarts d'espérance inférieurs à environ 1 point entre règles, non (puissance insuffisante)."),
          ("Limites empêchant une conclusion définitive ?", "Cotes d'avant-match non horodatées (approximation causale) ; pas de cotes réelles pour la double chance ni « les deux équipes marquent » ; I1 est antérieur au développement (validation rétrospective) ; I2 porte sur d'autres championnats (validation transversale) ; probabilités rares extrapolées.")]
    tab([["Question", "Réponse"]] + [list(x) for x in qa], [5.5 * cm, 12 * cm], small=False)
    p("<b>Distinctions demandées.</b> Absence d'avantage démontré : oui, pour tous les groupes (espérance négative, intervalles sous 0 sauf C_ev sur I1, qui touche 0). Preuve d'absence d'avantage : non, pas au-delà d'environ ±1 point. "
      "Effet du nombre de sélections : démontré, et expliqué par la marge. Résultats non significatifs : C contre A, et les sous-groupes de dépendance.")
    doc = SimpleDocTemplate(f"{O}/rapport_road_to_1M_une_ou_deux_selections.pdf", pagesize=A4, leftMargin=1.3 * cm, rightMargin=1.3 * cm, topMargin=1.3 * cm, bottomMargin=1.3 * cm,
                            title="Road to 1 M€ — une ou deux sélections", author="Claude")
    doc.build(st)
    # exports
    rows = []
    for key, lab in SAMPLES:
        for g, v in R[key]["groupes"].items():
            rows.append({"echantillon": lab, "groupe": g, **{k: v[k] for k in ("tickets", "taux", "taux_attendu_reference", "cote_moy", "cote_med", "ev_cloture", "rendement_moyen_par_ticket")},
                         "ev_ic95": v["ev_cloture_ic95"], **{f"parcours_{k}": v["parcours"][k] for k in ("parcours", "coffres_pleins", "injecte", "bilan_net", "capital_max", "rendement_pondere", "duree_parcours_moy_j")},
                         "n_effectif": v["taille_effective"]["n_effectif"], "effet_detectable_80": v["taille_effective"]["effet_detectable_80"], "perte_mediane": v["pertes"]["median"], "perte_max": v["pertes"]["max"]})
    pd.DataFrame(rows).to_csv(f"{O}/tableau_comparatif_groupes.csv", index=False)
    pd.DataFrame([{"echantillon": lab, "comparaison": k, **v} for key, lab in SAMPLES for k, v in R[key]["apparie"].items() if v]).to_csv(f"{O}/comparaisons_appariees.csv", index=False)
    pd.DataFrame([{"echantillon": lab, "sous_groupe": k, **v} for key, lab in SAMPLES for k, v in R[key]["dependance"].items() if v]).to_csv(f"{O}/dependance.csv", index=False)
    pd.DataFrame([{"echantillon": key, "groupe": g, "contre_test": k, **(v if isinstance(v, dict) else {})} for key in ["I1 (7 championnats, 2021-23)", "I2 (10 autres championnats, 2023-26)"] for g, d in R[key]["contre_tests"].items() for k, v in d.items()]).to_csv(f"{O}/contre_tests.csv", index=False)
    reg = [("Audit campagne 1", "Les résultats publiés sont reproductibles et cohérents", "rejeu, comparaison exports/rapport", "identiques", "—", "validé", "voir section 1"),
           ("Affirmation cote 2", "La cote 2 est la plus défavorable", "calcul exact sur grille 2–12", "vrai à espérance égale et cote constante ; non monotone", "analytique", "reformulée", "ne vaut pas « systématiquement »"),
           ("H1", "B moins bon que A à créneau égal", "comparaison appariée, 2 objectifs, 3 bandes de cote, Holm", "B moins bon dans 15 cas sur 15 hors développement, 12 significatifs après Holm", "IC excluant 0 la plupart du temps", "confirmée", ""),
           ("H2", "Pas d'effet propre à cote et marge égales", "régression sur l'univers de candidats", "coefficient 0 à +1 point", "IC serré", "confirmée", "l'effet est la marge"),
           ("H3", "Indépendance des matchs distincts", "observé/attendu par sous-groupe", "≈ 1 partout ; 2 écarts isolés non répliqués", "IC contenant 1 sur les échantillons indépendants", "conservée", ""),
           ("H4", "C ≈ A", "comparaison appariée", "différence ≈ 0", "non significative", "confirmée", "l'optimum est presque toujours un simple"),
           ("Calibration des doubles", "Les erreurs s'amplifient", "écart de calibration par tranche", "pas d'amplification", "—", "rejetée", ""),
           ("Marchés", "1N2 et plus/moins diffèrent", "marge et espérance des candidats", "proches", "—", "pas de différence utile", "double chance et BTTS non disponibles")]
    with open(f"{O}/registre_experiences.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["piste", "hypothese", "methode", "resultat", "incertitude", "decision", "justification"]); w.writerows(reg)


if __name__ == "__main__":
    build()
