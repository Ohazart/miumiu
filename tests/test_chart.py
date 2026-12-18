import numpy as np
import pytest

from intrados.chart import Chart, Releve, choisir_chart, detecter_plis, ecrasement
from intrados.validation import Journal


def test_plis_detectes_sur_points_superposes():
    uv = np.array([[0.0, 0.0], [0.0, 0.0], [1.0, 1.0]])
    hauteurs = np.array([70.0, 71.5, 70.0])
    nb, significatifs, ecart, concernes = detecter_plis(uv, hauteurs, 0.001, 0.010)
    assert nb == 1
    assert significatifs == 1
    assert ecart == pytest.approx(1.5)
    assert concernes == [0, 1]


def test_pli_millimetrique_non_significatif():
    uv = np.array([[0.0, 0.0], [0.0, 0.0]])
    hauteurs = np.array([70.0, 70.003])
    nb, significatifs, ecart, concernes = detecter_plis(uv, hauteurs, 0.001, 0.010)
    assert nb == 1
    assert significatifs == 0
    assert concernes == []


def test_ecrasement_detecte_un_segment_vertical():
    base = np.eye(3)
    chart = Chart("plan_xy", base)
    segments = np.array([[[0.0, 0.0, 0.0], [0.0, 0.0, 2.0]]])
    nb, ratio = ecrasement(chart, segments, 0.001)
    assert nb == 1
    assert ratio == pytest.approx(0.0)


def test_chart_plan_xy_retenu_pour_une_voute(jeu):
    segments = np.column_stack([jeu.contour[:-1], jeu.contour[1:]]).reshape(-1, 2, 3)
    chart, plis = choisir_chart(jeu.points, segments, 0.001, Journal())
    assert chart.nom == "plan_xy"
    assert plis.nb_plis == 0


def test_releve_retrouve_la_hauteur_des_sommets(jeu):
    chart = Chart("plan_xy", np.eye(3))
    releve = Releve(chart, jeu.points, 0.001)
    uv = chart.projeter(jeu.points)
    hauteurs = chart.hauteurs(jeu.points)
    median, maximum, hors = releve.precision(uv, hauteurs)
    assert median == pytest.approx(0.0, abs=1e-9)
    assert maximum == pytest.approx(0.0, abs=1e-9)
    assert hors == 0


def test_releve_interpole_les_points_nouveaux(jeu):
    chart = Chart("plan_xy", np.eye(3))
    releve = Releve(chart, jeu.points, 0.001)
    uv = np.array([[3.25, 2.75]])
    hauteur = releve(uv)[0]
    assert 0.0 <= hauteur <= 4.0
    assert releve.hors_enveloppe == 0
