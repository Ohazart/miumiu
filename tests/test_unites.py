import numpy as np
import pytest

from intrados.modele import InfoExport
from intrados.unites import longueur_caracteristique, resoudre_unite
from intrados.validation import ErreurEntree


def test_unite_declaree_en_metres(jeu):
    facteur, trace = resoudre_unite(InfoExport(unite_declaree="m"), "auto", jeu.points)
    assert facteur == 1.0
    assert trace["unite_retenue"] == "m"
    assert trace["unite_forcee"] is False


def test_declaration_millimetres_incoherente_avec_geometrie_metrique(jeu):
    with pytest.raises(ErreurEntree) as erreur:
        resoudre_unite(InfoExport(unite_declaree="mm"), "auto", jeu.points)
    assert erreur.value.code == "UNITES_INCOHERENTES"
    assert erreur.value.details["longueur_caracteristique_metres"] < 1.0


def test_geometrie_reellement_en_millimetres_acceptee(jeu):
    points_mm = jeu.points * 1000.0
    facteur, trace = resoudre_unite(InfoExport(unite_declaree="mm"), "auto", points_mm)
    assert facteur == 0.001
    assert trace["longueur_caracteristique_metres"] == pytest.approx(
        longueur_caracteristique(points_mm) * 0.001, abs=1e-3
    )


def test_unite_imposee_est_tracee(jeu):
    facteur, trace = resoudre_unite(InfoExport(unite_declaree="mm"), "m", jeu.points)
    assert facteur == 1.0
    assert trace["unite_forcee"] is True


def test_unite_indeterminee_refusee(jeu):
    with pytest.raises(ErreurEntree) as erreur:
        resoudre_unite(InfoExport(), "auto", jeu.points)
    assert erreur.value.code == "UNITE_INDETERMINEE"


def test_longueur_caracteristique():
    points = np.array([[0.0, 0.0, 0.0], [3.0, 4.0, 0.0]])
    assert longueur_caracteristique(points) == pytest.approx(5.0)
