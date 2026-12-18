"""Exports du maillage : OBJ, rapport texte et resume JSON."""

from __future__ import annotations

import json
import os

import numpy as np

from .maillage import Maillage
from .pslg import Pslg
from .validation import Journal

ENTETE_OBJ = "# Maillage contraint de l'intrados (prototype valide par controles)"


def ecrire_obj(chemin: str, maillage: Maillage) -> str:
    with open(chemin, "w", encoding="ascii") as flux:
        flux.write(ENTETE_OBJ + "\n")
        flux.write(f"# triangles {len(maillage.triangles)}\n")
        for x, y, z in maillage.xyz:
            flux.write(f"v {x:.9f} {y:.9f} {z:.9f}\n")
        for a, b, c in maillage.triangles:
            flux.write(f"f {a + 1} {b + 1} {c + 1}\n")
    return chemin


def ecrire_contraintes(chemin: str, pslg: Pslg) -> str:
    """Ecrit les segments contraints retenus : le contrat que le maillage doit honorer."""

    with open(chemin, "w", encoding="ascii") as flux:
        flux.write("idx;x1;y1;z1;x2;y2;z2\n")
        for indice, (a, b) in enumerate(pslg.segments.tolist()):
            debut, fin = pslg.xyz[a], pslg.xyz[b]
            flux.write(
                "%d;%.9f;%.9f;%.9f;%.9f;%.9f;%.9f\n"
                % (indice, debut[0], debut[1], debut[2], fin[0], fin[1], fin[2])
            )
    return chemin


def lire_contraintes(chemin: str) -> np.ndarray:
    segments = []
    with open(chemin, "r", encoding="ascii") as flux:
        next(flux, None)
        for ligne in flux:
            morceaux = ligne.strip().replace(",", ".").split(";")
            if len(morceaux) != 7:
                continue
            try:
                valeurs = [float(valeur) for valeur in morceaux[1:]]
            except ValueError:
                continue
            segments.append([[valeurs[0], valeurs[1], valeurs[2]], [valeurs[3], valeurs[4], valeurs[5]]])
    return np.asarray(segments, dtype=float).reshape(-1, 2, 3)


def ecrire_rapport(chemin: str, journal: Journal, sections: dict) -> str:
    with open(chemin, "w", encoding="utf-8") as flux:
        flux.write("RAPPORT DE TRIANGULATION CONTRAINTE\n")
        flux.write("=" * 40 + "\n\n")
        for titre, contenu in sections.items():
            if not contenu:
                continue
            flux.write(f"[{titre}]\n")
            for cle, valeur in contenu.items():
                flux.write(f"  {cle:32s} {valeur}\n")
            flux.write("\n")
        flux.write("[DIAGNOSTICS]\n")
        for diagnostic in journal.diagnostics:
            flux.write("  " + diagnostic.ligne() + "\n")
        flux.write("\n[VERDICT]\n")
        flux.write(f"  erreurs {journal.compte('ERREUR')}, avertissements {journal.compte('AVERTISSEMENT')}\n")
        flux.write(f"  {journal.verdict()}\n")
    return chemin


def ecrire_json(chemin: str, contenu: dict) -> str:
    with open(chemin, "w", encoding="utf-8") as flux:
        json.dump(contenu, flux, indent=2, ensure_ascii=False)
    return chemin


def preparer_sortie(dossier: str) -> str:
    os.makedirs(dossier, exist_ok=True)
    return dossier
