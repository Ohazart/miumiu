"""Exports du maillage : OBJ, rapport texte et resume JSON."""

from __future__ import annotations

import json
import os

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
        flux.write("  CONFORME\n" if not journal.erreurs else "  NON CONFORME\n")
    return chemin


def resume(maillage: Maillage, pslg: Pslg, journal: Journal, controles: dict) -> dict:
    return {
        "conforme": not journal.erreurs,
        "erreurs": [diagnostic.ligne() for diagnostic in journal.erreurs],
        "avertissements": [diagnostic.ligne() for diagnostic in journal.avertissements],
        "pslg": pslg.statistiques,
        "maillage": maillage.statistiques,
        "controles": controles,
    }


def ecrire_json(chemin: str, contenu: dict) -> str:
    with open(chemin, "w", encoding="utf-8") as flux:
        json.dump(contenu, flux, indent=2, ensure_ascii=False)
    return chemin


def preparer_sortie(dossier: str) -> str:
    os.makedirs(dossier, exist_ok=True)
    return dossier
