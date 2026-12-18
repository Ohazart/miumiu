"""Interface en ligne de commande du pipeline de triangulation."""

from __future__ import annotations

import argparse
import os
import sys

from .modele import Parametres
from .pipeline import executer
from .validation import ErreurEntree

CODES_SORTIE = {"CONFORME": 0, "AVERTISSEMENT": 1, "REFUSE": 2}
CODE_ENTREE_INVALIDE = 3


def _analyseur() -> argparse.ArgumentParser:
    analyseur = argparse.ArgumentParser(
        prog="intrados",
        description="Triangulation contrainte de l'intrados a partir des exports Rhino.",
    )
    analyseur.add_argument("--dossier", required=True, help="dossier des exports CSV")
    analyseur.add_argument("--sortie", default="sortie", help="dossier de sortie")
    analyseur.add_argument("--points", default=None, help="fichier de points a utiliser")
    analyseur.add_argument("--unite", default="auto", choices=("auto", "m", "mm"))
    analyseur.add_argument("--mode", default="standard", choices=("standard", "strict"))
    analyseur.add_argument("--longueur-max", type=float, default=1.20)
    analyseur.add_argument("--longueur-min", type=float, default=0.20)
    analyseur.add_argument("--tolerance", type=float, default=0.001)
    analyseur.add_argument("--angle-minimal", type=float, default=18.0)
    analyseur.add_argument("--iterations", type=int, default=6)
    analyseur.add_argument("--plis", default="refus", choices=("refus", "ecarter"))
    analyseur.add_argument(
        "--verifier",
        action="store_true",
        help="relance une verification independante du maillage ecrit",
    )
    analyseur.add_argument("--silencieux", action="store_true")
    return analyseur


def _parametres(arguments: argparse.Namespace) -> Parametres:
    return Parametres(
        longueur_max=arguments.longueur_max,
        longueur_min=arguments.longueur_min,
        tolerance=arguments.tolerance,
        unite=arguments.unite,
        politique_plis=arguments.plis,
        iterations=arguments.iterations,
        angle_minimal=arguments.angle_minimal,
        mode=arguments.mode,
    )


def main(argv: list[str] | None = None) -> int:
    arguments = _analyseur().parse_args(argv)
    try:
        parametres = _parametres(arguments)
    except ValueError as erreur:
        print(f"ERREUR           PARAMETRES_INVALIDES          {erreur}", file=sys.stderr)
        return CODE_ENTREE_INVALIDE

    try:
        resultat = executer(arguments.dossier, arguments.sortie, parametres, arguments.points)
    except ErreurEntree as erreur:
        print(erreur.diagnostic().ligne(), file=sys.stderr)
        return CODE_ENTREE_INVALIDE

    if not arguments.silencieux:
        for diagnostic in resultat.journal.diagnostics:
            print(diagnostic.ligne())
        print()
        print(f"maillage : {resultat.chemins['maillage']}")
        print(f"rapport  : {resultat.chemins['rapport']}")
        print(f"verdict  : {resultat.verdict}")

    if arguments.verifier:
        from .verification import ecrire_rapport, verifier_sortie

        rapport = verifier_sortie(
            arguments.sortie, arguments.dossier, parametres, arguments.points
        )
        chemin = ecrire_rapport(
            os.path.join(arguments.sortie, "verification_triangulation.txt"), rapport
        )
        if not arguments.silencieux:
            for ligne in rapport.lignes():
                print(ligne)
            print(f"verification : {chemin}")
        if rapport.verdict == "REFUSE":
            return CODES_SORTIE["REFUSE"]

    return CODES_SORTIE[resultat.verdict]


def _analyseur_verification() -> argparse.ArgumentParser:
    analyseur = argparse.ArgumentParser(
        prog="intrados-verification",
        description="Verification independante d'un maillage deja ecrit.",
    )
    analyseur.add_argument("--sortie", required=True, help="dossier contenant le maillage")
    analyseur.add_argument("--dossier", default=None, help="dossier des exports CSV")
    analyseur.add_argument("--obj", default=None, help="chemin de l'OBJ a verifier")
    analyseur.add_argument("--points", default=None, help="fichier de points a utiliser")
    analyseur.add_argument("--unite", default="auto", choices=("auto", "m", "mm"))
    analyseur.add_argument("--mode", default="standard", choices=("standard", "strict"))
    analyseur.add_argument("--tolerance", type=float, default=0.001)
    analyseur.add_argument("--silencieux", action="store_true")
    return analyseur


def main_verification(argv: list[str] | None = None) -> int:
    from .verification import NOM_OBJ, ecrire_rapport, verifier_sortie

    arguments = _analyseur_verification().parse_args(argv)
    parametres = Parametres(tolerance=arguments.tolerance, unite=arguments.unite, mode=arguments.mode)
    try:
        rapport = verifier_sortie(
            arguments.sortie,
            arguments.dossier,
            parametres,
            arguments.points,
            nom_obj=arguments.obj or NOM_OBJ,
        )
    except ErreurEntree as erreur:
        print(erreur.diagnostic().ligne(), file=sys.stderr)
        return CODE_ENTREE_INVALIDE

    chemin = ecrire_rapport(
        os.path.join(arguments.sortie, "verification_triangulation.txt"), rapport
    )
    if not arguments.silencieux:
        for ligne in rapport.lignes():
            print(ligne)
        print()
        print(f"verification : {chemin}")
        print(f"verdict      : {rapport.verdict}")
    return CODES_SORTIE[rapport.verdict]


if __name__ == "__main__":
    raise SystemExit(main())
