"""Mesures geometriques 3D partagees par le moteur et la verification independante."""

from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree


def distance_aux_segments(
    points: np.ndarray,
    segments: np.ndarray,
    tolerance: float,
) -> np.ndarray:
    """Distance de chaque point au segment le plus proche."""

    distances_minimales = np.full(len(points), np.inf)
    if not len(segments) or not len(points):
        return distances_minimales
    longueurs = np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1)
    rayon = 0.5 * float(longueurs.max()) + tolerance
    arbre = cKDTree(0.5 * (segments[:, 0] + segments[:, 1]))
    for indice, point in enumerate(points):
        candidats = arbre.query_ball_point(point, rayon)
        if not candidats:
            continue
        bloc = segments[np.asarray(candidats, dtype=np.int64)]
        origine = bloc[:, 0]
        directions = bloc[:, 1] - origine
        carres = np.sum(directions * directions, axis=1)
        parametres = np.where(
            carres > 0,
            np.sum((point - origine) * directions, axis=1) / np.maximum(carres, 1e-30),
            0.0,
        )
        projections = origine + directions * np.clip(parametres, 0.0, 1.0)[:, None]
        distances_minimales[indice] = float(np.linalg.norm(point - projections, axis=1).min())
    return distances_minimales


def ecarts_a_geometrie(
    points: np.ndarray,
    sommets: np.ndarray,
    segments: np.ndarray,
    tolerance: float,
) -> np.ndarray:
    """Ecart de chaque point a la geometrie de reference la plus proche.

    La reference est un ensemble de points et un ensemble de segments : un sommet
    de maillage justifie est un point du releve ou un point du trace d'une courbe.
    """

    ecarts = np.full(len(points), np.inf)
    if not len(points):
        return ecarts
    if len(sommets):
        distances, _ = cKDTree(sommets).query(points)
        ecarts = np.minimum(ecarts, distances)
    if len(segments):
        ecarts = np.minimum(ecarts, distance_aux_segments(points, segments, tolerance))
    return ecarts


def justifies(
    points: np.ndarray,
    sommets: np.ndarray,
    segments: np.ndarray,
    tolerance: float,
) -> np.ndarray:
    return ecarts_a_geometrie(points, sommets, segments, tolerance) <= tolerance
