import os

import numpy as np
import pytest

from intrados.csv_rhino import lire_courbes, lire_info, lire_jeu, lire_points
from intrados.validation import ErreurEntree


def test_points_lus_malgre_virgule_decimale_et_bom(dossier_export, jeu):
    points = lire_points(os.path.join(dossier_export, "points_intrados.csv"))
    assert points.shape == jeu.points.shape
    assert np.allclose(points, jeu.points, atol=1e-8)


def test_courbes_groupees_et_ordonnees(dossier_export, jeu):
    guides = lire_courbes(os.path.join(dossier_export, "courbes_guides.csv"))
    assert len(guides) == len(jeu.guides)
    for lue, attendue in zip(guides, jeu.guides):
        assert lue.identifiant == attendue.identifiant
        assert np.allclose(lue.points, attendue.points, atol=1e-8)


def test_contour_ferme_automatiquement(dossier_export, jeu):
    lu = lire_jeu(dossier_export)
    assert np.allclose(lu.contour[0], lu.contour[-1], atol=1e-9)
    assert len(lu.trous) == 1


def test_info_export_analyse(dossier_export, jeu):
    information = lire_info(os.path.join(dossier_export, "info.txt"))
    assert information.unite_declaree == "m"
    assert information.tolerance_document == pytest.approx(0.001)
    assert information.nb_points_declares == len(jeu.points)


def test_colonne_manquante_refusee(tmp_path):
    chemin = tmp_path / "points.csv"
    chemin.write_text("No;X;Y\n1;0;0\n", encoding="utf-8-sig")
    with pytest.raises(ErreurEntree) as erreur:
        lire_points(str(chemin))
    assert erreur.value.code == "COLONNES_MANQUANTES"


def test_valeur_numerique_illisible_refusee(tmp_path):
    chemin = tmp_path / "points.csv"
    chemin.write_text("No;X;Y;Z\n1;0;0;abc\n", encoding="utf-8-sig")
    with pytest.raises(ErreurEntree) as erreur:
        lire_points(str(chemin))
    assert erreur.value.code == "VALEUR_NUMERIQUE"


def test_indices_de_courbe_discontinus_refuses(tmp_path):
    chemin = tmp_path / "courbes.csv"
    chemin.write_text(
        "type;courbe;ferme;lineaire;idx;X;Y;Z\n"
        "GUIDE;0;0;1;0;0;0;0\n"
        "GUIDE;0;0;1;2;1;1;1\n",
        encoding="utf-8-sig",
    )
    with pytest.raises(ErreurEntree) as erreur:
        lire_courbes(str(chemin))
    assert erreur.value.code == "INDICES_DISCONTINUS"
