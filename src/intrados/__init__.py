"""Triangulation contrainte de l'intrados d'une voute a partir d'exports Rhino."""

from .modele import Courbe, InfoExport, JeuDonnees, Parametres
from .pipeline import Resultat, executer

__all__ = ["Courbe", "InfoExport", "JeuDonnees", "Parametres", "Resultat", "executer"]
__version__ = "0.1.0"
