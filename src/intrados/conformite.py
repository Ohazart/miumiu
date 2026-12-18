"""Contrat d'echange `miumiu.strict.v1` et tables d'identifiants.

Toutes les valeurs du contrat sont mesurees sur le maillage produit. Les deux tables
d'identifiants permettent a un appelant (Rhino) de refaire les controles sans faire
confiance au rapport : `points_identifiants.csv` est dans l'ordre des sommets de
l'OBJ, `contraintes_aretes.csv` exprime les aretes obligatoires dans ce meme espace
d'identifiants.
"""

from __future__ import annotations

import json

import numpy as np
from scipy.spatial import cKDTree

from .geometrie import distance_aux_segments, justifies
from .maillage import Maillage, _aretes
from .modele import JeuDonnees, Parametres
from .pslg import Pslg
from .validation import Journal

SCHEMA = "miumiu.strict.v1"
SEVERITES_CONTRAT = {"ERREUR": "ERROR", "AVERTISSEMENT": "WARNING", "INFORMATION": "INFO"}


def _sources(jeu: JeuDonnees) -> np.ndarray:
    blocs = [np.asarray(jeu.points, dtype=float), jeu.contour, *jeu.trous]
    for courbe in jeu.guides:
        blocs.append(courbe.points)
    return np.vstack(blocs)


def _connexions(
    jeu: JeuDonnees,
    pslg: Pslg,
    maillage: Maillage,
    tolerance: float,
) -> tuple[int, int]:
    """Points du releve situes sur une courbe, et ceux restes connectes au maillage."""

    points = np.asarray(jeu.points, dtype=float)
    segments = pslg.xyz[pslg.segments] if len(pslg.segments) else np.empty((0, 2, 3))
    if not len(points) or not len(segments):
        return 0, 0
    ecarts = distance_aux_segments(points, segments, tolerance)
    sur_courbe = points[ecarts <= tolerance]
    if not len(sur_courbe):
        return 0, 0

    sommets = maillage.xyz
    aretes = (
        np.unique(_aretes(maillage.triangles), axis=0)
        if len(maillage.triangles)
        else np.empty((0, 2))
    )
    incidentes: dict[int, list[int]] = {}
    for index, (a, b) in enumerate(aretes.tolist()):
        incidentes.setdefault(int(a), []).append(index)
        incidentes.setdefault(int(b), []).append(index)

    distances, voisins = cKDTree(sommets).query(sur_courbe)
    preserves = 0
    for distance, sommet in zip(distances, voisins):
        if distance > tolerance:
            continue
        for indice in incidentes.get(int(sommet), []):
            extremites = sommets[aretes[indice]]
            if (distance_aux_segments(extremites, segments, tolerance) <= tolerance).all():
                preserves += 1
                break
    return int(len(sur_courbe)), int(preserves)


def _deplaces(points: np.ndarray, sommets: np.ndarray, tolerance: float) -> int:
    if not len(points) or not len(sommets):
        return 0
    distances, _ = cKDTree(sommets).query(points)
    return int(((distances <= tolerance) & (distances > 1e-9)).sum())


def identifiants(
    jeu: JeuDonnees,
    pslg: Pslg,
    maillage: Maillage,
    tolerance: float,
) -> list[dict]:
    """Type et identifiant d'origine de chaque sommet du maillage, dans l'ordre OBJ."""

    sommets = maillage.xyz
    etiquettes = ["" for _ in range(len(sommets))]
    origines = ["" for _ in range(len(sommets))]
    if not len(sommets):
        return []
    arbre = cKDTree(sommets)

    def attribuer(points: np.ndarray, etiquette, prefixe: str) -> None:
        if not len(points):
            return
        distances, voisins = arbre.query(points)
        for position, (distance, voisin) in enumerate(zip(distances, voisins)):
            if distance <= tolerance and not etiquettes[int(voisin)]:
                etiquettes[int(voisin)] = etiquette
                origines[int(voisin)] = "%s%d" % (prefixe, position)

    attribuer(np.asarray(jeu.points, dtype=float), "POINT", "P")
    attribuer(jeu.contour, "CONTOUR", "C")
    for indice, anneau in enumerate(jeu.trous):
        attribuer(anneau, "TROU", "T%d_" % indice)
    for courbe in jeu.guides:
        attribuer(courbe.points, "GUIDE", "G%d_" % courbe.identifiant)

    trace = pslg.xyz[pslg.segments] if len(pslg.segments) else np.empty((0, 2, 3))
    if len(trace):
        restants = np.array([i for i, etiquette in enumerate(etiquettes) if not etiquette])
        if len(restants):
            ecarts = distance_aux_segments(sommets[restants], trace, tolerance)
            for indice, ecart in zip(restants.tolist(), ecarts.tolist()):
                etiquettes[indice] = "NOEUD" if ecart <= tolerance else "RAFFINEMENT"

    return [
        {
            "point_id": position,
            "x": float(sommets[position][0]),
            "y": float(sommets[position][1]),
            "z": float(sommets[position][2]),
            "type": etiquettes[position] or "RAFFINEMENT",
            "origine": origines[position],
        }
        for position in range(len(sommets))
    ]


def aretes_contraintes(pslg: Pslg) -> list[dict]:
    """Aretes obligatoires exprimees avec les identifiants de sommets du maillage."""

    lignes = []
    for indice, (a, b) in enumerate(pslg.segments.tolist()):
        etiquette = pslg.etiquettes[indice] if indice < len(pslg.etiquettes) else "contrainte"
        if etiquette.startswith("guide:"):
            type_arete, courbe = "GUIDE", int(etiquette.split(":", 1)[1])
        elif etiquette.startswith("trou:"):
            type_arete, courbe = "TROU", int(etiquette.split(":", 1)[1])
        elif etiquette == "contour":
            type_arete, courbe = "CONTOUR", -1
        else:
            type_arete, courbe = "CONTOUR", -1
        lignes.append(
            {"curve_id": courbe, "point_a": int(a), "point_b": int(b), "type": type_arete}
        )
    return lignes


def ecrire_identifiants(chemin: str, lignes: list[dict]) -> str:
    with open(chemin, "w", encoding="ascii") as flux:
        flux.write("point_id;X;Y;Z;type;origine\n")
        for ligne in lignes:
            flux.write(
                "%d;%.9f;%.9f;%.9f;%s;%s\n"
                % (ligne["point_id"], ligne["x"], ligne["y"], ligne["z"], ligne["type"], ligne["origine"])
            )
    return chemin


def ecrire_aretes_contraintes(chemin: str, lignes: list[dict]) -> str:
    with open(chemin, "w", encoding="ascii") as flux:
        flux.write("curve_id;point_a;point_b;type\n")
        for ligne in lignes:
            flux.write(
                "%d;%d;%d;%s\n"
                % (ligne["curve_id"], ligne["point_a"], ligne["point_b"], ligne["type"])
            )
    return chemin


def lire_identifiants(chemin: str) -> list[dict]:
    lignes = []
    with open(chemin, "r", encoding="ascii") as flux:
        next(flux, None)
        for ligne in flux:
            morceaux = ligne.strip().replace(",", ".").split(";")
            if len(morceaux) < 4:
                continue
            lignes.append(
                {
                    "point_id": int(morceaux[0]),
                    "xyz": (float(morceaux[1]), float(morceaux[2]), float(morceaux[3])),
                    "type": morceaux[4] if len(morceaux) > 4 else "",
                }
            )
    return lignes


def lire_aretes_contraintes(chemin: str) -> list[dict]:
    lignes = []
    with open(chemin, "r", encoding="ascii") as flux:
        next(flux, None)
        for ligne in flux:
            morceaux = ligne.strip().split(";")
            if len(morceaux) < 3:
                continue
            lignes.append(
                {
                    "curve_id": int(morceaux[0]),
                    "point_a": int(morceaux[1]),
                    "point_b": int(morceaux[2]),
                    "type": morceaux[3] if len(morceaux) > 3 else "",
                }
            )
    return lignes


def _diagnostics(journal: Journal) -> list[dict]:
    sortie = []
    for diagnostic in journal.diagnostics:
        entree = {
            "code": diagnostic.code,
            "severity": SEVERITES_CONTRAT.get(diagnostic.severite, diagnostic.severite),
            "message": diagnostic.message,
        }
        details = diagnostic.details or {}
        for cle in ("point_ids", "curve_ids"):
            if isinstance(details.get(cle), (list, tuple)) and len(details[cle]):
                entree[cle] = list(details[cle])
        sortie.append(entree)
    return sortie


def construire(
    jeu: JeuDonnees,
    pslg: Pslg,
    maillage: Maillage,
    controles: dict,
    parametres: Parametres,
    journal: Journal,
) -> dict:
    tolerance = parametres.tolerance
    sommets = maillage.xyz
    trace = pslg.xyz[pslg.segments] if len(pslg.segments) else np.empty((0, 2, 3))
    sources = _sources(jeu)
    points = np.asarray(jeu.points, dtype=float)

    justifie = (
        justifies(sommets, sources, trace, tolerance) if len(sommets) else np.zeros(0, dtype=bool)
    )
    nouveaux = int((~justifie).sum())

    if len(points) and len(sommets):
        distances, _ = cKDTree(sommets).query(points)
        non_representes = int((distances > tolerance).sum())
    else:
        non_representes = int(len(points))

    attendues, preservees = _connexions(jeu, pslg, maillage, tolerance)
    statistiques = maillage.statistiques
    requises = int(len(pslg.segments))

    return {
        "schema_version": SCHEMA,
        "status": journal.verdict(),
        "mode": parametres.mode,
        "units": "m",
        "tolerance_m": tolerance,
        "input": {
            "point_count": int(len(points)),
            "guide_count": int(len(jeu.guides)),
            "outer_count": 1,
            "hole_count": int(len(jeu.trous)),
        },
        "mesh": {
            "vertex_count": int(len(sommets)),
            "triangle_count": int(len(maillage.triangles)),
            "new_vertices": nouveaux,
            "moved_vertices": _deplaces(points, sommets, tolerance),
            "unused_input_points": non_representes,
            "degenerate_faces": int(controles.get("triangles_degeneres", 0)),
            "nonmanifold_edges": int(controles.get("aretes_non_manifold", 0)),
            "self_intersections": int(controles.get("triangles_superposes", 0)),
            "triangles_outside_domain": int(controles.get("triangles_hors_domaine", 0)),
            "triangles_inside_holes": int(controles.get("triangles_dans_trou", 0)),
            "max_edge_length_m": round(float(statistiques.get("longueur_max", 0.0)), 6),
        },
        "constraints": {
            "required_edges": requises,
            "covered_edges": requises - int(statistiques.get("contraintes_non_couvertes", 0)),
            "missing_edges": int(statistiques.get("contraintes_non_couvertes", 0)),
            "point_curve_connections_expected": attendues,
            "point_curve_connections_preserved": preservees,
        },
        "diagnostics": _diagnostics(journal),
    }


def ecrire(chemin: str, contenu: dict) -> str:
    with open(chemin, "w", encoding="utf-8") as flux:
        json.dump(contenu, flux, indent=2, ensure_ascii=False)
    return chemin
