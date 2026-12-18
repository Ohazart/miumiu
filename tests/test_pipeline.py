import json

import pytest

from intrados.modele import Parametres
from intrados.pipeline import executer
from intrados.validation import ErreurEntree


def test_executer_est_conforme_et_resume_le_verdict(dossier_export, tmp_path):
    resultat = executer(dossier_export, str(tmp_path / "sortie"), Parametres())
    assert resultat.conforme
    assert resultat.verdict == "CONFORME"
    contenu = json.loads((tmp_path / "sortie" / "rapport_triangulation.json").read_text(encoding="utf-8"))
    assert contenu["schema_version"] == "miumiu.strict.v1"
    assert contenu["status"] == "CONFORME"
    assert contenu["detail"]["importable"] is True
    assert contenu["mesh"]["new_vertices"] == 0
    assert contenu["constraints"]["missing_edges"] == 0
    assert contenu["detail"]["maillage"]["contraintes_non_couvertes"] == 0
    assert contenu["detail"]["pslg"]["carte"] == "plan_xy"


def test_rapport_texte_conclut_la_conformite(dossier_export, tmp_path):
    executer(dossier_export, str(tmp_path / "sortie"), Parametres())
    texte = (tmp_path / "sortie" / "rapport_triangulation.txt").read_text(encoding="utf-8")
    assert "CONFORME" in texte
    assert "[CONTRAINTES]" not in texte


def test_unite_incoherente_bloque_le_pipeline(dossier_export, tmp_path, jeu):
    from conftest import ecrire_export

    dossier = ecrire_export(str(tmp_path / "export_mm"), jeu, unite="Millimeters")
    with pytest.raises(ErreurEntree) as erreur:
        executer(dossier, str(tmp_path / "sortie"), Parametres())
    assert erreur.value.code == "UNITES_INCOHERENTES"


def test_unite_imposee_permet_de_traiter_l_export(dossier_export, tmp_path, jeu):
    from conftest import ecrire_export

    dossier = ecrire_export(str(tmp_path / "export_mm"), jeu, unite="Millimeters")
    resultat = executer(dossier, str(tmp_path / "sortie"), Parametres(unite="m"))
    assert resultat.verdict == "AVERTISSEMENT"
    assert any(d.code == "UNITES_FORCEES" for d in resultat.journal.avertissements)


def test_pli_ecarte_permet_d_aboutir(dossier_export, tmp_path):
    from conftest import ecrire_export, jeu_voute
    import numpy as np

    modifie = jeu_voute()
    modifie = type(modifie)(
        points=np.vstack([modifie.points, [[7.0, 4.0, 10.0]]]),
        contour=modifie.contour,
        trous=modifie.trous,
        guides=modifie.guides,
        information=modifie.information,
    )
    dossier = ecrire_export(str(tmp_path / "export_pli"), modifie)
    with pytest.raises(ErreurEntree) as erreur:
        executer(dossier, str(tmp_path / "sortie"), Parametres())
    assert erreur.value.code == "PLIS_NON_TOLERES"
    resultat = executer(dossier, str(tmp_path / "sortie2"), Parametres(politique_plis="ecarter"))
    assert any(d.code == "PLIS_GEOMETRIQUES" for d in resultat.journal.diagnostics)
