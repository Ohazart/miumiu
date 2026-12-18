import numpy as np

from intrados.controles import controler
from intrados.maillage import Surface, mailler
from intrados.modele import Parametres
from intrados.pipeline import executer
from intrados.pslg import construire
from intrados.validation import Journal


def _maillage_complet(contexte, parametres=None):
    jeu, chart, releve, defaut = contexte
    parametres = parametres or defaut
    journal = Journal()
    pslg = construire(jeu, chart, releve, parametres, journal)
    maillage = mailler(pslg, Surface(pslg, chart, releve, parametres.tolerance), parametres, journal)
    controles = controler(maillage, pslg, parametres, journal)
    return pslg, maillage, controles, journal


def test_maillage_conforme_sur_la_voute(contexte):
    pslg, maillage, controles, journal = _maillage_complet(contexte)
    assert not journal.erreurs, [diagnostic.ligne() for diagnostic in journal.erreurs]
    assert maillage.statistiques["contraintes_non_couvertes"] == 0
    assert controles["triangles_dans_trou"] == 0
    assert controles["triangles_hors_domaine"] == 0
    assert controles["triangles_degeneres"] == 0
    assert controles["boucles_frontiere"] == 2
    assert controles["euler"] == 0


def test_longueur_maximale_respectee(contexte):
    pslg, maillage, controles, journal = _maillage_complet(contexte)
    aretes = np.vstack([maillage.triangles[:, [0, 1]], maillage.triangles[:, [1, 2]], maillage.triangles[:, [2, 0]]])
    longueurs = np.linalg.norm(maillage.xyz[aretes[:, 1]] - maillage.xyz[aretes[:, 0]], axis=1)
    assert longueurs.max() <= 1.20 * 1.001
    assert maillage.statistiques["aretes_trop_longues"] == 0


def test_toutes_les_contraintes_sont_des_aretes(contexte):
    pslg, maillage, controles, journal = _maillage_complet(contexte)
    aretes = {
        tuple(sorted(arete))
        for arete in np.vstack(
            [maillage.triangles[:, [0, 1]], maillage.triangles[:, [1, 2]], maillage.triangles[:, [2, 0]]]
        ).tolist()
    }
    assert {tuple(sorted(segment)) for segment in pslg.segments.tolist()} <= aretes


def test_aire_3d_superieure_a_aire_projetee(contexte):
    pslg, maillage, controles, journal = _maillage_complet(contexte)
    assert controles["ratio_aire_3d_sur_uv"] > 1.0


def test_raffinement_avec_longueur_maximale_plus_fine(contexte):
    jeu, chart, releve, defaut = contexte
    fin = Parametres(longueur_max=0.6, longueur_min=0.2)
    _, grossier, _, _ = _maillage_complet(contexte)
    _, fin_maillage, controles, journal = _maillage_complet(contexte, fin)
    assert not journal.erreurs, [diagnostic.ligne() for diagnostic in journal.erreurs]
    assert fin_maillage.nb_triangles > grossier.nb_triangles
    assert controles["triangles_dans_trou"] == 0


def test_pipeline_complet_ecrit_les_livrables(dossier_export, tmp_path):
    resultat = executer(dossier_export, str(tmp_path / "sortie"), Parametres())
    assert resultat.conforme, [diagnostic.ligne() for diagnostic in resultat.journal.erreurs]
    chemin_obj = tmp_path / "sortie" / "intrados_maillage.obj"
    assert chemin_obj.exists()
    lignes = chemin_obj.read_text(encoding="ascii").splitlines()
    sommets = [ligne for ligne in lignes if ligne.startswith("v ")]
    faces = [ligne for ligne in lignes if ligne.startswith("f ")]
    assert len(sommets) == len(resultat.maillage.xyz)
    assert len(faces) == resultat.maillage.nb_triangles
    assert (tmp_path / "sortie" / "rapport_triangulation.txt").exists()
    assert (tmp_path / "sortie" / "rapport_triangulation.json").exists()
