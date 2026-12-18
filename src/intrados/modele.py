"""Structures de donnees partagees par le pipeline de triangulation."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class Courbe:
    identifiant: int
    ferme: bool
    points: np.ndarray

    def __post_init__(self) -> None:
        points = np.asarray(self.points, dtype=float)
        if points.ndim != 2 or points.shape[1] != 3:
            raise ValueError("une courbe doit etre un tableau (N, 3)")
        object.__setattr__(self, "points", points)


@dataclass(frozen=True)
class InfoExport:
    unite_declaree: str | None = None
    tolerance_document: float | None = None
    nb_points_declares: int | None = None
    bbox_declaree: tuple[float, float, float, float, float, float] | None = None


@dataclass(frozen=True)
class JeuDonnees:
    points: np.ndarray
    contour: np.ndarray
    trous: list[np.ndarray]
    guides: list[Courbe]
    information: InfoExport = field(default_factory=InfoExport)


@dataclass(frozen=True)
class Parametres:
    longueur_max: float = 1.20
    longueur_min: float = 0.20
    tolerance: float = 0.001
    seuil_pli: float = 0.010
    unite: str = "auto"
    politique_plis: str = "refus"
    iterations: int = 6
    angle_minimal: float = 18.0
    plafond_triangles: int = 400000

    def __post_init__(self) -> None:
        if self.longueur_max <= 0 or self.longueur_min <= 0:
            raise ValueError("les longueurs d'arete doivent etre strictement positives")
        if self.longueur_min >= self.longueur_max:
            raise ValueError("longueur_min doit rester inferieure a longueur_max")
        if self.unite not in {"auto", "m", "mm"}:
            raise ValueError("unite attendue : auto, m ou mm")
        if self.politique_plis not in {"refus", "ecarter"}:
            raise ValueError("politique_plis attendue : refus ou ecarter")
