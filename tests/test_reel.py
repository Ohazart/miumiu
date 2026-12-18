import pytest

from intrados.modele import Parametres
from intrados.pipeline import executer
from intrados.validation import ErreurEntree


def _codes_erreur(resultat):
    return {diagnostic.code for diagnostic in resultat.journal.erreurs}


def test_export_reel_refuse_sans_unite_explicite(dossier_donnees_reelles, tmp_path):
    with pytest.raises(ErreurEntree) as erreur:
        executer(dossier_donnees_reelles, str(tmp_path / "sortie"), Parametres())
    assert erreur.value.code == "UNITES_INCOHERENTES"
    assert erreur.value.details["unite_declaree"] == "mm"


def test_export_reel_couvre_les_contraintes(dossier_donnees_reelles, tmp_path):
    parametres = Parametres(unite="m", politique_plis="ecarter")
    resultat = executer(dossier_donnees_reelles, str(tmp_path / "sortie"), parametres)

    assert resultat.pslg is not None and resultat.maillage is not None
    assert resultat.maillage.nb_triangles > 1000
    if any(d.code == "SOUPE_DE_FACES" for d in resultat.journal.diagnostics):
        pytest.skip("export de points non nettoye : soupe de faces")
    assert resultat.maillage.statistiques["couverture_minimale"] > 0.999

    controles = resultat.controles
    assert controles["triangles_orientes_negatifs"] == 0
    assert controles["ratio_aire_3d_sur_uv"] > 1.0
    assert controles["aire_uv"] == pytest.approx(
        resultat.pslg.statistiques["aire_domaine"], rel=1e-3
    )


def test_export_reel_ne_masque_aucun_defaut(dossier_donnees_reelles, tmp_path):
    parametres = Parametres(unite="m", politique_plis="ecarter")
    resultat = executer(dossier_donnees_reelles, str(tmp_path / "sortie"), parametres)
    codes = _codes_erreur(resultat)
    controles = resultat.controles
    for code, defaut in (
        ("TRIANGLES_HORS_DOMAINE", controles["triangles_hors_domaine"]),
        ("TRIANGLES_DEGENERES", controles["triangles_degeneres"]),
        ("TROU_ENVAHI", controles["triangles_dans_trou"]),
        ("CONTRAINTES_NON_COUVERTES", resultat.maillage.statistiques["contraintes_non_couvertes"]),
        ("ARETES_TROP_LONGUES", resultat.maillage.statistiques["aretes_trop_longues"]),
    ):
        assert (defaut > 0) == (code in codes)


def test_export_reel_propre_est_topologiquement_valide(dossier_donnees_reelles, tmp_path):
    parametres = Parametres(unite="m", politique_plis="ecarter")
    resultat = executer(dossier_donnees_reelles, str(tmp_path / "sortie"), parametres)
    if any(d.code == "SOUPE_DE_FACES" for d in resultat.journal.diagnostics):
        pytest.skip("export de points non nettoye : soupe de faces")

    controles = resultat.controles
    assert controles["boucles_frontiere"] == 2
    assert controles["euler"] == 0
    assert controles["triangles_dans_trou"] == 0
    assert controles["triangles_hors_domaine"] == 0
    assert resultat.maillage.statistiques["contraintes_non_couvertes"] == 0
    assert resultat.pslg.statistiques["carte"] in {"plan_xy", "plan_acp"}


def test_export_reel_isole_la_non_conformite_sur_les_parois(dossier_donnees_reelles, tmp_path):
    parametres = Parametres(unite="m", politique_plis="ecarter")
    resultat = executer(dossier_donnees_reelles, str(tmp_path / "sortie"), parametres)
    if not resultat.maillage.statistiques["aretes_trop_longues"]:
        pytest.skip("aucune arete trop longue sur cet export")
    zone = next(
        (d for d in resultat.journal.diagnostics if d.code == "ZONE_PAROI_VERTICALE"), None
    )
    assert zone is not None
    assert zone.details["raideur_mediane"] > 2.0
    assert zone.details["nb"] == resultat.maillage.statistiques["aretes_trop_longues"]
