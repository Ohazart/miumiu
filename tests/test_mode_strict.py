"""Mode strict : aucun sommet ajoute, refus explicite des configurations non tenables."""

import json

import numpy as np
import pytest

from intrados.modele import Parametres
from intrados.pipeline import executer
from intrados.validation import ErreurEntree

from conftest import ecrire_export, jeu_voute


def test_le_mode_strict_n_ajoute_aucun_sommet(dossier_export, tmp_path):
    resultat = executer(dossier_export, str(tmp_path / "sortie"), Parametres(mode="strict"))

    assert resultat.verdict != "REFUSE", [d.ligne() for d in resultat.journal.erreurs]
    assert resultat.maillage.statistiques["sommets_ajoutes"] == 0
    assert resultat.maillage.statistiques["mode"] == "strict"
    assert resultat.maillage.statistiques["contraintes_non_couvertes"] == 0
    contenu = json.loads((tmp_path / "sortie" / "rapport_triangulation.json").read_text(encoding="utf-8"))
    assert contenu["mode"] == "strict"
    assert contenu["mesh"]["new_vertices"] == 0
    assert contenu["mesh"]["unused_input_points"] == 0
    assert contenu["status"] in {"CONFORME", "AVERTISSEMENT"}
    assert contenu["detail"]["importable"] is True


def test_le_mode_strict_conserve_les_points_source(dossier_export, tmp_path):
    from intrados.verification import verifier_sortie

    resultat = executer(dossier_export, str(tmp_path / "sortie"), Parametres(mode="strict"))
    rapport = verifier_sortie(
        str(tmp_path / "sortie"), dossier_export, Parametres(mode="strict")
    )
    assert rapport.mesures["points_source_manquants"] == 0
    assert rapport.mesures["sommets_non_justifies"] == 0
    assert rapport.mesures["contraintes_non_couvertes"] == 0
    assert rapport.verdict != "REFUSE", rapport.lignes()
    assert resultat.maillage.nb_triangles > 0


def test_la_longueur_maximale_devient_un_critere_recherche(dossier_export, tmp_path):
    serre = dict(longueur_max=0.35, longueur_min=0.05)
    standard = executer(
        dossier_export, str(tmp_path / "standard"), Parametres(**serre)
    )
    strict = executer(dossier_export, str(tmp_path / "strict"), Parametres(mode="strict", **serre))

    codes_standard = {d.code for d in standard.journal.erreurs}
    codes_strict = {d.code for d in strict.journal.avertissements}
    assert "ARETES_TROP_LONGUES" in codes_standard
    assert standard.verdict == "REFUSE"
    assert "ARETES_TROP_LONGUES" in codes_strict
    assert strict.verdict != "REFUSE"
    assert strict.maillage.statistiques["aretes_trop_longues"] > 0
    assert strict.maillage.statistiques["sommets_ajoutes"] == 0


def test_le_mode_strict_refuse_d_ecarter_les_plis():
    with pytest.raises(ValueError):
        Parametres(mode="strict", politique_plis="ecarter")


def test_le_mode_strict_refuse_un_point_dans_un_trou(tmp_path):
    modifie = jeu_voute()
    dans_trou = np.array([[5.5, 3.5, 0.0]])
    jeu = type(modifie)(
        points=np.vstack([modifie.points, dans_trou]),
        contour=modifie.contour,
        trous=modifie.trous,
        guides=modifie.guides,
        information=modifie.information,
    )
    dossier = ecrire_export(str(tmp_path / "export"), jeu)

    with pytest.raises(ErreurEntree) as erreur:
        executer(dossier, str(tmp_path / "strict"), Parametres(mode="strict"))
    assert erreur.value.code == "POINTS_HORS_DOMAINE"
    assert erreur.value.details["hors_domaine"] >= 1

    standard = executer(dossier, str(tmp_path / "standard"), Parametres())
    assert standard.verdict == "AVERTISSEMENT"
    assert any(d.code == "POINTS_HORS_DOMAINE" for d in standard.journal.avertissements)


def test_une_entree_invalide_reste_bloquante_en_mode_strict(tmp_path, jeu):
    dossier = ecrire_export(str(tmp_path / "export_mm"), jeu, unite="Millimeters")
    with pytest.raises(ErreurEntree) as erreur:
        executer(dossier, str(tmp_path / "sortie"), Parametres(mode="strict"))
    assert erreur.value.code == "UNITES_INCOHERENTES"
