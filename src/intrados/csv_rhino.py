"""Lecture des exports Rhino (CSV point-virgule, virgule decimale, BOM)."""

from __future__ import annotations

import csv
import io
import os
import re

import numpy as np

from .modele import Courbe, InfoExport, JeuDonnees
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
    for index, ligne in enumerate(lignes):
        contexte = f"{os.path.basename(chemin)}:{index + 2}"
        identifiant = int(nombre(ligne["courbe"], contexte))
        indice = int(nombre(ligne["idx"], contexte))
        triplet = tuple(nombre(ligne[cle], contexte) for cle in ("X", "Y", "Z"))
        par_courbe.setdefault(identifiant, []).append((indice, triplet))
        if "ferme" in ligne and ligne["ferme"] not in (None, ""):
            ferme[identifiant] = bool(int(nombre(ligne["ferme"], contexte)))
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
            )
        )
    courbes.sort(key=lambda courbe: courbe.identifiant)
    return courbes


def lire_info(chemin: str) -> InfoExport:
    if not os.path.exists(chemin):
        return InfoExport()
    with open(chemin, encoding="utf-8-sig") as flux:
        texte = flux.read()
    unite = None
    tolerance = None
    nb_points = None
    bbox = None
    for ligne in texte.splitlines():
        propre = ligne.strip()
        if propre.lower().startswith("unites du document"):
            valeur = propre.split(":", 1)[-1].strip().lower()
            unite = _UNITES.get(valeur, valeur or None)
        elif propre.lower().startswith("tolerance absolue"):
            tolerance = nombre(propre.split(":", 1)[-1], "tolerance")
        elif propre.lower().startswith("points") and ":" in propre:
            nb_points = int(nombre(propre.split(":", 1)[-1], "points"))
    bornes = re.findall(r"(X|Y|Z) min/max\s*:\s*([\d.,]+)\s*/\s*([\d.,]+)", texte)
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
    return InfoExport(unite, tolerance, nb_points, bbox)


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
