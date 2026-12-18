"""Choix et evaluation de la carte de parametrisation de la surface."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import cKDTree

from .validation import Journal

BASES_AXIALES = {
    "plan_xy": np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]),
    "plan_xz": np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, 1.0, 0.0]]),
    "plan_yz": np.array([[0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0]]),
}


@dataclass(frozen=True)
class Chart:
    nom: str
    base: np.ndarray

    def projeter(self, points3d) -> np.ndarray:
        points3d = np.asarray(points3d, dtype=float)
        return points3d @ self.base[:2].T

    def hauteurs(self, points3d) -> np.ndarray:
        return np.asarray(points3d, dtype=float) @ self.base[2]

    def reconstruire(self, uv: np.ndarray, hauteurs: np.ndarray) -> np.ndarray:
        uv = np.asarray(uv, dtype=float)
        hauteurs = np.asarray(hauteurs, dtype=float)
        return uv @ self.base[:2] + np.outer(hauteurs, self.base[2])


@dataclass(frozen=True)
class Plis:
    nb_plis: int
    nb_plis_significatifs: int
    ecart_maximal: float
    nb_ecrases: int
    ratio_median: float

    def cle(self) -> tuple[int, int, float]:
        return (self.nb_plis_significatifs, self.nb_ecrases, -self.ratio_median)


def _groupes(uv: np.ndarray, tolerance: float) -> dict[tuple[int, int], list[int]]:
    cles = np.round(uv / tolerance).astype(np.int64)
    groupes: dict[tuple[int, int], list[int]] = {}
    for index, cle in enumerate(map(tuple, cles.tolist())):
        groupes.setdefault(cle, []).append(index)
    return groupes


def detecter_plis(
    uv: np.ndarray, hauteurs: np.ndarray, tolerance: float, seuil: float
) -> tuple[int, int, float, list[int]]:
    """Compte les paires distinctes en 3D confondues apres projection."""

    nb_plis = 0
    nb_significatifs = 0
    ecart_maximal = 0.0
    concernes: set[int] = set()
    for indices in _groupes(uv, tolerance).values():
        if len(indices) < 2:
            continue
        valeurs = hauteurs[indices]
        ecart = float(valeurs.max() - valeurs.min())
        if ecart <= tolerance:
            continue
        nb_plis += len(indices) - 1
        if ecart > seuil:
            nb_significatifs += len(indices) - 1
            concernes.update(indices)
        ecart_maximal = max(ecart_maximal, ecart)
    return nb_plis, nb_significatifs, ecart_maximal, sorted(concernes)


def ecrasement(chart: Chart, segments3d: np.ndarray, tolerance: float) -> tuple[int, float]:
    """Compte les segments dont la projection s'ecrase au point de disparaitre."""

    if len(segments3d) == 0:
        return 0, 1.0
    longueurs_3d = np.linalg.norm(segments3d[:, 1] - segments3d[:, 0], axis=1)
    longueurs_2d = np.linalg.norm(chart.projeter(segments3d[:, 1]) - chart.projeter(segments3d[:, 0]), axis=1)
    valides = longueurs_3d > tolerance
    if not valides.any():
        return 0, 1.0
    ratios = longueurs_2d[valides] / longueurs_3d[valides]
    return int((ratios < 0.25).sum()), float(np.median(ratios))


def charts_candidats(points3d: np.ndarray) -> list[Chart]:
    candidats = [Chart(nom, base) for nom, base in BASES_AXIALES.items()]
    points3d = np.asarray(points3d, dtype=float)
    if len(points3d) >= 4:
        centre = points3d - points3d.mean(axis=0)
        valeurs, vecteurs = np.linalg.eigh(centre.T @ centre)
        normale = vecteurs[:, 0]
        premiere = vecteurs[:, 2]
        seconde = np.cross(normale, premiere)
        base = np.vstack([premiere, seconde, normale])
        if np.linalg.det(base) < 0:
            base[1] *= -1.0
        candidats.append(Chart("plan_acp", base))
    return candidats


def choisir_chart(
    points3d: np.ndarray,
    segments3d: np.ndarray,
    tolerance: float,
    journal: Journal,
    seuil_pli: float = 0.010,
) -> tuple[Chart, Plis]:
    evaluations: list[tuple[Chart, Plis]] = []
    for candidat in charts_candidats(points3d):
        uv = candidat.projeter(points3d)
        nb_plis, nb_significatifs, ecart, _ = detecter_plis(
            uv, candidat.hauteurs(points3d), tolerance, seuil_pli
        )
        nb_ecrases, ratio = ecrasement(candidat, segments3d, tolerance)
        resultat = Plis(nb_plis, nb_significatifs, ecart, nb_ecrases, ratio)
        evaluations.append((candidat, resultat))
        journal.information(
            "CHART_EVALUE",
            f"carte « {candidat.nom} » : {nb_plis} pli(s) dont {nb_significatifs} significatif(s) "
            f"max {ecart:.3f} m, {nb_ecrases} segment(s) ecrase(s)",
            ratio=round(ratio, 4),
        )
    retenue, plis = min(evaluations, key=lambda element: element[1].cle())
    journal.information("CHART_RETENUE", f"carte retenue : {retenue.nom}")
    return retenue, plis


class Releve:
    """Interpolation de la hauteur sur la carte a partir des points de surface."""

    def __init__(self, chart: Chart, points3d: np.ndarray, tolerance: float) -> None:
        self.chart = chart
        points3d = np.asarray(points3d, dtype=float)
        uv = chart.projeter(points3d)
        hauteurs = chart.hauteurs(points3d)
        cles = np.round(uv / tolerance).astype(np.int64)
        uniques: dict[tuple[int, int], int] = {}
        garde = np.zeros(len(uv), dtype=bool)
        for index, cle in enumerate(map(tuple, cles.tolist())):
            if cle not in uniques:
                uniques[cle] = index
                garde[index] = True
        self._uv = uv[garde]
        self._hauteurs = hauteurs[garde]
        self._arbre = cKDTree(self._uv)
        self._interpolateur = LinearNDInterpolator(self._uv, self._hauteurs) if len(self._uv) >= 3 else None
        self.hors_enveloppe = 0

    def __call__(self, uv: np.ndarray) -> np.ndarray:
        uv = np.atleast_2d(np.asarray(uv, dtype=float))
        if self._interpolateur is None:
            _, voisins = self._arbre.query(uv)
            return self._hauteurs[voisins]
        valeurs = self._interpolateur(uv)
        manquants = np.isnan(valeurs)
        if manquants.any():
            self.hors_enveloppe += int(manquants.sum())
            _, voisins = self._arbre.query(uv[manquants])
            valeurs[manquants] = self._hauteurs[voisins]
        return valeurs

    def precision(self, uv: np.ndarray, hauteurs: np.ndarray) -> tuple[float, float, int]:
        estimees = self(uv)
        erreurs = np.abs(estimees - hauteurs)
        return float(np.median(erreurs)), float(erreurs.max()), int((erreurs > 0.02).sum())
