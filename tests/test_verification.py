"""Verification independante : elle doit detecter ce que le moteur pourrait laisser passer."""

import numpy as np
import pytest

from intrados.export import lire_contraintes
from intrados.modele import Parametres
from intrados.pipeline import executer
from intrados.validation import ErreurEntree
from intrados.verification import (
    NOM_CONTRAINTES,
    lire_obj,
    verifier,
    verifier_sortie,
)


@pytest.fixture()
def sortie(dossier_export, tmp_path):
    executer(dossier_export, str(tmp_path / "sortie"), Parametres())
    return tmp_path / "sortie"


def _reecrire(chemin, sommets, faces):
    contenu = ["# maillage retouche"]
    contenu += ["v %.9f %.9f %.9f" % tuple(sommet) for sommet in sommets]
    contenu += ["f %d %d %d" % (a + 1, b + 1, c + 1) for a, b, c in faces]
    chemin.write_text("\n".join(contenu) + "\n", encoding="ascii")


def test_le_maillage_produit_passe_la_verification_independante(sortie, dossier_export):
    rapport = verifier_sortie(str(sortie), dossier_export, Parametres())

    assert rapport.verdict != "REFUSE", rapport.lignes()
    assert rapport.mesures["contraintes_non_couvertes"] == 0
    assert rapport.mesures["points_source_manquants"] == 0
    assert rapport.mesures["sommets_non_justifies"] == 0
    assert rapport.mesures["aretes_non_manifold"] == 0
    assert rapport.mesures["boucles_frontiere"] == 2
    assert (sortie / NOM_CONTRAINTES).is_file()


def _ajouter_un_triangle_etranger(sortie):
    maillage = lire_obj(str(sortie / "intrados_maillage.obj"))
    etrangers = np.array([[3.1, 2.9, 9.9], [6.1, 2.9, 9.9], [3.1, 5.9, 9.9]])
    depart = len(maillage.sommets)
    sommets = np.vstack([maillage.sommets, etrangers])
    faces = np.vstack([maillage.faces, [[depart, depart + 1, depart + 2]]])
    _reecrire(sortie / "intrados_maillage.obj", sommets, faces)


def test_un_sommet_etranger_est_signale(sortie, dossier_export):
    from intrados.csv_rhino import lire_jeu

    _ajouter_un_triangle_etranger(sortie)
    contraintes = lire_contraintes(str(sortie / NOM_CONTRAINTES))

    rapport = verifier(
        lire_obj(str(sortie / "intrados_maillage.obj")),
        lire_jeu(dossier_export),
        Parametres(),
        contraintes,
    )
    assert rapport.mesures["sommets_non_justifies"] == 3
    assert rapport.verdict == "AVERTISSEMENT", rapport.lignes()


def test_une_table_d_identifiants_incoherente_est_refusee(sortie, dossier_export):
    _ajouter_un_triangle_etranger(sortie)

    rapport = verifier_sortie(str(sortie), dossier_export, Parametres())
    assert rapport.verdict == "REFUSE"
    assert any(d.code == "IDENTIFIANTS_INCOHERENTS" for d in rapport.journal.erreurs)


def test_un_sommet_etranger_refuse_le_mode_strict(sortie, dossier_export):
    _ajouter_un_triangle_etranger(sortie)

    rapport = verifier_sortie(str(sortie), dossier_export, Parametres(mode="strict"))
    assert rapport.verdict == "REFUSE"
    assert any(d.code == "SOMMETS_NON_JUSTIFIES" for d in rapport.journal.erreurs)


def test_un_indice_hors_limites_est_refuse(sortie):
    maillage = lire_obj(str(sortie / "intrados_maillage.obj"))
    faces = maillage.faces.copy()
    faces[0] = [0, 1, len(maillage.sommets) + 5]
    _reecrire(sortie / "intrados_maillage.obj", maillage.sommets, faces)

    rapport = verifier_sortie(str(sortie))
    assert rapport.verdict == "REFUSE"
    assert any(d.code == "INDICES_INVALIDES" for d in rapport.journal.erreurs)


def test_un_sommet_duplique_est_refuse(sortie):
    maillage = lire_obj(str(sortie / "intrados_maillage.obj"))
    sommets = np.vstack([maillage.sommets, maillage.sommets[:1]])
    _reecrire(sortie / "intrados_maillage.obj", sommets, maillage.faces)

    rapport = verifier_sortie(str(sortie))
    assert rapport.verdict == "REFUSE"
    assert any(d.code == "SOMMETS_CONFONDUS" for d in rapport.journal.erreurs)


def test_une_face_inversee_est_refusee(sortie):
    maillage = lire_obj(str(sortie / "intrados_maillage.obj"))
    faces = maillage.faces.copy()
    faces[10] = faces[10][::-1]
    _reecrire(sortie / "intrados_maillage.obj", maillage.sommets, faces)

    rapport = verifier_sortie(str(sortie))
    assert rapport.verdict == "REFUSE"
    assert any(d.code == "ORIENTATION_INCOHERENTE" for d in rapport.journal.erreurs)


def test_une_contrainte_perdue_est_detectee(sortie):
    maillage = lire_obj(str(sortie / "intrados_maillage.obj"))
    contraintes = lire_contraintes(str(sortie / NOM_CONTRAINTES))
    contraintes = np.vstack([contraintes, [[[3.0, 2.0, 4.0], [5.5, 4.0, 2.5]]]])

    rapport = verifier(maillage, None, Parametres(), contraintes)
    assert rapport.mesures["contraintes_non_couvertes"] >= 1
    assert rapport.verdict == "REFUSE"


def test_un_obj_vide_est_illisible(tmp_path):
    chemin = tmp_path / "vide.obj"
    chemin.write_text("# rien\n", encoding="ascii")
    with pytest.raises(ErreurEntree) as erreur:
        lire_obj(str(chemin))
    assert erreur.value.code == "OBJ_VIDE"


def test_un_obj_absent_est_illisible(tmp_path):
    with pytest.raises(ErreurEntree) as erreur:
        verifier_sortie(str(tmp_path / "absent"))
    assert erreur.value.code == "OBJ_ABSENT"
