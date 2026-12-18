"""Controles de qualite et de conformite du maillage produit."""

from __future__ import annotations

import numpy as np
import shapely
from shapely.geometry import Polygon

from .maillage import Maillage, _aretes, _aires
from .modele import Parametres
from .pslg import Pslg
from .validation import Journal


def _boucles_frontiere(aretes: np.ndarray, nombres: np.ndarray) -> int:
    frontieres = aretes[nombres == 1]
    if not len(frontieres):
        return 0
    parents: dict[int, int] = {}

    def trouver(noeud: int) -> int:
        parents.setdefault(noeud, noeud)
        while parents[noeud] != noeud:
            parents[noeud] = parents[parents[noeud]]
            noeud = parents[noeud]
        return noeud

    def unir(a: int, b: int) -> None:
        racine_a, racine_b = trouver(a), trouver(b)
        if racine_a != racine_b:
            parents[racine_a] = racine_b

    for a, b in frontieres.tolist():
        unir(int(a), int(b))
    return len({trouver(noeud) for noeud in parents})


def controler(
    maillage: Maillage,
    pslg: Pslg,
    parametres: Parametres,
    journal: Journal,
) -> dict:
    triangles = maillage.triangles
    uv = maillage.uv
    xyz = maillage.xyz

    aretes = _aretes(triangles)
    uniques, nombres = np.unique(aretes, axis=0, return_counts=True)
    longueurs = np.linalg.norm(xyz[uniques[:, 1]] - xyz[uniques[:, 0]], axis=1)

    aires_uv = _aires(triangles, np.column_stack([uv, np.zeros(len(uv))]))
    orientees = _aires_signees(triangles, uv)
    positives = int((orientees > 0).sum())
    negatives = int((orientees < 0).sum())
    degenerees = int((np.abs(orientees) <= 1e-12).sum())

    sommets_utilises = len(np.unique(triangles))
    euler = sommets_utilises - len(uniques) + len(triangles)
    euler_attendu = 1 - len(pslg.trous_uv)
    frontieres = int((nombres == 1).sum())
    boucles = _boucles_frontiere(uniques, nombres)
    non_manifold = int((nombres > 2).sum())

    centroides = uv[triangles].mean(axis=1)
    dans_domaine = shapely.covers(pslg.domaine, shapely.points(centroides))
    hors_domaine = int((~dans_domaine).sum())
    dans_trou = 0
    for anneau in pslg.domaine.interiors:
        polygone = Polygon(anneau)
        if len(centroides):
            dans_trou += int(shapely.contains_xy(polygone, centroides[:, 0], centroides[:, 1]).sum())

    superposes = _triangles_superposes(triangles, uv, parametres.tolerance)

    angles = _angles(triangles, uv)
    angle_minimal = float(angles.min()) if len(angles) else 0.0
    slivers = int((angles < parametres.angle_minimal).sum())

    statistiques = {
        "sommets_utilises": int(sommets_utilises),
        "aretes": int(len(uniques)),
        "aretes_frontiere": frontieres,
        "boucles_frontiere": boucles,
        "boucles_attendues": 1 + len(pslg.trous_uv),
        "euler": int(euler),
        "euler_attendu": int(euler_attendu),
        "triangles_orientes_positifs": positives,
        "triangles_orientes_negatifs": negatives,
        "triangles_degeneres": degenerees,
        "triangles_hors_domaine": hors_domaine,
        "triangles_dans_trou": dans_trou,
        "aretes_non_manifold": non_manifold,
        "triangles_superposes": superposes,
        "couverture_minimale": maillage.couverture_minimale,
        "contraintes_non_couvertes": len(maillage.contraintes_non_couvertes),
        "angle_minimal": angle_minimal,
        "triangles_angles_faibles": slivers,
        "aire_uv": float(aires_uv.sum()),
        "aire_3d": float(maillage.statistiques["aire_3d"]),
        "ratio_aire_3d_sur_uv": float(maillage.statistiques["aire_3d"] / aires_uv.sum())
        if aires_uv.sum() > 0
        else 0.0,
    }

    if maillage.contraintes_non_couvertes:
        journal.erreur(
            "CONTRAINTES_NON_COUVERTES",
            "des segments contraints ne sont pas entierement couverts par les aretes du maillage",
            nb=len(maillage.contraintes_non_couvertes),
            couverture_minimale=maillage.couverture_minimale,
        )
    else:
        journal.information("CONTRAINTES_RESPECTEES", "toutes les contraintes sont couvertes par le maillage")

    if degenerees:
        journal.erreur("TRIANGLES_DEGENERES", "triangles d'aire nulle", nb=degenerees)
    if positives and negatives:
        journal.erreur(
            "ORIENTATION_INCOHERENTE",
            "les triangles ne sont pas tous orientes dans le meme sens",
            positifs=positives,
            negatifs=negatives,
        )
    if hors_domaine:
        journal.erreur("TRIANGLES_HORS_DOMAINE", "triangles hors du domaine", nb=hors_domaine)
    if dans_trou:
        journal.erreur("TROU_ENVAHI", "triangles a l'interieur d'un trou", nb=dans_trou)
    if non_manifold:
        journal.erreur("NON_MANIFOLD", "aretes partagees par plus de deux triangles", nb=non_manifold)
    if superposes:
        journal.erreur(
            "TRIANGLES_SUPERPOSES",
            "triangles qui se recouvrent dans la carte : la surface est double ou repliee",
            nb=superposes,
        )
    if boucles != 1 + len(pslg.trous_uv):
        journal.avertissement(
            "BOUCLES_FRONTIERE",
            "le nombre de boucles de bord ne correspond pas au contour et aux trous",
            trouve=boucles,
            attendu=1 + len(pslg.trous_uv),
        )
    if euler != euler_attendu:
        journal.avertissement("CARACTERISTIQUE_EULER", "caracteristique d'Euler inattendue", trouve=euler, attendu=euler_attendu)
    trop_longues = longueurs > parametres.longueur_max * 1.001
    if trop_longues.any():
        if parametres.mode == "strict":
            journal.avertissement(
                "ARETES_TROP_LONGUES",
                "aretes depassant la longueur maximale : critere recherche, "
                "inatteignable sans ajouter de sommets",
                nb=int(trop_longues.sum()),
                longueur_max=parametres.longueur_max,
            )
        else:
            journal.erreur(
                "ARETES_TROP_LONGUES",
                "aretes depassant la longueur maximale apres raffinement",
                nb=int(trop_longues.sum()),
                longueur_max=parametres.longueur_max,
            )
        _diagnostiquer_raideur(uniques[trop_longues], uv, xyz, journal)
    if maillage.statistiques["aretes_trop_courtes"]:
        journal.avertissement(
            "ARETES_TROP_COURTES",
            "aretes plus courtes que la longueur minimale (geometrie source)",
            nb=maillage.statistiques["aretes_trop_courtes"],
            longueur_min=parametres.longueur_min,
        )
    if slivers:
        journal.avertissement("ANGLES_FAIBLES", "triangles sous l'angle minimal souhaite", nb=slivers)

    return statistiques


def _diagnostiquer_raideur(aretes: np.ndarray, uv: np.ndarray, xyz: np.ndarray, journal: Journal) -> None:
    """Localise les aretes longues concentrees sur des parois quasi verticales."""

    longueurs_3d = np.linalg.norm(xyz[aretes[:, 1]] - xyz[aretes[:, 0]], axis=1)
    longueurs_2d = np.linalg.norm(uv[aretes[:, 1]] - uv[aretes[:, 0]], axis=1)
    ratios = longueurs_3d / np.maximum(longueurs_2d, 1e-9)
    if np.median(ratios) < 2.0:
        return
    points = xyz[aretes.reshape(-1)]
    journal.avertissement(
        "ZONE_PAROI_VERTICALE",
        "les aretes longues sont concentrees sur des parois quasi verticales : "
        "une carte plane ne peut pas y respecter le critere, un decoupage en panneaux est necessaire",
        nb=int(len(aretes)),
        raideur_mediane=round(float(np.median(ratios)), 2),
        emprise=(
            round(float(points[:, 0].min()), 2),
            round(float(points[:, 0].max()), 2),
            round(float(points[:, 1].min()), 2),
            round(float(points[:, 1].max()), 2),
            round(float(points[:, 2].min()), 2),
            round(float(points[:, 2].max()), 2),
        ),
    )


def _triangles_superposes(triangles: np.ndarray, uv: np.ndarray, tolerance: float) -> int:
    """Paires de triangles non adjacents dont les projections se recouvrent."""

    if len(triangles) < 2:
        return 0
    polygones = [Polygon(uv[triangle]) for triangle in triangles]
    arbre = shapely.STRtree(polygones)
    gauche, droite = arbre.query(polygones, predicate="intersects")
    paires = 0
    seuil = max(tolerance * tolerance, 1e-12)
    for i, j in zip(gauche.tolist(), droite.tolist()):
        if i >= j:
            continue
        if len(set(triangles[i].tolist()) & set(triangles[j].tolist())):
            continue
        aire = polygones[i].intersection(polygones[j]).area
        if aire > seuil:
            paires += 1
    return paires


def _aires_signees(triangles: np.ndarray, uv: np.ndarray) -> np.ndarray:
    a = uv[triangles[:, 0]]
    b = uv[triangles[:, 1]]
    c = uv[triangles[:, 2]]
    return 0.5 * ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))


def _angles(triangles: np.ndarray, uv: np.ndarray) -> np.ndarray:
    a = uv[triangles[:, 0]]
    b = uv[triangles[:, 1]]
    c = uv[triangles[:, 2]]
    resultat = []
    for premiere, seconde, troisieme in ((a, b, c), (b, c, a), (c, a, b)):
        u = seconde - premiere
        v = troisieme - premiere
        cosinus = np.sum(u * v, axis=1) / (np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1) + 1e-30)
        resultat.append(np.degrees(np.arccos(np.clip(cosinus, -1.0, 1.0))))
    return np.min(np.vstack(resultat), axis=0)
