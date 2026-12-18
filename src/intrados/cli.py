"""Interface en ligne de commande du pipeline de triangulation."""

from __future__ import annotations

import argparse
import sys

from .modele import Parametres
from .pipeline import executer
from .validation import ErreurEntree


def _analyseur() -> argparse.ArgumentParser:
    analyseur = argparse.ArgumentParser(
        prog="intrados",
        description="Triangulation contrainte de l'intrados a partir des exports Rhino.",
    )
    analyseur.add_argument("--dossier", required=True, help="dossier des exports CSV")
    analyseur.add_argument("--sortie", default="sortie", help="dossier de sortie")
    analyseur.add_argument("--points", default=None, help="fichier de points a utiliser")
    analyseur.add_argument("--unite", default="auto", choices=("auto", "m", "mm"))
    analyseur.add_argument("--longueur-max", type=float, default=1.20)
    analyseur.add_argument("--longueur-min", type=float, default=0.20)
    analyseur.add_argument("--tolerance", type=float, default=0.001)
    analyseur.add_argument("--angle-minimal", type=float, default=18.0)
    analyseur.add_argument("--iterations", type=int, default=6)
    analyseur.add_argument("--plis", default="refus", choices=("refus", "ecarter"))
    analyseur.add_argument("--silencieux", action="store_true")
    return analyseur


def main(argv: list[str] | None = None) -> int:
    arguments = _analyseur().parse_args(argv)
    parametres = Parametres(
        longueur_max=arguments.longueur_max,
        longueur_min=arguments.longueur_min,
        tolerance=arguments.tolerance,
        unite=arguments.unite,
        politique_plis=arguments.plis,
        iterations=arguments.iterations,
        angle_minimal=arguments.angle_minimal,
    )
    try:
        resultat = executer(arguments.dossier, arguments.sortie, parametres, arguments.points)
    except ErreurEntree as erreur:
        print(erreur.diagnostic().ligne(), file=sys.stderr)
        return 2

    if not arguments.silencieux:
        for diagnostic in resultat.journal.diagnostics:
            print(diagnostic.ligne())
        print()
        print(f"maillage : {resultat.chemins['maillage']}")
        print(f"rapport  : {resultat.chemins['rapport']}")
        print(f"verdict  : {'CONFORME' if resultat.conforme else 'NON CONFORME'}")
    return 0 if resultat.conforme else 1


if __name__ == "__main__":
    raise SystemExit(main())
