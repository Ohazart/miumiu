"""Rapport de conformite miumiu.strict.v1 : valeurs mesurees, pas des constantes."""

import json

import numpy as np

from intrados.modele import Parametres
from intrados.pipeline import executer

from conftest import ecrire_export, jeu_voute, points_voute


def _contenu(tmp_path):
    return json.loads((tmp_path / "rapport_triangulation.json").read_text(encoding="utf-8"))


def test_le_schema_est_complet_et_coherent(dossier_export, tmp_path):
    dossier = tmp_path / "sortie"
    resultat = executer(dossier_export, str(dossier), Parametres(mode="strict"))
    contenu = _contenu(dossier)

    assert contenu["schema_version"] == "miumiu.strict.v1"
    assert contenu["status"] == resultat.verdict
    assert contenu["mode"] == "strict"
    assert contenu["units"] == "m"
    assert contenu["tolerance_m"] == 0.001
    for bloc in ("input", "mesh", "constraints", "diagnostics"):
        assert bloc in contenu
    assert contenu["input"]["point_count"] > 0
    assert contenu["input"]["outer_count"] == 1
    assert contenu["input"]["hole_count"] == 1
    assert contenu["mesh"]["triangle_count"] == resultat.maillage.nb_triangles
    assert contenu["mesh"]["vertex_count"] == len(resultat.maillage.xyz)


def test_le_mode_strict_atteste_les_garanties(dossier_export, tmp_path):
    dossier = tmp_path / "sortie"
    executer(dossier_export, str(dossier), Parametres(mode="strict"))
    contenu = _contenu(dossier)

    assert contenu["mesh"]["new_vertices"] == 0
    assert contenu["mesh"]["moved_vertices"] == 0
    assert contenu["mesh"]["unused_input_points"] == 0
    assert contenu["mesh"]["degenerate_faces"] == 0
    assert contenu["mesh"]["nonmanifold_edges"] == 0
    assert contenu["mesh"]["self_intersections"] == 0
    assert contenu["mesh"]["triangles_outside_domain"] == 0
    assert contenu["mesh"]["triangles_inside_holes"] == 0
    assert contenu["constraints"]["missing_edges"] == 0
    assert contenu["constraints"]["covered_edges"] == contenu["constraints"]["required_edges"]
    assert contenu["constraints"]["point_curve_connections_expected"] > 0
    assert (
        contenu["constraints"]["point_curve_connections_preserved"]
        == contenu["constraints"]["point_curve_connections_expected"]
    )


def test_le_mode_standard_mesure_les_sommets_ajoutes(tmp_path):
    modifie = jeu_voute()
    jeu = type(modifie)(
        points=points_voute(pas=1.5),
        contour=modifie.contour,
        trous=modifie.trous,
        guides=modifie.guides,
        information=modifie.information,
    )
    dossier_export = ecrire_export(str(tmp_path / "export"), jeu)
    dossier = tmp_path / "sortie"
    resultat = executer(
        dossier_export,
        str(dossier),
        Parametres(longueur_max=0.6, longueur_min=0.05),
    )
    contenu = _contenu(dossier)

    assert contenu["mode"] == "standard"
    assert contenu["mesh"]["new_vertices"] > 0
    assert contenu["mesh"]["new_vertices"] < contenu["mesh"]["vertex_count"]
    assert contenu["mesh"]["max_edge_length_m"] == round(
        resultat.maillage.statistiques["longueur_max"], 6
    )


def test_un_point_ecarte_est_compte(tmp_path):
    modifie = jeu_voute()
    dans_trou = np.array([[5.5, 3.5, 0.0]])
    jeu = type(modifie)(
        points=np.vstack([modifie.points, dans_trou]),
        contour=modifie.contour,
        trous=modifie.trous,
        guides=modifie.guides,
        information=modifie.information,
    )
    dossier_export = ecrire_export(str(tmp_path / "export"), jeu)
    dossier = tmp_path / "sortie"
    executer(dossier_export, str(dossier), Parametres())
    contenu = _contenu(dossier)

    assert contenu["input"]["point_count"] == len(jeu.points)
    assert contenu["mesh"]["unused_input_points"] == 1
    assert contenu["status"] == "AVERTISSEMENT"


def test_les_diagnostics_sont_repris(dossier_export, tmp_path):
    dossier = tmp_path / "sortie"
    executer(dossier_export, str(dossier), Parametres(mode="strict"))
    contenu = _contenu(dossier)

    codes = {diagnostic["code"] for diagnostic in contenu["diagnostics"]}
    assert "MODE_STRICT" in codes
    assert all(
        set(diagnostic) == {"code", "severity", "message"} for diagnostic in contenu["diagnostics"]
    )
