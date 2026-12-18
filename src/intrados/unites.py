"""Resolution et controle des unites de l'export."""

from __future__ import annotations

import numpy as np

from .modele import InfoExport
from .validation import ErreurEntree

FACTEURS = {"m": 1.0, "mm": 0.001}

LONGUEUR_MINIMALE_PLAUSIBLE = 0.5
LONGUEUR_MAXIMALE_PLAUSIBLE = 2000.0


def longueur_caracteristique(points: np.ndarray) -> float:
    points = np.asarray(points, dtype=float)
    if len(points) == 0:
        return 0.0
    return float(np.linalg.norm(points.max(axis=0) - points.min(axis=0)))


def resoudre_unite(information: InfoExport, choix: str, points: np.ndarray) -> tuple[float, dict]:
    """Retourne le facteur de conversion vers le metre et la trace de la decision."""

    declaree = information.unite_declaree
    if choix == "auto":
        if declaree is None:
            raise ErreurEntree(
                "UNITE_INDETERMINEE",
                "info.txt ne declare aucune unite : preciser --unite m ou --unite mm",
            )
        facteur = FACTEURS.get(declaree)
        if facteur is None:
            raise ErreurEntree(
                "UNITE_INCONNUE",
                f"unite declaree non prise en charge : {declaree}",
                {"unite": declaree},
            )
    else:
        facteur = FACTEURS[choix]

    longueur_document = longueur_caracteristique(points)
    longueur_metres = longueur_document * facteur
    trace = {
        "unite_declaree": declaree,
        "unite_retenue": "m" if facteur == 1.0 else "mm",
        "facteur_vers_metre": facteur,
        "longueur_caracteristique_document": round(longueur_document, 6),
        "longueur_caracteristique_metres": round(longueur_metres, 3),
    }

    if not (LONGUEUR_MINIMALE_PLAUSIBLE <= longueur_metres <= LONGUEUR_MAXIMALE_PLAUSIBLE):
        raise ErreurEntree(
            "UNITES_INCOHERENTES",
            "la geometrie convertie n'a pas une dimension d'ouvrage : verifier l'unite de l'export",
            trace,
        )

    trace["unite_forcee"] = choix != "auto" and declaree is not None and FACTEURS.get(choix) != FACTEURS.get(declaree)
    return facteur, trace
