"""Lecture des exports Rhino (CSV point-virgule, virgule decimale, BOM)."""

from __future__ import annotations

import csv
import io
import os
import re

import numpy as np

from .modele import Courbe, InfoExport, JeuDonnees, MaillageReference, ObjetRhino
from .validation import ErreurEntree

_UNITES = {
    "millimeters": "mm",
    "millimetres": "mm",
    "millimeter": "mm",
    "millimetre": "mm",
    "meters": "m",
    "metres": "m",
    "meter": "m",
    "metre": "m",
}

_NOMBRE = re.compile(r"[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][+-]?\d+)?")


def nombre(texte: str, contexte: str) -> float:
    valeur = (texte or "").strip().replace(" ", "").replace("\u00a0", "")
    if not _NOMBRE.fullmatch(valeur):
        raise ErreurEntree("VALEUR_NUMERIQUE", f"valeur numerique illisible : {texte!r}", {"contexte": contexte})
    return float(valeur.replace(",", "."))


def _lire_tableau(chemin: str) -> tuple[list[dict[str, str]], list[str]]:
    with open(chemin, encoding="utf-8-sig", newline="") as flux:
        lecteur = csv.DictReader(flux, delimiter=";")
        lignes = [dict(ligne) for ligne in lecteur]
        entetes = list(lecteur.fieldnames or [])
    return lignes, entetes


def _colonnes(chemin: str, requises: tuple[str, ...]) -> list[dict[str, str]]:
    lignes, entetes = _lire_tableau(chemin)
    if not lignes:
        raise ErreurEntree("FICHIER_VIDE", "aucune donnee exploitable", {"fichier": os.path.basename(chemin)})
    manquantes = [colonne for colonne in requises if colonne not in entetes]
    if manquantes:
        raise ErreurEntree(
            "COLONNES_MANQUANTES",
            f"colonnes attendues absentes : {', '.join(manquantes)}",
            {"fichier": os.path.basename(chemin), "entetes": entetes},
        )
    return lignes


def lire_points(chemin: str) -> np.ndarray:
    lignes = _colonnes(chemin, ("X", "Y", "Z"))
    points = np.empty((len(lignes), 3), dtype=float)
    for index, ligne in enumerate(lignes):
        for axe, cle in enumerate(("X", "Y", "Z")):
            points[index, axe] = nombre(ligne[cle], f"{os.path.basename(chemin)}:{index + 2}:{cle}")
    return points


def lire_courbes(chemin: str) -> list[Courbe]:
    lignes = _colonnes(chemin, ("courbe", "idx", "X", "Y", "Z"))
    par_courbe: dict[int, list[tuple[int, tuple[float, float, float]]]] = {}
    ferme: dict[int, bool] = {}
    lineaire: dict[int, bool] = {}
    for index, ligne in enumerate(lignes):
        contexte = f"{os.path.basename(chemin)}:{index + 2}"
        identifiant = int(nombre(ligne["courbe"], contexte))
        indice = int(nombre(ligne["idx"], contexte))
        triplet = tuple(nombre(ligne[cle], contexte) for cle in ("X", "Y", "Z"))
        par_courbe.setdefault(identifiant, []).append((indice, triplet))
        if "ferme" in ligne and ligne["ferme"] not in (None, ""):
            ferme[identifiant] = bool(int(nombre(ligne["ferme"], contexte)))
        if "lineaire" in ligne and ligne["lineaire"] not in (None, ""):
            lineaire[identifiant] = bool(int(nombre(ligne["lineaire"], contexte)))
    courbes = []
    for identifiant, elements in par_courbe.items():
        elements.sort(key=lambda element: element[0])
        indices = [indice for indice, _ in elements]
        if indices != list(range(len(indices))):
            raise ErreurEntree(
                "INDICES_DISCONTINUS",
                "les indices d'une courbe ne sont pas consecutifs a partir de 0",
                {"courbe": identifiant, "fichier": os.path.basename(chemin)},
            )
        courbes.append(
            Courbe(
                identifiant=identifiant,
                ferme=ferme.get(identifiant, False),
                points=np.array([point for _, point in elements], dtype=float),
                lineaire=lineaire.get(identifiant, True),
            )
        )
    courbes.sort(key=lambda courbe: courbe.identifiant)
    return courbes


def lire_info(chemin: str) -> InfoExport:
    if not os.path.exists(chemin):
        return InfoExport()
    with open(chemin, encoding="utf-8-sig") as flux:
        texte = flux.read()

    motifs = {
        "unite": re.compile(r"^Unites du document\s*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE),
        "tolerance": re.compile(
            r"^Tolerance absolue du document\s*:\s*([-+]?[\d.,]+(?:[eE][-+]?\d+)?)\s*$",
            re.IGNORECASE | re.MULTILINE,
        ),
        "discretisation": re.compile(
            r"^Tolerance discretisation\s*:\s*([-+]?[\d.,]+(?:[eE][-+]?\d+)?)\s*$",
            re.IGNORECASE | re.MULTILINE,
        ),
        "points": re.compile(r"^Points\s*:\s*(\d+)\s*$", re.IGNORECASE | re.MULTILINE),
        "erreurs": re.compile(r"^Erreurs export\s*:\s*(\d+)\s*$", re.IGNORECASE | re.MULTILINE),
    }
    valeurs = {cle: motif.search(texte) for cle, motif in motifs.items()}

    unite = None
    if valeurs["unite"]:
        brut = valeurs["unite"].group(1).strip().lower()
        unite = _UNITES.get(brut, brut or None)

    tolerance = nombre(valeurs["tolerance"].group(1), "tolerance") if valeurs["tolerance"] else None
    discretisation = (
        nombre(valeurs["discretisation"].group(1), "discretisation")
        if valeurs["discretisation"]
        else None
    )
    nb_points = int(valeurs["points"].group(1)) if valeurs["points"] else None
    erreurs = int(valeurs["erreurs"].group(1)) if valeurs["erreurs"] else None

    bornes = re.findall(r"(X|Y|Z) min/max\s*:\s*([\d.,]+)\s*/\s*([\d.,]+)", texte)
    bbox = None
    if len(bornes) == 3:
        ordonnees = {axe: (nombre(bas, "bbox"), nombre(haut, "bbox")) for axe, bas, haut in bornes}
        bbox = (
            ordonnees["X"][0],
            ordonnees["X"][1],
            ordonnees["Y"][0],
            ordonnees["Y"][1],
            ordonnees["Z"][0],
            ordonnees["Z"][1],
        )

    maillages: list[tuple[int, int, int, int]] = []
    detaille = re.compile(
        r"Maillage\s+(\d+)\s*:\s*(\d+)\s+sommets,\s*(\d+)\s+triangles,\s*(\d+)\s+quadrilateres",
        re.IGNORECASE,
    )
    simple = re.compile(r"Maillage\s+(\d+)\s*:\s*(\d+)\s+sommets,\s*(\d+)\s+faces", re.IGNORECASE)
    for ligne in texte.splitlines():
        propre = ligne.strip()
        correspondance = detaille.match(propre)
        if correspondance:
            maillages.append(tuple(int(valeur) for valeur in correspondance.groups()))
            continue
        correspondance = simple.match(propre)
        if correspondance:
            index, sommets, faces = (int(valeur) for valeur in correspondance.groups())
            maillages.append((index, sommets, faces, -1))

    return InfoExport(
        unite_declaree=unite,
        tolerance_document=tolerance,
        nb_points_declares=nb_points,
        bbox_declaree=bbox,
        tolerance_discretisation=discretisation,
        erreurs_export=erreurs,
        maillages_declares=tuple(maillages),
    )


def lire_objets(chemin: str) -> tuple[ObjetRhino, ...]:
    if not os.path.exists(chemin):
        return ()
    lignes = _colonnes(chemin, ("type", "index", "guid"))
    objets: list[ObjetRhino] = []
    for position, ligne in enumerate(lignes):
        contexte = f"{os.path.basename(chemin)}:{position + 2}"
        objets.append(
            ObjetRhino(
                type=(ligne.get("type") or "").strip(),
                index=int(nombre(ligne["index"], contexte)),
                guid=(ligne.get("guid") or "").strip(),
                nom=(ligne.get("nom") or "").strip(),
                calque=(ligne.get("calque") or "").strip(),
            )
        )
    return tuple(objets)


def lire_maillage_reference(dossier: str) -> MaillageReference | None:
    chemin_sommets = os.path.join(dossier, "mesh_sommets.csv")
    chemin_faces = os.path.join(dossier, "mesh_faces.csv")
    if not (os.path.exists(chemin_sommets) and os.path.exists(chemin_faces)):
        return None

    lignes_sommets = _colonnes(chemin_sommets, ("maillage", "idx", "X", "Y", "Z"))
    lignes_faces = _colonnes(chemin_faces, ("maillage", "A", "B", "C", "D"))

    par_maillage: dict[int, dict[int, tuple[float, float, float]]] = {}
    for position, ligne in enumerate(lignes_sommets):
        contexte = f"{os.path.basename(chemin_sommets)}:{position + 2}"
        maillage = int(nombre(ligne["maillage"], contexte))
        indice = int(nombre(ligne["idx"], contexte))
        point = tuple(nombre(ligne[cle], contexte) for cle in ("X", "Y", "Z"))
        par_maillage.setdefault(maillage, {})[indice] = point

    decalages: dict[int, int] = {}
    blocs: list[list[tuple[float, float, float]]] = []
    compteur = 0
    for maillage in sorted(par_maillage):
        indices = sorted(par_maillage[maillage])
        if indices != list(range(len(indices))):
            raise ErreurEntree(
                "MAILLAGE_INDICES_DISCONTINUS",
                "les indices de sommets d'un maillage ne sont pas consecutifs",
                {"maillage": maillage},
            )
        decalages[maillage] = compteur
        blocs.append([par_maillage[maillage][indice] for indice in indices])
        compteur += len(indices)

    sommets = np.array([point for bloc in blocs for point in bloc], dtype=float)
    faces: list[tuple[int, int, int]] = []
    quadrangles = 0
    degenerees = 0
    for position, ligne in enumerate(lignes_faces):
        contexte = f"{os.path.basename(chemin_faces)}:{position + 2}"
        maillage = int(nombre(ligne["maillage"], contexte))
        if maillage not in decalages:
            raise ErreurEntree(
                "MAILLAGE_FACE_ORPHELINE",
                "face rattachee a un maillage sans sommets",
                {"maillage": maillage},
            )
        nombre_sommets = len(par_maillage[maillage])
        a, b, c, d = (int(nombre(ligne[cle], contexte)) for cle in ("A", "B", "C", "D"))
        for indice in (a, b, c, d):
            if not 0 <= indice < nombre_sommets:
                raise ErreurEntree(
                    "MAILLAGE_INDICE_INVALIDE",
                    "indice de sommet hors du maillage",
                    {"maillage": maillage, "indice": indice, "sommets": nombre_sommets},
                )
        type_face = (ligne.get("type_face") or "").strip().upper()
        if type_face:
            est_quad = type_face.startswith("QUAD")
        else:
            est_quad = d != c
        decalage = decalages[maillage]
        if est_quad:
            quadrangles += 1
            faces.append((decalage + a, decalage + b, decalage + c))
            faces.append((decalage + a, decalage + c, decalage + d))
        else:
            faces.append((decalage + a, decalage + b, decalage + c))

    retenues = [face for face in faces if len(set(face)) == 3]
    degenerees = len(faces) - len(retenues)
    return MaillageReference(
        sommets=sommets,
        faces=np.array(retenues, dtype=np.int64),
        quadrangles=quadrangles,
        faces_degenerees=degenerees,
    )


def _premier_fichier(dossier: str, motifs: tuple[str, ...]) -> str | None:
    for motif in motifs:
        chemin = os.path.join(dossier, motif)
        if os.path.exists(chemin):
            return chemin
    return None


def lire_jeu(dossier: str, fichier_points: str | None = None) -> JeuDonnees:
    """Lit les quatre exports (points, contour, trous, guides) d'un dossier."""

    if not os.path.isdir(dossier):
        raise ErreurEntree("DOSSIER_INTROUVABLE", "le dossier d'entree n'existe pas", {"dossier": dossier})

    chemins = {
        "contour": _premier_fichier(dossier, ("contour_exterieur.csv",)),
        "trous": _premier_fichier(dossier, ("trous.csv",)),
        "guides": _premier_fichier(dossier, ("courbes_guides.csv",)),
    }
    for role, chemin in chemins.items():
        if chemin is None:
            raise ErreurEntree("FICHIER_MANQUANT", f"export « {role} » introuvable", {"dossier": dossier})

    points_chemin = fichier_points or _premier_fichier(dossier, ("points_intrados.csv", "BCH_CAVE_SOMMETS.csv"))
    if points_chemin is None:
        raise ErreurEntree("FICHIER_MANQUANT", "export de points introuvable", {"dossier": dossier})
    if not os.path.isabs(points_chemin):
        points_chemin = os.path.join(dossier, points_chemin)

    information = lire_info(os.path.join(dossier, "info.txt"))

    contour = lire_courbes(chemins["contour"])
    trous = lire_courbes(chemins["trous"])
    guides = lire_courbes(chemins["guides"])
    if len(contour) != 1:
        raise ErreurEntree("CONTOUR_MULTIPLE", "un seul contour exterieur est attendu", {"trouve": len(contour)})

    return JeuDonnees(
        points=lire_points(points_chemin),
        contour=_fermer(contour[0].points),
        trous=[_fermer(courbe.points) for courbe in trous],
        guides=guides,
        information=information,
        reference=lire_maillage_reference(dossier),
        objets=lire_objets(os.path.join(dossier, "objets_rhino.csv")),
    )


def _fermer(points: np.ndarray) -> np.ndarray:
    points = np.asarray(points, dtype=float)
    if len(points) < 3:
        raise ErreurEntree("COURBE_TROP_COURTE", "une courbe fermee exige au moins trois points", {"points": len(points)})
    if np.linalg.norm(points[0] - points[-1]) > 1e-9:
        points = np.vstack([points, points[0]])
    return points


def decrire(chemin: str) -> dict:
    """Metadonnees de lecture utiles au diagnostic (sans dependre du pipeline)."""

    with open(chemin, encoding="utf-8-sig", newline="") as flux:
        debut = io.StringIO(flux.read(4096))
    entetes = csv.DictReader(debut, delimiter=";").fieldnames or []
    with open(chemin, encoding="utf-8-sig", newline="") as flux:
        nombre_lignes = sum(1 for _ in csv.DictReader(flux, delimiter=";"))
    return {"entetes": entetes, "lignes": nombre_lignes}
