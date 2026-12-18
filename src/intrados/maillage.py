"""Triangulation contrainte (CDT), raffinement et verification de conformite."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import shapely
import triangle
from shapely.geometry import LineString
from scipy.spatial import cKDTree
from shapely.strtree import STRtree

from .chart import Chart, Releve
from .modele import Parametres
from .pslg import Pslg, _cle
from .validation import ErreurEntree, Journal


class Surface:
    """Retour 3D des sommets du maillage : positions exactes ou relevees."""

    def __init__(self, pslg: Pslg, chart: Chart, releve: Releve, tolerance: float) -> None:
        self.chart = chart
        self.releve = releve
        self.demi_tolerance = 0.5 * tolerance
        mask = np.asarray(pslg.exact, dtype=bool)
        self._uv_exact = np.asarray(pslg.uv, dtype=float)[mask]
        self._xyz_exact = np.asarray(pslg.xyz, dtype=float)[mask]
        self._arbre = cKDTree(self._uv_exact) if len(self._uv_exact) else None

    def positions(self, uv: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        uv = np.asarray(uv, dtype=float)
        xyz = np.full((len(uv), 3), np.nan)
        if self._arbre is not None and len(uv):
            distances, voisins = self._arbre.query(uv)
            proches = distances <= self.demi_tolerance
            xyz[proches] = self._xyz_exact[voisins[proches]]
        a_relever = np.isnan(xyz).any(axis=1)
        if a_relever.any():
            xyz[a_relever] = self.chart.reconstruire(uv[a_relever], self.releve(uv[a_relever]))
        return xyz, ~a_relever


@dataclass(frozen=True)
class Maillage:
    uv: np.ndarray
    xyz: np.ndarray
    triangles: np.ndarray
    contraintes_non_couvertes: list[tuple[str, float]] = field(default_factory=list)
    couverture_minimale: float = 1.0
    statistiques: dict = field(default_factory=dict)

    @property
    def nb_triangles(self) -> int:
        return int(len(self.triangles))


def _aretes(triangles: np.ndarray) -> np.ndarray:
    aretes = np.vstack([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]])
    return np.sort(aretes, axis=1)


def _appeler_triangle(uv: np.ndarray, segments: np.ndarray, trous: np.ndarray, options: str) -> dict:
    entree = {"vertices": uv}
    if len(segments):
        entree["segments"] = segments
    if len(trous):
        entree["holes"] = trous
    try:
        sortie = triangle.triangulate(entree, options)
    except Exception as erreur:
        raise ErreurEntree("TRIANGULATION_ECHOUEE", f"la triangulation contrainte a echoue : {erreur}") from erreur
    if "triangles" not in sortie:
        raise ErreurEntree("TRIANGULATION_VIDE", "aucun triangle produit : verifier le contour et les trous")
    return sortie


def _longueurs(aretes: np.ndarray, xyz: np.ndarray) -> np.ndarray:
    return np.linalg.norm(xyz[aretes[:, 1]] - xyz[aretes[:, 0]], axis=1)


def _uniques_uv(candidats: np.ndarray, existants: np.ndarray, tolerance: float) -> np.ndarray:
    connus = {tuple(cle.tolist()) for cle in _cle(existants, tolerance)}
    retenus: list[np.ndarray] = []
    for candidat, cle in zip(candidats, _cle(candidats, tolerance)):
        identifiant = tuple(cle.tolist())
        if identifiant in connus:
            continue
        connus.add(identifiant)
        retenus.append(candidat)
    return np.array(retenus, dtype=float) if retenus else np.empty((0, 2))


def couverture_contraintes(uv: np.ndarray, uniques: np.ndarray, pslg: Pslg, tolerance: float) -> tuple[list[tuple[str, float]], float]:
    """Part de chaque segment contraint reellement couverte par une arete du maillage."""

    lignes = [LineString([uv[a], uv[b]]) for a, b in uniques.tolist()]
    arbre = STRtree(lignes) if lignes else None
    non_couvertes: list[tuple[str, float]] = []
    minimum = 1.0
    for indice, (a, b) in enumerate(pslg.segments.tolist()):
        segment = LineString([pslg.uv[a], pslg.uv[b]])
        longueur = segment.length
        if longueur <= tolerance or arbre is None:
            continue
        couvert = 0.0
        for candidat in arbre.query(segment):
            morceau = lignes[int(candidat)].intersection(segment)
            if not morceau.is_empty:
                couvert += morceau.length
        part = min(1.0, couvert / longueur)
        minimum = min(minimum, part)
        if part < 1.0 - 1e-6:
            etiquette = pslg.etiquettes[indice] if indice < len(pslg.etiquettes) else "contrainte"
            non_couvertes.append((etiquette, round(part, 6)))
    return non_couvertes, minimum


def mailler(
    pslg: Pslg,
    surface: Surface,
    parametres: Parametres,
    journal: Journal,
) -> Maillage:
    strict = parametres.mode == "strict"
    aire_max = parametres.longueur_max**2 * np.sqrt(3.0) / 4.0
    options = "pQY" if strict else "pQa{aire:.8f}".format(aire=aire_max)
    iterations = 0 if strict else parametres.iterations
    extras = np.empty((0, 2))
    sortie: dict | None = None
    iteration = 0
    for iteration in range(iterations + 1):
        uv_courant = np.vstack([pslg.uv, extras]) if len(extras) else pslg.uv
        sortie = _appeler_triangle(uv_courant, pslg.segments, pslg.trous_uv, options)
        triangles = np.asarray(sortie["triangles"], dtype=np.int64)
        if len(triangles) > parametres.plafond_triangles:
            raise ErreurEntree(
                "PLAFOND_TRIANGLES",
                "le maillage depasse le plafond configure : relacher longueur_max ou angle_minimal",
                {"triangles": int(len(triangles)), "plafond": parametres.plafond_triangles},
            )
        if iteration >= iterations:
            break
        uv_maillage = np.asarray(sortie["vertices"], dtype=float)
        xyz_maillage, _ = surface.positions(uv_maillage)
        aretes = np.unique(_aretes(triangles), axis=0)
        longueurs = _longueurs(aretes, xyz_maillage)
        longues = np.where(longueurs > parametres.longueur_max)[0]
        if not len(longues):
            break
        retenues = aretes[longues]
        candidats = []
        for arete, longueur in zip(retenues, longueurs[longues]):
            parts = int(np.ceil(longueur / parametres.longueur_max))
            origine, extremite = uv_maillage[arete[0]], uv_maillage[arete[1]]
            for etape in range(1, parts):
                candidats.append(origine + (extremite - origine) * (etape / parts))
        candidats = np.array(candidats, dtype=float)
        nouveaux = _uniques_uv(candidats, uv_courant, parametres.tolerance)
        if not len(nouveaux):
            break
        extras = np.vstack([extras, nouveaux]) if len(extras) else nouveaux
        journal.information(
            "RAFFINEMENT",
            "aretes trop longues scindees",
            iteration=iteration + 1,
            ajouts=int(len(nouveaux)),
        )

    triangles = np.asarray(sortie["triangles"], dtype=np.int64)
    uv_maillage = np.asarray(sortie["vertices"], dtype=float)
    sommets_ajoutes = int(len(uv_maillage) - len(uv_courant))
    if strict and sommets_ajoutes:
        journal.erreur(
            "SOMMETS_AJOUTES",
            "le mode strict interdit l'ajout de sommets : la triangulation en a cree",
            nb=sommets_ajoutes,
        )
    uv_maillage, triangles = _nettoyer(uv_maillage, triangles, parametres.tolerance)
    xyz_maillage, exact_maillage = surface.positions(uv_maillage)

    aretes = np.unique(_aretes(triangles), axis=0)
    longueurs = _longueurs(aretes, xyz_maillage)
    non_couvertes, couverture_minimale = couverture_contraintes(
        uv_maillage, aretes, pslg, parametres.tolerance
    )

    centroides = uv_maillage[triangles].mean(axis=1)
    dedans = shapely.covers(pslg.domaine, shapely.points(centroides))
    hors_domaine = int((~dedans).sum())

    statistiques = {
        "triangles": int(len(triangles)),
        "sommets": int(len(uv_maillage)),
        "sommets_releves": int((~exact_maillage).sum()),
        "aretes": int(len(aretes)),
        "longueur_min": float(longueurs.min()) if len(longueurs) else 0.0,
        "longueur_mediane": float(np.median(longueurs)) if len(longueurs) else 0.0,
        "longueur_max": float(longueurs.max()) if len(longueurs) else 0.0,
        "aretes_trop_longues": int((longueurs > parametres.longueur_max * 1.001).sum()),
        "aretes_trop_courtes": int((longueurs < parametres.longueur_min * 0.999).sum()),
        "contraintes": int(len(pslg.segments)),
        "contraintes_non_couvertes": len(non_couvertes),
        "couverture_minimale": round(float(couverture_minimale), 6),
        "triangles_hors_domaine": hors_domaine,
        "aire_uv": float(pslg.domaine.area),
        "aire_3d": float(_aires(triangles, xyz_maillage).sum()),
        "angle_minimal": float(_angle_minimal(triangles, uv_maillage)),
        "iterations": int(iteration),
        "mode": parametres.mode,
        "sommets_ajoutes": sommets_ajoutes,
    }

    return Maillage(
        uv=uv_maillage,
        xyz=xyz_maillage,
        triangles=triangles,
        contraintes_non_couvertes=non_couvertes,
        couverture_minimale=couverture_minimale,
        statistiques=statistiques,
    )


def _nettoyer(uv: np.ndarray, triangles: np.ndarray, tolerance: float) -> tuple[np.ndarray, np.ndarray]:
    """Supprime les triangles a sommets confondus ou d'aire nulle."""

    if not len(uv):
        return uv, triangles
    seuil = 1e-12
    remappes = triangles
    a = uv[remappes[:, 0]]
    b = uv[remappes[:, 1]]
    c = uv[remappes[:, 2]]
    aires = 0.5 * np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))
    valides = (
        (remappes[:, 0] != remappes[:, 1])
        & (remappes[:, 1] != remappes[:, 2])
        & (remappes[:, 0] != remappes[:, 2])
        & (aires > seuil)
    )
    return uv, remappes[valides]


def _aires(triangles: np.ndarray, xyz: np.ndarray) -> np.ndarray:
    a = xyz[triangles[:, 0]]
    b = xyz[triangles[:, 1]]
    c = xyz[triangles[:, 2]]
    return 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)


def _angle_minimal(triangles: np.ndarray, uv: np.ndarray) -> float:
    if not len(triangles):
        return 0.0
    a = uv[triangles[:, 0]]
    b = uv[triangles[:, 1]]
    c = uv[triangles[:, 2]]
    angles = []
    for premiere, seconde, troisieme in ((a, b, c), (b, c, a), (c, a, b)):
        u = seconde - premiere
        v = troisieme - premiere
        cosinus = np.sum(u * v, axis=1) / (np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1) + 1e-30)
        angles.append(np.degrees(np.arccos(np.clip(cosinus, -1.0, 1.0))))
    return float(np.min(np.concatenate([angle.ravel() for angle in angles])))
