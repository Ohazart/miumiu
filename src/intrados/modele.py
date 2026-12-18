"""Structures de donnees partagees par le pipeline de triangulation."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class Courbe:
    identifiant: int
    ferme: bool
    points: np.ndarray
    lineaire: bool = True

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
    tolerance_discretisation: float | None = None
    erreurs_export: int | None = None
    maillages_declares: tuple[tuple[int, int, int, int], ...] = ()


@dataclass(frozen=True)
class ObjetRhino:
    type: str
    index: int
    guid: str
    nom: str
    calque: str


@dataclass(frozen=True)
class MaillageReference:
    sommets: np.ndarray
    faces: np.ndarray
    quadrangles: int = 0
    faces_degenerees: int = 0

    def __post_init__(self) -> None:
        sommets = np.asarray(self.sommets, dtype=float).reshape(-1, 3)
        faces = np.asarray(self.faces, dtype=np.int64).reshape(-1, 3)
        object.__setattr__(self, "sommets", sommets)
        object.__setattr__(self, "faces", faces)

    @property
    def nb_sommets(self) -> int:
        return int(len(self.sommets))

    @property
    def nb_faces(self) -> int:
        return int(len(self.faces))

    @property
    def aire(self) -> float:
        if not self.nb_faces:
            return 0.0
        a = self.sommets[self.faces[:, 0]]
        b = self.sommets[self.faces[:, 1]]
        c = self.sommets[self.faces[:, 2]]
        return float(0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum())


@dataclass(frozen=True)
class JeuDonnees:
    points: np.ndarray
    contour: np.ndarray
    trous: list[np.ndarray]
    guides: list[Courbe]
    information: InfoExport = field(default_factory=InfoExport)
    reference: MaillageReference | None = None
    objets: tuple[ObjetRhino, ...] = ()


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
    mode: str = "standard"

    def __post_init__(self) -> None:
        if self.longueur_max <= 0 or self.longueur_min <= 0:
            raise ValueError("les longueurs d'arete doivent etre strictement positives")
        if self.longueur_min >= self.longueur_max:
            raise ValueError("longueur_min doit rester inferieure a longueur_max")
        if self.unite not in {"auto", "m", "mm"}:
            raise ValueError("unite attendue : auto, m ou mm")
        if self.mode not in {"standard", "strict"}:
            raise ValueError("mode attendu : standard ou strict")
        if self.politique_plis not in {"refus", "ecarter"}:
            raise ValueError("politique_plis attendue : refus ou ecarter")
        if self.mode == "strict" and self.politique_plis != "refus":
            raise ValueError("le mode strict refuse d'ecarter des plis geometriques")
