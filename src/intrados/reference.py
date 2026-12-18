"""Exploitation du maillage de reference exporte par Rhino."""

from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from .maillage import Maillage
from .modele import JeuDonnees, Parametres
from .validation import Journal

TOLERANCE_ETENDUE = 0.20
TOLERANCE_AIRE = 0.10


def _pas_echantillonnage(points: np.ndarray, maximum: int = 4000) -> float:
    if len(points) < 2:
        return 0.0
    echantillon = points if len(points) <= maximum else points[:: max(1, len(points) // maximum)]
    arbre = cKDTree(echantillon)
    distances, _ = arbre.query(echantillon, k=2)
    return float(np.median(distances[:, 1]))


def controler_reference(
    jeu: JeuDonnees,
    maillage: Maillage,
    parametres: Parametres,
    journal: Journal,
) -> dict:
    reference = jeu.reference
    if reference is None:
        journal.information(
            "REFERENCE_ABSENTE",
            "aucun maillage de reference exporte : la geometrie n'est pas recoupee",
        )
        return {}

    journal.information(
        "MAILLAGE_REFERENCE",
        "maillage de reference lu",
        sommets=reference.nb_sommets,
        faces=reference.nb_faces,
        quadrangles=reference.quadrangles,
        faces_degenerees=reference.faces_degenerees,
        aire=round(reference.aire, 3),
    )
    if reference.faces_degenerees:
        journal.avertissement(
            "REFERENCE_FACES_DEGENEREES",
            "faces de reference a sommets confondus ecartees",
            nb=reference.faces_degenerees,
        )

    statistiques = {
        "sommets": reference.nb_sommets,
        "faces": reference.nb_faces,
        "quadrangles": reference.quadrangles,
        "aire_reference": round(reference.aire, 3),
    }

    points = np.asarray(jeu.points, dtype=float)
    if reference.nb_sommets and len(points) >= 2:
        etendue_reference = float(
            np.linalg.norm(reference.sommets.max(axis=0) - reference.sommets.min(axis=0))
        )
        etendue_points = float(np.linalg.norm(points.max(axis=0) - points.min(axis=0)))
        if etendue_points > 0:
            ratio_etendue = etendue_reference / etendue_points
            statistiques["ratio_etendue"] = round(ratio_etendue, 4)
            if abs(ratio_etendue - 1.0) > TOLERANCE_ETENDUE:
                journal.erreur(
                    "REFERENCE_INCOHERENTE",
                    "l'etendue du maillage de reference ne correspond pas au nuage de points : "
                    "unite ou selection erronee",
                    ratio_etendue=round(ratio_etendue, 3),
                    etendue_reference=round(etendue_reference, 3),
                    etendue_points=round(etendue_points, 3),
                )

        arbre = cKDTree(points)
        distances, _ = arbre.query(reference.sommets)
        mediane = float(np.median(distances))
        maximum = float(distances.max())
        pas = _pas_echantillonnage(points)
        seuil = max(0.05, 3.0 * pas)
        eloignes = int((distances > seuil).sum())
        statistiques.update(
            {
                "ecart_median_sommets": round(mediane, 6),
                "ecart_maximal_sommets": round(maximum, 3),
                "pas_echantillonnage": round(pas, 4),
                "sommets_reference_eloignes": eloignes,
            }
        )
        if eloignes:
            journal.avertissement(
                "REFERENCE_ECART",
                "une partie des sommets de reference est eloignee du nuage de points",
                nb=eloignes,
                ecart_median=round(mediane, 4),
                seuil=round(seuil, 3),
            )
        else:
            journal.information(
                "REFERENCE_COHERENTE",
                "les sommets de reference correspondent au nuage de points",
                ecart_median=round(mediane, 4),
                pas_echantillonnage=round(pas, 4),
            )

    aire_reference = reference.aire
    aire_maillage = float(maillage.statistiques.get("aire_3d", 0.0))
    if aire_reference > 0 and aire_maillage > 0:
        ratio = aire_maillage / aire_reference
        statistiques["ratio_aire_maillage_sur_reference"] = round(ratio, 4)
        if abs(ratio - 1.0) > TOLERANCE_AIRE:
            journal.avertissement(
                "AIRE_REFERENCE",
                "l'aire du maillage s'ecarte de celle du maillage de reference",
                ratio=round(ratio, 4),
            )

    return statistiques
