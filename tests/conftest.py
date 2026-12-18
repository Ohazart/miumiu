"""Fixtures : une voute synthetique dont la geometrie est connue exactement."""

from __future__ import annotations

import os

import numpy as np
import pytest

from intrados.chart import Chart, Releve
from intrados.modele import Courbe, InfoExport, JeuDonnees, Parametres
from intrados.pipeline import _points_de_surface

LONGUEUR = 12.0
LARGEUR = 8.0
FLECHE = 4.0
TROU = (5.0, 6.0, 3.0, 4.0)


def hauteur_voute(x, y):
    return FLECHE * np.sin(np.pi * np.asarray(y, dtype=float) / LARGEUR)


def _surface(x, y):
    x, y = np.broadcast_arrays(np.asarray(x, dtype=float), np.asarray(y, dtype=float))
    return np.column_stack([x, y, hauteur_voute(x, y)])


def contour_voute(pas=1.0):
    bas = _surface(np.arange(0.0, LONGUEUR + 1e-9, pas), 0.0)
    y_droite = np.arange(pas, LARGEUR, pas)
    droite = _surface(np.full(len(y_droite), LONGUEUR), y_droite)
    haut = _surface(np.arange(LONGUEUR, -1e-9, -pas), LARGEUR)
    y_gauche = np.arange(LARGEUR - pas, 0.0, -pas)
    gauche = _surface(np.full(len(y_gauche), 0.0), y_gauche)
    return np.vstack([bas, droite, haut, gauche, bas[:1]])


def anneau_trou(pas=0.25):
    x0, x1, y0, y1 = TROU
    bas = _surface(np.arange(x0, x1 + 1e-9, pas), y0)
    y_droite = np.arange(y0 + pas, y1, pas)
    droite = _surface(np.full(len(y_droite), x1), y_droite)
    haut = _surface(np.arange(x1, x0 - 1e-9, -pas), y1)
    y_gauche = np.arange(y1 - pas, y0, -pas)
    gauche = _surface(np.full(len(y_gauche), x0), y_gauche)
    return np.vstack([bas, droite, haut, gauche, bas[:1]])


def _ligne(x, y):
    return _surface(x, y)


def guides_voute():
    courbes = []
    for identifiant, x in ((100, 3.0), (101, 9.0)):
        y = np.arange(0.5, LARGEUR, 0.5)
        courbes.append(Courbe(identifiant, False, _ligne(np.full(len(y), x), y)))
    for identifiant, y in ((102, 2.0), (103, 6.0)):
        debut = 0.5 if identifiant == 102 else 0.25
        pas = 0.5 if identifiant == 102 else 1.0
        x = np.arange(debut, LONGUEUR, pas)
        courbes.append(Courbe(identifiant, False, _ligne(x, np.full(len(x), y))))
    croisee_a = _ligne(np.array([2.0, 4.0]), np.array([1.0, 3.0]))
    croisee_b = _ligne(np.array([2.0, 4.0]), np.array([3.0, 1.0]))
    courbes.append(Courbe(104, False, croisee_a))
    courbes.append(Courbe(105, False, croisee_b))
    courbes.append(Courbe(106, True, contour_voute().copy()))
    courbes.append(Courbe(107, False, _ligne(np.array([-2.0, -1.0]), np.array([-2.0, -1.0]))))
    return courbes


def points_voute(pas=0.5):
    x = np.arange(0.5, LONGUEUR, pas)
    y = np.arange(0.5, LARGEUR, pas)
    grille = np.array([[xi, yi] for xi in x for yi in y])
    x0, x1, y0, y1 = TROU
    dans_trou = (
        (grille[:, 0] > x0) & (grille[:, 0] < x1) & (grille[:, 1] > y0) & (grille[:, 1] < y1)
    )
    grille = grille[~dans_trou]
    return _surface(grille[:, 0], grille[:, 1])


def jeu_voute():
    return JeuDonnees(
        points=points_voute(),
        contour=contour_voute(),
        trous=[anneau_trou()],
        guides=guides_voute(),
        information=InfoExport(
            unite_declaree="m",
            tolerance_document=0.001,
            nb_points_declares=len(points_voute()),
        ),
    )


def _nombre(valeur: float, virgule: bool = False) -> str:
    texte = f"{valeur:.9f}"
    return texte.replace(".", ",") if virgule else texte


def ecrire_export(dossier: str, jeu: JeuDonnees, unite: str = "Meters", virgule: bool = True) -> str:
    os.makedirs(dossier, exist_ok=True)
    with open(os.path.join(dossier, "points_intrados.csv"), "w", encoding="utf-8-sig", newline="") as flux:
        flux.write("No;X;Y;Z\n")
        for index, (x, y, z) in enumerate(jeu.points, start=1):
            flux.write(f"{index};{_nombre(x, virgule)};{_nombre(y, virgule)};{_nombre(z, virgule)}\n")

    entete = "type;courbe;ferme;lineaire;idx;X;Y;Z\n"

    def ecrire_courbes(nom: str, courbes, type_ligne: str) -> None:
        with open(os.path.join(dossier, nom), "w", encoding="utf-8-sig", newline="") as flux:
            flux.write(entete)
            for courbe in courbes:
                for indice, (x, y, z) in enumerate(courbe.points):
                    ferme = 1 if courbe.ferme else 0
                    flux.write(
                        f"{type_ligne};{courbe.identifiant};{ferme};1;{indice};"
                        f"{_nombre(x)};{_nombre(y)};{_nombre(z)}\n"
                    )

    ecrire_courbes("contour_exterieur.csv", [Courbe(0, True, jeu.contour)], "CONTOUR")
    ecrire_courbes("trous.csv", [Courbe(0, True, trou) for trou in jeu.trous], "TROU")
    ecrire_courbes("courbes_guides.csv", jeu.guides, "GUIDE")

    with open(os.path.join(dossier, "info.txt"), "w", encoding="utf-8") as flux:
        flux.write(f"Unites du document : {unite}\r\n")
        flux.write("Tolerance absolue du document : 0.001000000\r\n")
        flux.write(f"Points : {len(jeu.points)}\r\n")
    return dossier


@pytest.fixture
def jeu():
    return jeu_voute()


@pytest.fixture
def dossier_export(tmp_path, jeu):
    return ecrire_export(str(tmp_path / "export"), jeu)


@pytest.fixture
def contexte(jeu):
    chart = Chart("plan_xy", np.eye(3))
    releve = Releve(chart, _points_de_surface(jeu), 0.001)
    return jeu, chart, releve, Parametres()


@pytest.fixture
def dossier_donnees_reelles():
    chemin = os.environ.get("MIUMIU_DONNEES_REELLES")
    if not chemin or not os.path.isdir(chemin):
        pytest.skip("MIUMIU_DONNEES_REELLES non defini : test sur les donnees reelles ignore")
    return chemin
