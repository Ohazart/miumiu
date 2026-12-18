"""Execution du script d'export Rhino avec des modules Rhino simules."""

import contextlib
import importlib.util
import math
import sys
import types
from pathlib import Path

import numpy as np
import pytest

from intrados.csv_rhino import lire_info, lire_jeu
from intrados.modele import Parametres
from intrados.pipeline import executer

from conftest import LONGUEUR, LARGEUR, TROU, anneau_trou, contour_voute, hauteur_voute, points_voute

SCRIPT = Path(__file__).resolve().parents[1] / "rhino" / "export_intrados_rhino6.py"


class Point3d:
    def __init__(self, x, y, z):
        self.X = float(x)
        self.Y = float(y)
        self.Z = float(z)

    def DistanceTo(self, autre):
        return math.sqrt(
            (self.X - autre.X) ** 2 + (self.Y - autre.Y) ** 2 + (self.Z - autre.Z) ** 2
        )


class Point:
    def __init__(self, point):
        self.Location = point


class PointCloud(list):
    pass


class Polyline(list):
    @property
    def Count(self):
        return len(self)

    def __getitem__(self, position):
        return list.__getitem__(self, position)


class Courbe:
    def __init__(self, points, ferme=False):
        self._points = [Point3d(*p) for p in points]
        self._ferme = ferme

    @property
    def IsClosed(self):
        return self._ferme

    def TryGetPolyline(self):
        return False, None


class PolylineCurve(Courbe):
    @property
    def PointCount(self):
        return len(self._points)

    def Point(self, index):
        return self._points[index]


class LineCurve(Courbe):
    @property
    def PointAtStart(self):
        return self._points[0]

    @property
    def PointAtEnd(self):
        return self._points[-1]


class ArcCurve(Courbe):
    def ToPolyline(self, tolerance, angle, minimum, maximum):
        debut, fin = self._points[0], self._points[-1]
        return Polyline(
            Point3d(
                debut.X + (fin.X - debut.X) * (i / 5.0),
                debut.Y + (fin.Y - debut.Y) * (i / 5.0),
                debut.Z + (fin.Z - debut.Z) * (i / 5.0),
            )
            for i in range(6)
        )


class Sommets:
    def __init__(self, points):
        self._points = [Point3d(*p) for p in points]

    @property
    def Count(self):
        return len(self._points)

    def Point3dAt(self, index):
        return self._points[index]


class Face:
    def __init__(self, a, b, c, d):
        self.A, self.B, self.C, self.D = a, b, c, d

    @property
    def IsTriangle(self):
        return self.C == self.D

    @property
    def IsQuad(self):
        return not self.IsTriangle


class Faces:
    def __init__(self, faces):
        self._faces = [Face(*face) for face in faces]

    @property
    def Count(self):
        return len(self._faces)

    def __getitem__(self, index):
        return self._faces[index]


class Mesh:
    def __init__(self, sommets, faces):
        self.Vertices = Sommets(sommets)
        self.Faces = Faces(faces)


def _grille_quads(pas=1.0):
    xs = np.arange(0.0, LONGUEUR + 1e-9, pas)
    ys = np.arange(0.0, LARGEUR + 1e-9, pas)
    sommets = [(float(x), float(y), float(hauteur_voute(x, y))) for x in xs for y in ys]
    indices = {(x, y): i for i, (x, y) in enumerate((x, y) for x in xs for y in ys)}
    x0, x1, y0, y1 = TROU
    faces = []
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            centre = ((xs[i] + xs[i + 1]) / 2.0, (ys[j] + ys[j + 1]) / 2.0)
            if x0 < centre[0] < x1 and y0 < centre[1] < y1:
                continue
            faces.append(
                (
                    indices[(xs[i], ys[j])],
                    indices[(xs[i + 1], ys[j])],
                    indices[(xs[i + 1], ys[j + 1])],
                    indices[(xs[i], ys[j + 1])],
                )
            )
    return sommets, faces


class _Rhinoscriptsyntax(types.ModuleType):
    def __init__(self):
        types.ModuleType.__init__(self, "rhinoscriptsyntax")
        self._objets = {}
        self._selections = []
        self.dossier = None
        self.filter = types.SimpleNamespace(point=1, pointcloud=2, curve=4, mesh=8)

    def enregistrer(self, identifiant, geometrie):
        self._objets[identifiant] = geometrie

    def preparer(self, dossier, selections):
        self.dossier = dossier
        self._selections = list(selections)

    def BrowseForFolder(self, message=None):
        return self.dossier

    def GetObjects(self, message=None, filter=None, preselect=False):
        return self._selections.pop(0)

    def GetObject(self, message=None, filter=None, preselect=False):
        return self._selections.pop(0)

    def coercegeometry(self, identifiant):
        return self._objets.get(identifiant)

    def coercecurve(self, identifiant):
        return self._objets.get(identifiant)

    def coercemesh(self, identifiant):
        return self._objets.get(identifiant)

    def ObjectName(self, identifiant):
        return "objet-%s" % identifiant

    def ObjectLayer(self, identifiant):
        return "Calque A"


def _modules_simules(rs_simule):
    rhino = types.ModuleType("Rhino")
    rhino.Geometry = types.SimpleNamespace(
        Point=Point,
        PointCloud=PointCloud,
        PolylineCurve=PolylineCurve,
        LineCurve=LineCurve,
        Polyline=Polyline,
    )
    scriptcontext = types.ModuleType("scriptcontext")
    scriptcontext.doc = types.SimpleNamespace(ModelAbsoluteTolerance=0.001, ModelUnitSystem="Meters")
    return {"Rhino": rhino, "rhinoscriptsyntax": rs_simule, "scriptcontext": scriptcontext}


@contextlib.contextmanager
def _modules_en_place(stubs):
    anciens = {nom: sys.modules.get(nom) for nom in stubs}
    sys.modules.update(stubs)
    try:
        yield
    finally:
        for nom, ancien in anciens.items():
            if ancien is None:
                sys.modules.pop(nom, None)
            else:
                sys.modules[nom] = ancien


def _charger_script():
    specification = importlib.util.spec_from_file_location("export_intrados_rhino6", SCRIPT)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def _preparer_document(rs_simule):
    from conftest import guides_voute

    rs_simule.enregistrer("point-1", Point(Point3d(1.0, 2.0, float(hauteur_voute(1.0, 2.0)))))
    nuage = PointCloud(Point3d(*point) for point in points_voute(1.0))
    rs_simule.enregistrer("nuage-1", nuage)

    contour = contour_voute()
    rs_simule.enregistrer("contour-1", PolylineCurve(contour, ferme=True))
    trou = anneau_trou()
    rs_simule.enregistrer("trou-1", PolylineCurve(trou, ferme=True))

    guides = guides_voute()
    lignes = [guide for guide in guides if guide.identifiant in (100, 102)]
    for guide in lignes:
        rs_simule.enregistrer("guide-%d" % guide.identifiant, LineCurve(guide.points, ferme=False))

    arc = ArcCurve(
        [
            (0.5, 4.0, float(hauteur_voute(0.5, 4.0))),
            (2.5, 4.5, float(hauteur_voute(2.5, 4.5))),
        ],
        ferme=False,
    )
    rs_simule.enregistrer("arc-1", arc)

    sommets, faces = _grille_quads()
    rs_simule.enregistrer("mesh-1", Mesh(sommets, faces))
    return len(sommets), len(faces)


def test_le_script_rhino_produit_un_export_exploitable(tmp_path):
    rs_simule = _Rhinoscriptsyntax()
    nombre_sommets, nombre_faces = _preparer_document(rs_simule)
    dossier = tmp_path / "export"
    dossier.mkdir()
    rs_simule.preparer(
        str(dossier),
        [
            ["point-1", "nuage-1"],
            "contour-1",
            ["trou-1"],
            ["guide-100", "guide-102", "arc-1"],
            ["mesh-1"],
        ],
    )

    with _modules_en_place(_modules_simules(rs_simule)):
        module = _charger_script()
        module.main()

    for nom in (
        "points_intrados.csv",
        "contour_exterieur.csv",
        "trous.csv",
        "courbes_guides.csv",
        "mesh_sommets.csv",
        "mesh_faces.csv",
        "objets_rhino.csv",
        "info.txt",
    ):
        assert (dossier / nom).is_file(), nom

    jeu = lire_jeu(str(dossier))
    assert jeu.reference is not None
    assert jeu.reference.nb_sommets == nombre_sommets
    assert jeu.reference.quadrangles == nombre_faces
    assert jeu.reference.nb_faces == 2 * nombre_faces
    assert sum(1 for courbe in jeu.guides if not courbe.lineaire) == 1
    assert len(jeu.objets) == 8
    assert jeu.objets[0].guid == "point-1"

    information = lire_info(str(dossier / "info.txt"))
    assert information.unite_declaree == "m"
    assert information.tolerance_discretisation == pytest.approx(0.001)
    assert information.erreurs_export == 0
    assert information.maillages_declares[0][1] == nombre_sommets
    assert information.maillages_declares[0][3] == nombre_faces


def test_le_pipeline_lit_l_export_rhino(tmp_path):
    rs_simule = _Rhinoscriptsyntax()
    _preparer_document(rs_simule)
    dossier = tmp_path / "export"
    dossier.mkdir()
    rs_simule.preparer(
        str(dossier),
        [
            ["point-1", "nuage-1"],
            "contour-1",
            ["trou-1"],
            ["guide-100", "guide-102", "arc-1"],
            ["mesh-1"],
        ],
    )

    with _modules_en_place(_modules_simules(rs_simule)):
        module = _charger_script()
        module.main()

    resultat = executer(str(dossier), str(tmp_path / "sortie"), Parametres(unite="auto"))

    assert resultat.conforme, [diagnostic.ligne() for diagnostic in resultat.journal.erreurs]
    codes = {diagnostic.code for diagnostic in resultat.journal.diagnostics}
    assert "MAILLAGE_REFERENCE" in codes
    assert "REFERENCE_COHERENTE" in codes
    assert "COURBES_DISCRETISEES" in codes
    assert "TRACABILITE" in codes
    assert resultat.maillage.statistiques["contraintes_non_couvertes"] == 0
    assert resultat.controles["triangles_dans_trou"] == 0
    assert resultat.sections["REFERENCE"]["sommets"] > 0
