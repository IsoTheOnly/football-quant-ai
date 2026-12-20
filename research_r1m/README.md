# Road to 1 M€ — campagne de recherche (décembre 2026)

Recherche reproductible, budget 0 €, simulation fictive uniquement (aucune connexion à un bookmaker).

- **Verdict : NO GO** sur un avantage face au marché. Détails : `out/rapport_road_to_1M.pdf`.
- **Lancer tout** depuis un environnement vierge : `./run_all.sh` (Python 3.11+, données téléchargées depuis football-data.co.uk).
  Étape facultative : les probabilités Dixon-Coles du modèle de production viennent de `../tools/research/model_rows.js` (Node.js) ; sans elles, ces trois modèles sont simplement absents.
- **Configuration figée avant le test 2025-26** : `out/config_gelee.json`, empreinte `out/config_gelee.sha256`.
- **Résultats** : `out/resultats.json` (règles, test, paliers, bootstrap, contre-tests), `out/models_dev.json` / `out/models_test.json` (modèles, variables),
  exports CSV dans `out/` (tickets par règle et période, prédictions, registre des variables, registre des recherches, bootstrap, contre-tests, paliers), journal `out/journal.txt`.
- **Code** : `r1m/data.py` (téléchargement, normalisation, heure de relevé des cotes), `r1m/audit.py`, `r1m/probs.py` (retrait de marge, mesures),
  `r1m/features.py` (variables causales), `r1m/models.py` (walk-forward mensuel), `r1m/sim.py` (rejeu, parcours, paliers, bootstrap), `r1m/campaign.py`, `r1m/report.py`.
- **Tests** : `python3 -m pytest -q tests` (comptabilité des parcours, causalité, retrait de marge, recherche de ticket).
- **Graine** : 20261220.

Hypothèse de causalité : football-data ne date pas ses cotes d'avant-match ligne par ligne ; le fournisseur indique un relevé le vendredi après-midi (week-end)
et le mardi après-midi (semaine). Un match n'est sélectionnable qu'après 16:00 (Londres) ce jour-là. Le backtest est donc une approximation causale documentée.

## Campagne complémentaire : une ou deux sélections (20/12/2026)

- Rapport : `out2/rapport_road_to_1M_une_ou_deux_selections.pdf` ; gel des hypothèses avant les échantillons indépendants : `out2/gel_campagne2.json` + `.sha256`.
- Échantillons indépendants : I1 = 7 championnats 2021-23, I2 = 10 autres championnats 2023-26 (téléchargés dans `cache2/`) ; 2025-26 des 7 championnats = exploratoire.
- Résultats : `out2/resultats.json`, `out2/tableau_comparatif_groupes.csv`, `out2/comparaisons_appariees.csv`, `out2/dependance.csv`, `out2/contre_tests.csv`, `out2/registre_experiences.csv`, tickets par groupe et échantillon, univers de candidats `out2/univers_dev.csv.gz`.
- Lancer : `python3 -m r1m.campaign2 && python3 -m r1m.report2`.
