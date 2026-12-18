from dataclasses import replace

import numpy as np
import pytest

from intrados.pslg import construire
from intrados.validation import ErreurEntree, Journal


def _diagnostics(journal, code):
    return [diagnostic for diagnostic in journal.diagnostics if diagnostic.code == code]


def test_guides_doublon_et_hors_domaine_ecartes(contexte):
    jeu, chart, releve, parametres = contexte
    journal = Journal()
    pslg = construire(jeu, chart, releve, parametres, journal)
    assert pslg.statistiques["guides_ecartes"] == 2
    assert pslg.statistiques["guides_retenus"] == len(jeu.guides) - 2
    assert _diagnostics(journal, "GUIDE_DOUBLON")
    assert _diagnostics(journal, "GUIDE_HORS_DOMAINE")


def test_croisement_de_guides_devient_un_sommet(contexte):
    jeu, chart, releve, parametres = contexte
    journal = Journal()
    pslg = construire(jeu, chart, releve, parametres, journal)
    distances = np.linalg.norm(pslg.uv - np.array([3.0, 2.0]), axis=1)
    assert distances.min() < 1e-6


def test_t_jonctions_decoupees(contexte):
    jeu, chart, releve, parametres = contexte
    journal = Journal()
    construire(jeu, chart, releve, parametres, journal)
    t_jonctions = _diagnostics(journal, "T_JONCTIONS")
    assert t_jonctions and t_jonctions[0].details["nb"] > 0


def test_contraintes_scindees_a_la_longueur_maximale(contexte):
    jeu, chart, releve, parametres = contexte
    journal = Journal()
    pslg = construire(jeu, chart, releve, parametres, journal)
    longueurs = np.linalg.norm(pslg.xyz[pslg.segments[:, 1]] - pslg.xyz[pslg.segments[:, 0]], axis=1)
    assert longueurs.max() <= parametres.longueur_max * 1.001
    assert longueurs.min() > parametres.tolerance


def test_segments_tous_dans_le_domaine(contexte):
    jeu, chart, releve, parametres = contexte
    pslg = construire(jeu, chart, releve, parametres, Journal())
    import shapely

    milieux = (pslg.uv[pslg.segments[:, 0]] + pslg.uv[pslg.segments[:, 1]]) / 2.0
    assert shapely.covers(pslg.domaine, shapely.points(milieux)).all()


def test_pli_refuse_par_defaut(contexte):
    jeu, chart, releve, parametres = contexte
    points = np.vstack([jeu.points, np.array([[7.0, 4.0, 10.0]])])
    jeu_pli = replace(jeu, points=points)
    journal = Journal()
    with pytest.raises(ErreurEntree) as erreur:
        construire(jeu_pli, chart, releve, parametres, journal)
    assert erreur.value.code == "PLIS_NON_TOLERES"


def test_pli_accepte_si_demande(contexte):
    jeu, chart, releve, parametres = contexte
    points = np.vstack([jeu.points, np.array([[7.0, 4.0, 10.0]])])
    jeu_pli = replace(jeu, points=points)
    journal = Journal()
    pslg = construire(jeu_pli, chart, releve, replace(parametres, politique_plis="ecarter"), journal)
    assert pslg.nb_sommets > 0
    assert _diagnostics(journal, "PLIS_GEOMETRIQUES")


def test_domaine_invalide_signale(contexte):
    jeu, chart, releve, parametres = contexte
    from intrados.chart import Chart, Releve

    chart_yz = Chart("plan_yz", np.array([[0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0]]))
    releve_yz = Releve(chart_yz, jeu.points, parametres.tolerance)
    journal = Journal()
    with pytest.raises(ErreurEntree) as erreur:
        construire(jeu, chart_yz, releve_yz, parametres, journal)
    assert erreur.value.code in {"DOMAINE_INVALIDE", "TROU_INVALIDE", "TROU_HORS_CONTOUR"}
