"""Verification independante du maillage ecrit, hors du moteur de triangulation.

Le module ne reutilise ni la carte, ni le PSLG, ni les controles internes : il relit
l'OBJ produit et les exports Rhino, puis refait ses propres mesures. Il sert a
detecter un defaut que le moteur aurait a la fois produit et laisse passer.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import cKDTree

from .csv_rhino import lire_jeu
from .conformite import lire_aretes_contraintes, lire_identifiants
from .export import lire_contraintes
from .geometrie import ecarts_a_geometrie, justifies
from .modele import JeuDonnees, Parametres
from .unites import resoudre_unite
from .validation import ErreurEntree, Journal

NOM_OBJ = "intrados_maillage.obj"
NOM_CONTRAINTES = "contraintes_retenues.csv"
NOM_IDENTIFIANTS = "points_identifiants.csv"
NOM_ARETES = "contraintes_aretes.csv"


@dataclass(frozen=True)
class MaillageLu:
    sommets: np.ndarray
    faces: np.ndarray

    @property
    def nb_sommets(self) -> int:
        return int(len(self.sommets))

    @property
    def nb_faces(self) -> int:
        return int(len(self.faces))


@dataclass
class RapportVerification:
    journal: Journal
    mesures: dict = field(default_factory=dict)
    chemins: dict = field(default_factory=dict)

    @property
    def verdict(self) -> str:
        return self.journal.verdict()

    @property
    def conforme(self) -> bool:
        return self.verdict == "CONFORME"

    def lignes(self) -> list[str]:
        return [diagnostic.ligne() for diagnostic in self.journal.diagnostics]


def lire_obj(chemin: str) -> MaillageLu:
    if not os.path.isfile(chemin):
        raise ErreurEntree("OBJ_ABSENT", "le maillage OBJ attendu est introuvable", {"chemin": chemin})
    sommets: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    with open(chemin, "r", encoding="ascii", errors="replace") as flux:
        for numero, ligne in enumerate(flux, start=1):
            morceaux = ligne.split()
            if not morceaux:
                continue
            if morceaux[0] == "v":
                if len(morceaux) < 4:
                    raise ErreurEntree(
                        "OBJ_ILLISIBLE", "sommet incomplet dans l'OBJ", {"ligne": numero}
                    )
                try:
                    sommets.append((float(morceaux[1]), float(morceaux[2]), float(morceaux[3])))
                except ValueError as erreur:
                    raise ErreurEntree(
                        "OBJ_ILLISIBLE",
                        f"coordonnee illisible dans l'OBJ : {erreur}",
                        {"ligne": numero},
                    ) from erreur
            elif morceaux[0] == "f":
                if len(morceaux) < 4:
                    raise ErreurEntree("OBJ_ILLISIBLE", "face incomplete dans l'OBJ", {"ligne": numero})
                index = []
                for jeton in morceaux[1:]:
                    valeur = jeton.split("/")[0]
                    try:
                        index.append(int(valeur) - 1)
                    except ValueError as erreur:
                        raise ErreurEntree(
                            "OBJ_ILLISIBLE",
                            f"indice de face illisible dans l'OBJ : {jeton}",
                            {"ligne": numero},
                        ) from erreur
                for position in range(1, len(index) - 1):
                    faces.append((index[0], index[position], index[position + 1]))
    if not sommets or not faces:
        raise ErreurEntree(
            "OBJ_VIDE",
            "l'OBJ ne contient pas de maillage exploitable",
            {"sommets": len(sommets), "faces": len(faces)},
        )
    return MaillageLu(np.asarray(sommets, dtype=float), np.asarray(faces, dtype=np.int64))


def _aretes(faces: np.ndarray) -> np.ndarray:
    aretes = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    return np.sort(aretes, axis=1)


def _boucles(aretes_frontiere: np.ndarray) -> int:
    if not len(aretes_frontiere):
        return 0
    parents: dict[int, int] = {}

    def trouver(noeud: int) -> int:
        parents.setdefault(noeud, noeud)
        while parents[noeud] != noeud:
            parents[noeud] = parents[parents[noeud]]
            noeud = parents[noeud]
        return noeud

    for a, b in aretes_frontiere.tolist():
        racine_a, racine_b = trouver(int(a)), trouver(int(b))
        if racine_a != racine_b:
            parents[racine_a] = racine_b
    return len({trouver(noeud) for noeud in parents})


def _orientation_incoherente(faces: np.ndarray) -> int:
    """Compte les aretes partagees parcourues dans le meme sens par deux triangles."""

    if not len(faces):
        return 0
    sens: dict[tuple[int, int], list[int]] = {}
    for triangle in faces.tolist():
        for a, b in ((triangle[0], triangle[1]), (triangle[1], triangle[2]), (triangle[2], triangle[0])):
            cle = (min(a, b), max(a, b))
            sens.setdefault(cle, []).append(1 if a < b else -1)
    incoherentes = 0
    for valeurs in sens.values():
        if len(valeurs) == 2 and valeurs[0] == valeurs[1]:
            incoherentes += 1
    return incoherentes


def _segments_3d(jeu: JeuDonnees) -> np.ndarray:
    blocs = [np.column_stack([anneau[:-1], anneau[1:]]).reshape(-1, 2, 3) for anneau in [jeu.contour, *jeu.trous]]
    blocs += [
        np.column_stack([courbe.points[:-1], courbe.points[1:]]).reshape(-1, 2, 3)
        for courbe in jeu.guides
        if len(courbe.points) >= 2
    ]
    return np.vstack(blocs) if blocs else np.empty((0, 2, 3))


def _sources_3d(jeu: JeuDonnees) -> np.ndarray:
    blocs = [np.asarray(jeu.points, dtype=float), jeu.contour, *jeu.trous]
    for courbe in jeu.guides:
        blocs.append(courbe.points)
    return np.vstack(blocs)


def couverture_contraintes(
    sommets: np.ndarray,
    faces: np.ndarray,
    segments: np.ndarray,
    tolerance: float,
) -> tuple[list[float], float]:
    """Part de chaque segment contraint couverte par une arete du maillage, mesuree en 3D."""

    aretes = np.unique(_aretes(faces), axis=0)
    if not len(aretes) or not len(segments):
        return [], 1.0
    origine = sommets[aretes[:, 0]]
    extremite = sommets[aretes[:, 1]]
    milieux = 0.5 * (origine + extremite)
    arbre = cKDTree(milieux)
    non_couvertes: list[float] = []
    minimum = 1.0
    for segment in segments:
        debut, fin = segment
        longueur = float(np.linalg.norm(fin - debut))
        if longueur <= tolerance:
            continue
        direction = (fin - debut) / longueur
        candidats = arbre.query_ball_point(0.5 * (debut + fin), 0.5 * longueur + tolerance)
        if not candidats:
            non_couvertes.append(0.0)
            minimum = 0.0
            continue
        indices = np.asarray(candidats, dtype=np.int64)
        perpendiculaires = np.maximum(
            np.linalg.norm(np.cross(origine[indices] - debut, direction), axis=1),
            np.linalg.norm(np.cross(extremite[indices] - debut, direction), axis=1),
        )
        alignes = perpendiculaires <= tolerance
        if not alignes.any():
            non_couvertes.append(0.0)
            minimum = 0.0
            continue
        indices = indices[alignes]
        debut_projete = np.dot(origine[indices] - debut, direction) / longueur
        fin_projetee = np.dot(extremite[indices] - debut, direction) / longueur
        bornes_basses = np.clip(np.minimum(debut_projete, fin_projetee), 0.0, 1.0)
        bornes_hautes = np.clip(np.maximum(debut_projete, fin_projetee), 0.0, 1.0)
        couvert = _union_longueur(bornes_basses, bornes_hautes)
        minimum = min(minimum, couvert)
        if couvert < 1.0 - 1e-6:
            non_couvertes.append(round(float(couvert), 6))
    return non_couvertes, minimum


def _union_longueur(basses: np.ndarray, hautes: np.ndarray) -> float:
    ordre = np.argsort(basses)
    basses, hautes = basses[ordre], hautes[ordre]
    total = 0.0
    debut, fin = float(basses[0]), float(hautes[0])
    for bas, haut in zip(basses[1:], hautes[1:]):
        if bas <= fin:
            fin = max(fin, float(haut))
        else:
            total += fin - debut
            debut, fin = float(bas), float(haut)
    total += fin - debut
    return total


def _contraintes_ecartees(
    retenues: np.ndarray,
    sources: np.ndarray,
    trace: np.ndarray,
    tolerance: float,
) -> tuple[int, float]:
    """Contraintes retenues dont une extremite s'ecarte de la geometrie exportee."""

    if not len(retenues):
        return 0, 0.0
    extremites = np.vstack([retenues[:, 0], retenues[:, 1]])
    ecarts = ecarts_a_geometrie(extremites, sources, trace, tolerance).reshape(2, -1)
    nombre = int((ecarts > tolerance).any(axis=0).sum())
    return nombre, float(ecarts.max())


def _nombre_non_justifies(
    sommets: np.ndarray,
    sources: np.ndarray,
    segments: np.ndarray,
    tolerance: float,
) -> int:
    """Sommets qui ne viennent ni d'un point, ni du trace d'une courbe exportee."""

    if not len(sommets):
        return 0
    return int((~justifies(sommets, sources, segments, tolerance)).sum())


def _points_manquants(
    sommets: np.ndarray,
    jeu: JeuDonnees,
    tolerance: float,
) -> tuple[int, float]:
    points = np.asarray(jeu.points, dtype=float)
    if not len(points):
        return 0, 0.0
    arbre = cKDTree(sommets)
    distances, _ = arbre.query(points)
    manquants = int((distances > tolerance).sum())
    return manquants, float(distances.max())


def aretes_obligatoires(
    sommets: np.ndarray,
    faces: np.ndarray,
    identifiants: list[dict],
    aretes: list[dict],
    tolerance: float,
) -> dict:
    """Controle independant E_C ⊆ E_M, dans l'espace d'identifiants publie."""

    coordonnees = np.asarray([entree["xyz"] for entree in identifiants], dtype=float).reshape(-1, 3)
    ecart = (
        float(np.abs(coordonnees - sommets).max())
        if len(coordonnees) == len(sommets) and len(sommets)
        else float("inf")
    )
    edges = {tuple(sorted((int(a), int(b)))) for a, b in _aretes(faces).tolist()}
    manquantes = [
        entree
        for entree in aretes
        if tuple(sorted((entree["point_a"], entree["point_b"]))) not in edges
    ]
    return {
        "identifiants": int(len(identifiants)),
        "sommets_obj": int(len(sommets)),
        "ecart_maximal_identifiants": ecart,
        "aretes_obligatoires": int(len(aretes)),
        "aretes_obligatoires_absentes": int(len(manquantes)),
        "courbes_concernees": sorted({int(entree["curve_id"]) for entree in manquantes})[:20],
    }


def verifier(
    maillage: MaillageLu,
    jeu: JeuDonnees | None,
    parametres: Parametres,
    contraintes: np.ndarray | None = None,
    identifiants: list[dict] | None = None,
    aretes_obligatoires_attendues: list[dict] | None = None,
) -> RapportVerification:
    journal = Journal()
    sommets = maillage.sommets
    faces = maillage.faces
    tolerance = parametres.tolerance
    strict = parametres.mode == "strict"

    hors_limites = (faces < 0).any() or (faces >= len(sommets)).any()
    if hors_limites:
        journal.erreur(
            "INDICES_INVALIDES",
            "au moins une face reference un sommet inexistant",
            faces=maillage.nb_faces,
            sommets=maillage.nb_sommets,
        )
        faces_valides = faces[((faces >= 0).all(axis=1)) & ((faces < len(sommets)).all(axis=1))]
    else:
        faces_valides = faces

    repetitions = int(
        (
            (faces_valides[:, 0] == faces_valides[:, 1])
            | (faces_valides[:, 1] == faces_valides[:, 2])
            | (faces_valides[:, 0] == faces_valides[:, 2])
        ).sum()
    )
    if repetitions:
        journal.erreur("FACES_REPETITIVES", "faces utilisant deux fois le meme sommet", nb=repetitions)
    uniques = faces_valides[~((faces_valides == np.roll(faces_valides, 1, axis=1)).any(axis=1))]

    a = sommets[uniques[:, 0]]
    b = sommets[uniques[:, 1]]
    c = sommets[uniques[:, 2]]
    aires = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    degenerees = int((aires <= 1e-12).sum())
    if degenerees:
        journal.erreur("FACES_DEGENEREES", "faces d'aire nulle", nb=degenerees)
    aire_totale = float(aires.sum())
    if aire_totale <= 0:
        journal.erreur("AIRE_NULLE", "la surface totale du maillage est nulle")

    nettoye = uniques[aires > 1e-12]
    aretes = _aretes(nettoye) if len(nettoye) else np.empty((0, 2), dtype=np.int64)
    uniques_aretes, nombres = (
        np.unique(aretes, axis=0, return_counts=True) if len(aretes) else (np.empty((0, 2)), np.empty(0))
    )
    non_manifold = int((nombres > 2).sum())
    if non_manifold:
        journal.erreur("NON_MANIFOLD", "aretes partagees par plus de deux faces", nb=non_manifold)

    incoherentes = _orientation_incoherente(nettoye)
    if incoherentes:
        journal.erreur(
            "ORIENTATION_INCOHERENTE",
            "des faces voisines sont orientees en sens contraire",
            aretes=incoherentes,
        )

    sommets_utilises = int(len(np.unique(nettoye))) if len(nettoye) else 0
    euler = sommets_utilises - int(len(uniques_aretes)) + int(len(nettoye))
    frontieres = int((nombres == 1).sum())
    boucles = _boucles(uniques_aretes[nombres == 1]) if frontieres else 0
    attendues = 1 + (len(jeu.trous) if jeu is not None else 0)
    if boucles != attendues:
        journal.avertissement(
            "BOUCLES_FRONTIERE",
            "le nombre de boucles de bord ne correspond pas au contour et aux trous",
            trouve=boucles,
            attendu=attendues,
        )
    if jeu is not None and euler != 1 - len(jeu.trous):
        journal.avertissement(
            "CARACTERISTIQUE_EULER",
            "caracteristique d'Euler inattendue",
            trouve=euler,
            attendu=1 - len(jeu.trous),
        )

    proches = cKDTree(sommets)
    paires = proches.query_pairs(r=tolerance, output_type="ndarray")
    confondus = int(len(paires))
    if confondus:
        journal.erreur("SOMMETS_CONFONDUS", "sommets distincts a moins de la tolerance", nb=confondus)

    mesures = {
        "sommets": maillage.nb_sommets,
        "faces": maillage.nb_faces,
        "faces_retenues": int(len(nettoye)),
        "aretes": int(len(uniques_aretes)),
        "aretes_frontiere": frontieres,
        "boucles_frontiere": boucles,
        "boucles_attendues": attendues,
        "euler": euler,
        "aire_3d": aire_totale,
        "aretes_non_manifold": non_manifold,
        "aretes_orientation_incoherente": incoherentes,
        "sommets_confondus": confondus,
        "mode": parametres.mode,
        "tolerance": tolerance,
    }

    if contraintes is not None:
        segments = np.asarray(contraintes, dtype=float).reshape(-1, 2, 3)
    elif jeu is not None:
        segments = _segments_3d(jeu)
    else:
        segments = np.empty((0, 2, 3))

    if jeu is not None and contraintes is not None:
        exportees = _segments_3d(jeu)
        mesures["contraintes_exportees"] = int(len(exportees))
        mesures["contraintes_retenues"] = int(len(segments))
        journal.information(
            "CONTRAT_CONTRAINTES",
            "contraintes retenues comparees a la geometrie exportee ; "
            "les exclusions sont motivees dans le journal du moteur",
            retenues=int(len(segments)),
            exportees=int(len(exportees)),
        )
        ecartees, ecart_maximal = _contraintes_ecartees(
            segments, _sources_3d(jeu), exportees, tolerance
        )
        mesures["contraintes_ecartees"] = ecartees
        mesures["ecart_maximal_contraintes"] = round(ecart_maximal, 6)
        seuil_contrat = max(10.0 * tolerance, 0.02)
        if ecart_maximal > seuil_contrat:
            journal.avertissement(
                "CONTRAT_INCOHERENT",
                "des contraintes retenues s'ecartent de la geometrie exportee : "
                "verifier la reconciliation des hauteurs le long des courbes",
                nb=ecartees,
                ecart_maximal=round(ecart_maximal, 4),
            )
        else:
            journal.information(
                "CONTRAT_GEOMETRIE",
                "les contraintes retenues suivent la geometrie exportee",
                nb=int(len(segments)),
                ecart_maximal=round(ecart_maximal, 6),
            )

    if len(segments):
        non_couvertes, minimum = couverture_contraintes(sommets, nettoye, segments, tolerance)
        mesures["contraintes"] = int(len(segments))
        mesures["contraintes_non_couvertes"] = len(non_couvertes)
        mesures["couverture_minimale"] = round(float(minimum), 6)
        if non_couvertes:
            journal.erreur(
                "CONTRAINTES_NON_COUVERTES",
                "des segments contraints ne sont pas couverts par les aretes du maillage",
                nb=len(non_couvertes),
                couverture_minimale=round(float(minimum), 6),
            )
        else:
            journal.information(
                "CONTRAINTES_COUVERTES",
                "toutes les contraintes sont couvertes, mesurees en 3D depuis l'OBJ",
                nb=int(len(segments)),
            )

    if identifiants is not None and aretes_obligatoires_attendues is not None:
        controle = aretes_obligatoires(
            sommets, nettoye, identifiants, aretes_obligatoires_attendues, tolerance
        )
        mesures.update(controle)
        if controle["identifiants"] != controle["sommets_obj"] or (
            controle["ecart_maximal_identifiants"] > tolerance
        ):
            journal.erreur(
                "IDENTIFIANTS_INCOHERENTS",
                "la table d'identifiants ne correspond pas aux sommets de l'OBJ",
                identifiants=controle["identifiants"],
                sommets=controle["sommets_obj"],
                ecart=round(controle["ecart_maximal_identifiants"], 6),
            )
        if controle["aretes_obligatoires_absentes"]:
            journal.erreur(
                "CONTRAINTE_ABSENTE",
                "des aretes obligatoires issues des courbes ne sont pas des aretes du maillage",
                nb=controle["aretes_obligatoires_absentes"],
                curve_ids=controle["courbes_concernees"],
            )

    if jeu is not None:
        manquants, ecart = _points_manquants(sommets, jeu, tolerance)
        mesures["points_source_manquants"] = manquants
        mesures["ecart_maximal_points_source"] = round(ecart, 6)
        if manquants:
            journal.erreur(
                "POINTS_SOURCE_MANQUANTS",
                "des points du releve ne sont pas des sommets du maillage",
                nb=manquants,
                ecart_maximal=round(ecart, 6),
            )

        non_justifies = _nombre_non_justifies(sommets, _sources_3d(jeu), segments, tolerance)
        mesures["sommets_non_justifies"] = non_justifies
        if non_justifies:
            journal.avertissement(
                "SOMMETS_NON_JUSTIFIES",
                "des sommets du maillage ne correspondent a aucun point, contour ou guide exporte",
                nb=non_justifies,
            )
            if strict:
                journal.erreur(
                    "SOMMETS_NON_JUSTIFIES",
                    "le mode strict n'admet que des sommets issus de la geometrie exportee",
                    nb=non_justifies,
                )

    return RapportVerification(journal=journal, mesures=mesures)


def verifier_sortie(
    dossier_sortie: str,
    dossier_export: str | None = None,
    parametres: Parametres | None = None,
    fichier_points: str | None = None,
    nom_obj: str = NOM_OBJ,
) -> RapportVerification:
    parametres = parametres or Parametres()
    chemin = os.path.join(dossier_sortie, nom_obj)
    maillage = lire_obj(chemin)
    jeu = None
    if dossier_export:
        jeu = lire_jeu(dossier_export, fichier_points)
        facteur, _ = resoudre_unite(jeu.information, parametres.unite, jeu.points)
        if facteur != 1.0:
            from .pipeline import _mettre_a_l_echelle

            jeu = _mettre_a_l_echelle(jeu, facteur)
    contraintes = None
    chemin_contraintes = os.path.join(dossier_sortie, NOM_CONTRAINTES)
    if os.path.isfile(chemin_contraintes):
        contraintes = lire_contraintes(chemin_contraintes)
        rapport_contraintes = chemin_contraintes
    else:
        rapport_contraintes = None
    identifiants = None
    chemin_identifiants = os.path.join(dossier_sortie, NOM_IDENTIFIANTS)
    chemin_aretes = os.path.join(dossier_sortie, NOM_ARETES)
    attendues = None
    if os.path.isfile(chemin_identifiants) and os.path.isfile(chemin_aretes):
        identifiants = lire_identifiants(chemin_identifiants)
        attendues = lire_aretes_contraintes(chemin_aretes)
    rapport = verifier(maillage, jeu, parametres, contraintes, identifiants, attendues)
    rapport.chemins["maillage"] = chemin
    if rapport_contraintes:
        rapport.chemins["contraintes"] = rapport_contraintes
    if dossier_export:
        rapport.chemins["export"] = dossier_export
    return rapport


def ecrire_rapport(chemin: str, rapport: RapportVerification) -> str:
    lignes = ["VERIFICATION INDEPENDANTE DU MAILLAGE", "=" * 38, ""]
    lignes.append("[MESURES]")
    for cle, valeur in rapport.mesures.items():
        lignes.append(f"  {cle:32s} {valeur}")
    lignes.append("")
    lignes.append("[DIAGNOSTICS]")
    lignes.extend("  " + ligne for ligne in rapport.lignes())
    lignes.append("")
    lignes.append("[VERDICT]")
    lignes.append(f"  erreurs {rapport.journal.compte('ERREUR')}, avertissements {rapport.journal.compte('AVERTISSEMENT')}")
    lignes.append(f"  {rapport.verdict}")
    with open(chemin, "w", encoding="utf-8") as flux:
        flux.write("\n".join(lignes) + "\n")
    return chemin
