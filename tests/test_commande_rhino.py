"""Commande Rhino 6 : export, calcul externe simule, controle et import.

Le moteur est reellement execute ; seuls Rhino et System.Diagnostics sont simules.
"""

import importlib.util
import shlex
import subprocess
import sys
import types
from pathlib import Path

import pytest

from test_export_rhino import (
    Point,
    Point3d,
    _modules_en_place,
    _modules_simules,
    _preparer_document,
    _Rhinoscriptsyntax,
)

from conftest import hauteur_voute

COMMANDE = Path(__file__).resolve().parents[1] / "rhino" / "miumiu_command.py"


class _Flux:
    def __init__(self, texte):
        self._texte = texte

    def ReadToEnd(self):
        return self._texte


class _Processus:
    def __init__(self, code, sortie, erreurs):
        self.ExitCode = code
        self.StandardOutput = _Flux(sortie)
        self.StandardError = _Flux(erreurs)

    def WaitForExit(self):
        return None


class ProcessStartInfo:
    def __init__(self):
        self.FileName = None
        self.Arguments = None
        self.UseShellExecute = True
        self.CreateNoWindow = False
        self.RedirectStandardOutput = False
        self.RedirectStandardError = False


class Process:
    @staticmethod
    def Start(info):
        jetons = shlex.split(info.Arguments)
        resultat = subprocess.run(
            [info.FileName] + jetons,
            capture_output=True,
            text=True,
        )
        return _Processus(resultat.returncode, resultat.stdout, resultat.stderr)


def _modules_systeme():
    diagnostics = types.ModuleType("System.Diagnostics")
    diagnostics.Process = Process
    diagnostics.ProcessStartInfo = ProcessStartInfo
    systeme = types.ModuleType("System")
    systeme.Diagnostics = diagnostics
    return {"System": systeme, "System.Diagnostics": diagnostics}


class _RsCommande(_Rhinoscriptsyntax):
    def __init__(self):
        _Rhinoscriptsyntax.__init__(self)
        self._calques = set()
        self._affectation = {}
        self.meshes = set()
        self.derniers = []
        self.commandes = []
        self.reponse = "Oui"
        self.ignorer_import = False

    def AllObjects(self):
        return list(self._objets.keys())

    def IsLayer(self, nom):
        return nom in self._calques

    def AddLayer(self, nom):
        self._calques.add(nom)
        return nom

    def ObjectLayer(self, identifiant, nom=None):
        if nom is None:
            return self._affectation.get(identifiant, "Default")
        self._affectation[identifiant] = nom
        return nom

    def IsMesh(self, identifiant):
        return identifiant in self.meshes

    def LastCreatedObjects(self, select=False):
        return list(self.derniers)

    def GetString(self, message=None, defaut=None):
        return self.reponse

    def Command(self, commande, echo=True):
        self.commandes.append(commande)
        self.derniers = []
        if self.ignorer_import:
            return False
        chemin = commande.split('"')[1]
        sommets = 0
        faces = 0
        with open(chemin, "r") as flux:
            for ligne in flux:
                if ligne.startswith("v "):
                    sommets += 1
                elif ligne.startswith("f "):
                    faces += 1
        identifiant = "import-%d" % len(self.commandes)
        self._objets[identifiant] = (sommets, faces)
        self.meshes.add(identifiant)
        self.derniers = [identifiant]
        return True


def _charger(chemin, nom="miumiu_command_test"):
    specification = importlib.util.spec_from_file_location(nom, chemin)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def _selections(rs_simule, points_supplementaires=()):
    return {
        "points": ["point-1", "nuage-1"] + list(points_supplementaires),
        "contour": "contour-1",
        "trous": ["trou-1"],
        "guides": ["guide-100", "guide-102", "arc-1"],
        "maillages": ["mesh-1"],
    }


def _executer(tmp_path, rs_simule, options=None, confirmer=None, points_supplementaires=()):
    stubs = dict(_modules_simules(rs_simule))
    stubs.update(_modules_systeme())
    with _modules_en_place(stubs):
        module = _charger(COMMANDE)
        try:
            bilan = module.executer(
                str(tmp_path),
                python_exe=sys.executable,
                options=options,
                confirmer=confirmer or (lambda message: True),
                selections=_selections(rs_simule, points_supplementaires),
            )
        finally:
            sys.modules.pop("export_intrados_rhino6", None)
    return module, bilan


def test_la_commande_exporte_calcule_et_importe(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)

    module, bilan = _executer(
        tmp_path,
        rs_simule,
        options=["--mode", "strict", "--unite", "auto", "--verifier"],
    )

    assert bilan["code"] in (0, 1), bilan
    assert bilan["verdict"] in {"CONFORME", "AVERTISSEMENT"}, bilan
    assert bilan["bloquants"] == [], bilan
    assert bilan["importe"], bilan
    attendu = (
        module.CALQUE_CONFORME if bilan["verdict"] == "CONFORME" else module.CALQUE_A_VERIFIER
    )
    assert bilan["calque"] == attendu
    assert rs_simule.ObjectLayer(bilan["importe"][0]) == attendu
    assert Path(bilan["journal"]).is_file()
    assert Path(bilan["rapport"]).is_file()
    assert Path(bilan["verification"]).is_file()
    assert (Path(bilan["dossier"]) / "export" / "points_intrados.csv").is_file()
    assert (Path(bilan["dossier"]) / "sortie" / "intrados_maillage.obj").is_file()


def test_un_verdict_refuse_n_importe_aucun_objet(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)
    rs_simule.enregistrer(
        "point-trou", Point(Point3d(5.5, 3.5, float(hauteur_voute(5.5, 3.5))))
    )

    module, bilan = _executer(
        tmp_path,
        rs_simule,
        options=["--mode", "strict", "--unite", "auto"],
        points_supplementaires=["point-trou"],
    )

    assert bilan["code"] == 3
    assert bilan["verdict"] in {"REFUSE", "ENTREE_INVALIDE"}
    assert bilan["importe"] == []
    assert bilan["bloquants"], bilan
    assert rs_simule.meshes == set()
    assert rs_simule.commandes == []
    assert module.CALQUE_CONFORME not in rs_simule._calques


def test_un_maillage_hors_mode_strict_est_refuse(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)

    module, bilan = _executer(
        tmp_path,
        rs_simule,
        options=["--mode", "standard", "--unite", "auto"],
    )

    assert bilan["verdict"] == "CONFORME"
    assert any("hors mode strict" in motif for motif in bilan["bloquants"])
    assert any("new_vertices" in motif for motif in bilan["bloquants"])
    assert bilan["importe"] == []
    assert module.CALQUE_CONFORME not in rs_simule._calques
    assert module.CALQUE_A_VERIFIER not in rs_simule._calques
    assert rs_simule.meshes == set()


def test_un_import_sans_objet_cree_est_signale(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)
    rs_simule.ignorer_import = True

    module, bilan = _executer(tmp_path, rs_simule, options=["--mode", "strict", "--unite", "auto"])

    assert bilan["importe"] == []
    assert "aucun" in bilan["message"].lower() or "sans objet" in bilan["message"].lower()


def _conformite(nouveaux=0, mode="strict", statut="CONFORME", **remplacements):
    contenu = {
        "schema_version": "miumiu.strict.v1",
        "status": statut,
        "mode": mode,
        "units": "m",
        "tolerance_m": 0.001,
        "input": {"point_count": 96, "guide_count": 3, "outer_count": 1, "hole_count": 1},
        "mesh": {
            "vertex_count": 120,
            "triangle_count": 200,
            "new_vertices": nouveaux,
            "moved_vertices": 0,
            "unused_input_points": 0,
            "degenerate_faces": 0,
            "nonmanifold_edges": 0,
            "self_intersections": 0,
            "triangles_outside_domain": 0,
            "triangles_inside_holes": 0,
            "max_edge_length_m": 1.1,
        },
        "constraints": {
            "required_edges": 60,
            "covered_edges": 60,
            "missing_edges": 0,
            "point_curve_connections_expected": 24,
            "point_curve_connections_preserved": 24,
        },
        "diagnostics": [],
    }
    for chemin, valeur in remplacements.items():
        bloc, _, champ = chemin.partition("__")
        if champ:
            contenu[bloc][champ] = valeur
        else:
            contenu[bloc] = valeur
    return contenu


def test_les_controles_bloquent_un_rapport_incoherent(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)
    with _modules_en_place(_modules_simules(rs_simule)):
        module = _charger(COMMANDE)
    obj = tmp_path / "intrados_maillage.obj"
    obj.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="ascii")

    bloquants, remarques, contenu = module.controler_conformite(
        _conformite(nouveaux=2), 0, str(obj), None
    )
    assert contenu["faces"] == 1
    assert any("new_vertices" in motif for motif in bloquants)
    assert any("verification" in motif for motif in remarques)

    incoherente = _conformite(
        mode="standard",
        statut="REFUSE",
        mesh__missing_edges=3,
        constraints={
            "required_edges": 60,
            "covered_edges": 57,
            "missing_edges": 3,
            "point_curve_connections_expected": 24,
            "point_curve_connections_preserved": 20,
        },
    )
    bloquants, _, _ = module.controler_conformite(incoherente, 2, str(obj), None)
    assert any("hors mode strict" in motif for motif in bloquants)
    assert any("REFUSE" in motif for motif in bloquants)
    assert any("connexions points/courbes" in motif for motif in bloquants)
    assert any("contraintes couvertes" in motif for motif in bloquants)
    assert any("code de sortie" in motif for motif in bloquants)


def test_un_champ_de_conformite_absent_bloque_l_import(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)
    with _modules_en_place(_modules_simules(rs_simule)):
        module = _charger(COMMANDE)
    obj = tmp_path / "intrados_maillage.obj"
    obj.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="ascii")
    incomplete = _conformite()
    del incomplete["mesh"]["self_intersections"]
    incomplete["schema_version"] = "miumiu.strict.v0"

    bloquants, _, _ = module.controler_conformite(incomplete, 0, str(obj), None)
    assert any("mesh.self_intersections" in motif for motif in bloquants)
    assert any("schema de conformite" in motif for motif in bloquants)

    bloquants, _, _ = module.controler_conformite(None, 0, str(obj), None)
    assert any("rapport de conformite absent" in motif for motif in bloquants)


def test_une_arete_trop_longue_reste_un_avertissement(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)
    with _modules_en_place(_modules_simules(rs_simule)):
        module = _charger(COMMANDE)
    obj = tmp_path / "intrados_maillage.obj"
    obj.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="ascii")
    conformite = _conformite(mesh__max_edge_length_m=2.5)

    bloquants, remarques, _ = module.controler_conformite(conformite, 0, str(obj), None, 1.2)
    assert bloquants == [], bloquants
    assert any("arete maximale" in motif for motif in remarques)


def test_un_obj_non_triangulaire_est_refuse(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)
    with _modules_en_place(_modules_simules(rs_simule)):
        module = _charger(COMMANDE)
    obj = tmp_path / "quads.obj"
    obj.write_text(
        "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\n", encoding="ascii"
    )

    bloquants, _, contenu = module.controler_conformite(_conformite(), 0, str(obj), None)
    assert contenu["non_triangulaires"] == 1
    assert any("non triangulaires" in motif for motif in bloquants)


def test_les_arguments_citent_les_chemins(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)
    with _modules_en_place(_modules_simules(rs_simule)):
        module = _charger(COMMANDE)

    arguments = module.construire_arguments(
        str(tmp_path / "export avec espace"), str(tmp_path / "sortie"), ["--mode", "strict"]
    )
    assert arguments.startswith("-m intrados ")
    assert '"' in arguments
    assert "--mode strict" in arguments
    with pytest.raises(Exception):
        module.citer(str(tmp_path / 'guillemet"interdit'))


def test_un_nuage_de_points_voute_est_exporte_sans_erreur(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)
    with _modules_en_place(_modules_simules(rs_simule)):
        _charger(COMMANDE)
        import export_intrados_rhino6 as exportateur

        dossier = tmp_path / "export"
        dossier.mkdir()
        info, erreurs = exportateur.exporter(
            str(dossier),
            ["point-1", "nuage-1"],
            "contour-1",
            ["trou-1"],
            ["guide-100"],
            ["mesh-1"],
        )
        sys.modules.pop("export_intrados_rhino6", None)

    assert erreurs == []
    assert any(ligne.startswith("Points :") for ligne in info)
    assert (dossier / "info.txt").is_file()


def test_les_aretes_obligatoires_sont_verifiees_independamment(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)
    module, bilan = _executer(
        tmp_path, rs_simule, options=["--mode", "strict", "--unite", "auto"]
    )

    assert bilan["aretes"]["aretes_obligatoires"] > 0
    assert bilan["aretes"]["aretes_obligatoires_absentes"] == 0
    assert bilan["aretes"]["ecart_maximal_identifiants"] <= 0.001
    dossier = Path(bilan["dossier"]) / "sortie"

    with _modules_en_place(_modules_simules(rs_simule)):
        verificateur = _charger(COMMANDE)

    aretes = dossier / "contraintes_aretes.csv"
    aretes.write_text(
        aretes.read_text(encoding="ascii").rstrip("\n") + "\n999;0;999;GUIDE\n",
        encoding="ascii",
    )
    bloquants, mesures = verificateur.controler_aretes_obligatoires(str(dossier))
    assert mesures["aretes_obligatoires_absentes"] == 1
    assert mesures["courbes_concernees"] == [999]
    assert any("CONTRAINTE_ABSENTE" in motif for motif in bloquants)


def test_les_coordonnees_du_maillage_sont_recomparees(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)
    module, bilan = _executer(
        tmp_path, rs_simule, options=["--mode", "strict", "--unite", "auto"]
    )
    dossier = Path(bilan["dossier"]) / "sortie"

    with _modules_en_place(_modules_simules(rs_simule)):
        verificateur = _charger(COMMANDE)

    identifiants = dossier / "points_identifiants.csv"
    lignes = identifiants.read_text(encoding="ascii").splitlines()
    morceaux = lignes[1].split(";")
    morceaux[1] = "%.9f" % (float(morceaux[1]) + 0.5)
    lignes[1] = ";".join(morceaux)
    identifiants.write_text("\n".join(lignes) + "\n", encoding="ascii")

    bloquants, mesures = verificateur.controler_aretes_obligatoires(str(dossier))
    assert mesures["ecart_maximal_identifiants"] > 0.1
    assert any("coordonnees des identifiants" in motif for motif in bloquants)


def test_une_table_absente_bloque_l_import(tmp_path):
    rs_simule = _RsCommande()
    _preparer_document(rs_simule)
    module, bilan = _executer(
        tmp_path, rs_simule, options=["--mode", "strict", "--unite", "auto"]
    )
    dossier = Path(bilan["dossier"]) / "sortie"
    (dossier / "contraintes_aretes.csv").unlink()

    with _modules_en_place(_modules_simules(rs_simule)):
        verificateur = _charger(COMMANDE)

    bloquants, _ = verificateur.controler_aretes_obligatoires(str(dossier))
    assert any("table d'identifiants absente" in motif for motif in bloquants)
