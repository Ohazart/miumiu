"""Orchestration du pipeline complet : lecture, validation, maillage, export."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import numpy as np
import shapely
from shapely.geometry import Polygon

from .chart import Releve, choisir_chart
from .conformite import aretes_contraintes, construire as construire_conformite
from .conformite import ecrire_aretes_contraintes, ecrire_identifiants, identifiants
from .controles import controler
from .csv_rhino import lire_jeu
from .export import ecrire_contraintes, ecrire_json, ecrire_obj, ecrire_rapport, preparer_sortie
from .maillage import Maillage, Surface, mailler
from .modele import Courbe, JeuDonnees, MaillageReference, Parametres
from .pslg import Pslg, construire
from .reference import controler_reference
from .unites import resoudre_unite
from .validation import Journal

NOM_MAILLAGE = "intrados_maillage.obj"
NOM_CONTRAINTES = "contraintes_retenues.csv"
NOM_IDENTIFIANTS = "points_identifiants.csv"
NOM_ARETES = "contraintes_aretes.csv"
NOM_RAPPORT = "rapport_triangulation.txt"
NOM_RESUME = "rapport_triangulation.json"


@dataclass
class Resultat:
    conforme: bool
    journal: Journal
    pslg: Pslg | None = None
    maillage: Maillage | None = None
    controles: dict = field(default_factory=dict)
    sections: dict = field(default_factory=dict)
    chemins: dict = field(default_factory=dict)

    @property
    def verdict(self) -> str:
        return self.journal.verdict()

    @property
    def importable(self) -> bool:
        return self.verdict != "REFUSE"


def _mettre_a_l_echelle(jeu: JeuDonnees, facteur: float) -> JeuDonnees:
    if facteur == 1.0:
        return jeu
    reference = jeu.reference
    if reference is not None:
        reference = MaillageReference(
            sommets=reference.sommets * facteur,
            faces=reference.faces,
            quadrangles=reference.quadrangles,
            faces_degenerees=reference.faces_degenerees,
        )
    return JeuDonnees(
        points=jeu.points * facteur,
        contour=jeu.contour * facteur,
        trous=[trou * facteur for trou in jeu.trous],
        guides=[
            Courbe(courbe.identifiant, courbe.ferme, courbe.points * facteur, courbe.lineaire)
            for courbe in jeu.guides
        ],
        information=jeu.information,
        reference=reference,
        objets=jeu.objets,
    )


def _controler_entree(jeu: JeuDonnees, journal: Journal) -> dict:
    points = np.asarray(jeu.points, dtype=float)
    declares = jeu.information.nb_points_declares
    if declares is not None and len(points) != declares:
        journal.avertissement(
            "DECOMPTE_POINTS",
            "le fichier de points ne correspond pas au decompte declare par l'export",
            lus=len(points),
            declares=declares,
        )
    uniques = len(np.unique(np.round(points / 1e-6).astype(np.int64), axis=0)) if len(points) else 0
    ratio = uniques / len(points) if len(points) else 1.0
    if len(points) and ratio < 0.5:
        journal.avertissement(
            "SOUPE_DE_FACES",
            "le fichier de points contient des repetitions massives : il s'agit probablement d'une soupe de faces",
            lignes=len(points),
            uniques=uniques,
        )
    return {"points_lus": int(len(points)), "points_uniques": int(uniques), "ratio": round(float(ratio), 3)}


def _controler_export(jeu: JeuDonnees, journal: Journal) -> None:
    information = jeu.information
    discretisees = sum(1 for courbe in jeu.guides if not courbe.lineaire)
    if discretisees:
        journal.information(
            "COURBES_DISCRETISEES",
            "guides issus de la discretisation de courbes non lineaires",
            nb=discretisees,
            total=len(jeu.guides),
        )
    if information.tolerance_discretisation is not None:
        journal.information(
            "TOLERANCE_DISCRETISATION",
            "tolerance de discretisation declaree par l'export",
            valeur=information.tolerance_discretisation,
        )
    if information.erreurs_export:
        journal.avertissement(
            "EXPORT_INCOMPLET",
            "l'export Rhino signale des erreurs : des objets ont pu etre omis",
            nb=information.erreurs_export,
        )
    if jeu.objets:
        journal.information(
            "TRACABILITE",
            "objets Rhino identifies par GUID",
            nb=len(jeu.objets),
        )


def _points_de_surface(jeu: JeuDonnees) -> np.ndarray:
    """Points portes par la surface, bornes par l'emprise du contour (ecarte les aberrants)."""

    blocs = [np.asarray(jeu.points, dtype=float), jeu.contour, *jeu.trous]
    for courbe in jeu.guides:
        blocs.append(courbe.points)
    points = np.vstack(blocs)
    bornes = jeu.contour
    marge = 0.25 * float(np.linalg.norm(bornes.max(axis=0) - bornes.min(axis=0)))
    bas = bornes.min(axis=0) - marge
    haut = bornes.max(axis=0) + marge
    garde = np.all(points >= bas, axis=1) & np.all(points <= haut, axis=1)
    return points[garde]


def executer(
    dossier: str,
    sortie: str,
    parametres: Parametres | None = None,
    fichier_points: str | None = None,
) -> Resultat:
    parametres = parametres or Parametres()
    journal = Journal()

    jeu = lire_jeu(dossier, fichier_points)
    facteur, trace_unites = resoudre_unite(jeu.information, parametres.unite, jeu.points)
    if trace_unites.get("unite_forcee"):
        journal.avertissement(
            "UNITES_FORCEES",
            "unite imposee differente de l'unite declaree par l'export",
            declaree=trace_unites["unite_declaree"],
            retenue=trace_unites["unite_retenue"],
        )
    jeu = _mettre_a_l_echelle(jeu, facteur)
    entree = _controler_entree(jeu, journal)
    _controler_export(jeu, journal)
    journal.information(
        "UNITE_RETENUE",
        "unite appliquee a la geometrie",
        **trace_unites,
    )
    if parametres.mode == "strict":
        journal.information(
            "MODE_STRICT",
            "mode strict : aucun sommet ajoute, contraintes et domaine imperatifs",
            longueur_max_recherchee=parametres.longueur_max,
            longueur_min_alerte=parametres.longueur_min,
        )

    surface_points = _points_de_surface(jeu)
    segments3d = []
    anneaux = [jeu.contour, *jeu.trous]
    for anneau in anneaux:
        segments3d.append(np.column_stack([anneau[:-1], anneau[1:]]).reshape(-1, 2, 3))
    for courbe in jeu.guides:
        if len(courbe.points) >= 2:
            segments3d.append(np.column_stack([courbe.points[:-1], courbe.points[1:]]).reshape(-1, 2, 3))
    segments3d = np.vstack(segments3d)

    chart, plis = choisir_chart(
        surface_points, segments3d, parametres.tolerance, journal, parametres.seuil_pli
    )
    releve = Releve(chart, surface_points, parametres.tolerance)
    if len(jeu.points):
        uv_points = chart.projeter(jeu.points)
        dedans = shapely.covers(Polygon(chart.projeter(jeu.contour)), shapely.points(uv_points))
        if dedans.any():
            precision = releve.precision(uv_points[dedans], chart.hauteurs(jeu.points)[dedans])
            journal.information(
                "PRECISION_CARTE",
                "ecart entre hauteur relevee et hauteur des points source",
                median=round(precision[0], 6),
                max=round(precision[1], 6),
                au_dela_de_2cm=precision[2],
            )

    pslg = construire(jeu, chart, releve, parametres, journal)
    surface = Surface(pslg, chart, releve, parametres.tolerance)
    maillage = mailler(pslg, surface, parametres, journal)
    controles = controler(maillage, pslg, parametres, journal)
    reference = controler_reference(jeu, maillage, parametres, journal)

    dossier_sortie = preparer_sortie(sortie)
    table_identifiants = identifiants(jeu, pslg, maillage, parametres.tolerance)
    chemins = {
        "maillage": ecrire_obj(os.path.join(dossier_sortie, NOM_MAILLAGE), maillage),
        "contraintes": ecrire_contraintes(
            os.path.join(dossier_sortie, NOM_CONTRAINTES), pslg
        ),
        "identifiants": ecrire_identifiants(
            os.path.join(dossier_sortie, NOM_IDENTIFIANTS), table_identifiants
        ),
        "aretes": ecrire_aretes_contraintes(
            os.path.join(dossier_sortie, NOM_ARETES), aretes_contraintes(pslg)
        ),
    }
    sections = {
        "ENTREE": entree,
        "UNITES": trace_unites,
        "CARTE": {
            "retenue": chart.nom,
            "plis": plis.nb_plis,
            "plis_significatifs": plis.nb_plis_significatifs,
            "ecart_plis": round(plis.ecart_maximal, 4),
            "segments_ecrases": plis.nb_ecrases,
        },
        "PSLG": pslg.statistiques,
        "MAILLAGE": maillage.statistiques,
        "CONTROLES": controles,
        "REFERENCE": reference,
        "PARAMETRES": {
            "mode": parametres.mode,
            "verdict": journal.verdict(),
            "longueur_max": parametres.longueur_max,
            "longueur_min": parametres.longueur_min,
            "tolerance": parametres.tolerance,
            "angle_minimal": parametres.angle_minimal,
            "politique_plis": parametres.politique_plis,
        },
    }
    conformite = construire_conformite(jeu, pslg, maillage, controles, parametres, journal)
    sections["CONFORMITE"] = {
        "schema": conformite["schema_version"],
        "statut": conformite["status"],
        "sommets_ajoutes": conformite["mesh"]["new_vertices"],
        "points_non_representes": conformite["mesh"]["unused_input_points"],
        "connexions_preservees": "%d / %d"
        % (
            conformite["constraints"]["point_curve_connections_preserved"],
            conformite["constraints"]["point_curve_connections_expected"],
        ),
    }
    chemins["rapport"] = ecrire_rapport(os.path.join(dossier_sortie, NOM_RAPPORT), journal, sections)
    conformite["detail"] = {
        "verdict": journal.verdict(),
        "importable": journal.verdict() != "REFUSE",
        "maillage_importable": chemins["maillage"],
        "sommets_ajoutes_triangle": maillage.statistiques.get("sommets_ajoutes"),
        "erreurs": [diagnostic.ligne() for diagnostic in journal.erreurs],
        "avertissements": [diagnostic.ligne() for diagnostic in journal.avertissements],
        "pslg": pslg.statistiques,
        "maillage": maillage.statistiques,
        "controles": controles,
        "parametres": sections["PARAMETRES"],
        "chemins": chemins,
    }
    chemins["resume"] = ecrire_json(os.path.join(dossier_sortie, NOM_RESUME), conformite)

    return Resultat(
        conforme=journal.verdict() == "CONFORME",
        journal=journal,
        pslg=pslg,
        maillage=maillage,
        controles=controles,
        sections=sections,
        chemins=chemins,
    )
