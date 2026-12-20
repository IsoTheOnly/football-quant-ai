"""Tests unitaires : comptabilité des parcours, causalité, retrait de marge, recherche de ticket."""
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np
from r1m import sim, probs, data

UTC = ZoneInfo("UTC")


def T(won, odds, t=0):
    return {"won": won, "odds": odds, "t": t, "end": t + 3600}


def test_coffre_et_capital_cote_2():
    # cote 2 : 100 → retour 200 → 100 au coffre, 100 en jeu ; 4 gains remplissent le coffre (400), puis tout reste en jeu
    p = sim.parcours([T(True, 2.0, i) for i in range(5)])
    assert p["coffres_total"] == 400 and p["capital_disponible"] == 200 and p["coffres_pleins"] == 1


def test_perte_nouveau_parcours_coffre_conserve():
    p = sim.parcours([T(True, 3.0), T(False, 2.0, 10)])
    # 100 × 3 = 300 → 150 au coffre ; perte → nouveau parcours à 100 ; bilan = 150 + 100 − 200
    assert p["parcours"] == 2 and p["coffres_total"] == 150 and p["injecte"] == 200 and p["bilan_net"] == 50


def test_parcours_en_cours_censure():
    p = sim.parcours([T(True, 2.0)])
    assert p["parcours_censures"] == 1


def test_releve_avant_match_jamais_apres_le_coup_d_envoi():
    for ko in [datetime(2025, 8, 16, 14, 0, tzinfo=UTC), datetime(2025, 8, 19, 18, 45, tzinfo=UTC), datetime(2025, 8, 15, 19, 0, tzinfo=UTC), datetime(2025, 8, 18, 19, 0, tzinfo=UTC)]:
        assert data.collection_time(ko) < ko


def test_retrait_de_marge_somme_1():
    o = np.array([[2.0, 3.4, 3.8], [1.5, 4.2, 6.5]])
    for m in ["prop", "add", "power", "shin"]:
        assert np.allclose(probs.devig(o, m).sum(1), 1)


def test_ticket_respecte_cote_minimale_et_un_match_par_ticket():
    r = sim.Rule("t", "t", pmin=0.0)
    legs = [(0, "1N2", 0, 1.5, 0.6, 0, 0.6, True), (0, "1N2", 1, 4.0, 0.25, 0, 0.25, False), (1, "1N2", 0, 1.4, 0.65, 0, 0.65, True)]
    t = sim.best_ticket(legs, r)
    assert np.prod([x[3] for x in t]) >= 2 and len({x[0] for x in t}) == len(t)
