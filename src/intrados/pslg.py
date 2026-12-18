"""Construction du PSLG : sommets, segments contraints, trous, dans la carte."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import shapely
from scipy.spatial import cKDTree
from shapely.geometry import LineString, MultiLineString, Point, Polygon
from shapely.strtree import STRtree

from .chart import Chart, Releve
from .modele import Courbe, JeuDonnees, Parametres
from .validation import ErreurEntree, Journal


@dataclass(frozen=True)
class Pslg:
    uv: np.ndarray
    xyz: np.ndarray
    exact: np.ndarray
    segments: np.ndarray
    etiquettes: list[str]
    trous_uv: np.ndarray
    domaine: Polygon
    statistiques: dict

    @property
    def nb_sommets(self) -> int:
        return int(len(self.uv))

    @property
    def nb_segments(self) -> int:
        return int(len(self.segments))


def _aplatir(geometrie) -> list[LineString]:
    if geometrie.is_empty:
        return []
    if geometrie.geom_type == "LineString":
        return [geometrie]
    elements: list[LineString] = []
    for sous in getattr(geometrie, "geoms", []):
        elements.extend(_aplatir(sous))
    return elements


def _souder(points: np.ndarray, tolerance: float) -> tuple[np.ndarray, np.ndarray]:
    """Soude les points distants de moins de la tolerance, sans effet de grille."""

    points = np.asarray(points, dtype=float)
    nombre = len(points)
    if nombre == 0:
        return np.empty((0, 2)), np.empty(0, dtype=np.int64)
    arbre = cKDTree(points)
    parents = np.arange(nombre, dtype=np.int64)

    def racine(indice: int) -> int:
        while parents[indice] != indice:
            parents[indice] = parents[parents[indice]]
            indice = int(parents[indice])
        return indice

    for i, j in arbre.query_pairs(tolerance, output_type="ndarray"):
        ri, rj = racine(int(i)), racine(int(j))
        if ri != rj:
            parents[max(ri, rj)] = min(ri, rj)

    representants: dict[int, int] = {}
    inverse = np.empty(nombre, dtype=np.int64)
    uniques: list[np.ndarray] = []
    for position in range(nombre):
        racine_position = racine(position)
        cible = representants.get(racine_position)
        if cible is None:
            cible = len(uniques)
            representants[racine_position] = cible
            uniques.append(points[racine_position])
        inverse[position] = cible
    return np.array(uniques, dtype=float), inverse


def _cle(uv: np.ndarray, tolerance: float) -> np.ndarray:
    return np.round(np.asarray(uv, dtype=float) / tolerance).astype(np.int64)


def _segments_uniques(paires) -> list[tuple[int, int]]:
    vus: set[tuple[int, int]] = set()
    resultat: list[tuple[int, int]] = []
    for a, b in paires:
        a, b = int(a), int(b)
        if a == b:
            continue
        cle = (a, b) if a < b else (b, a)
        if cle in vus:
            continue
        vus.add(cle)
        resultat.append(cle)
    return resultat


def _empreinte(points: np.ndarray, tolerance: float) -> tuple:
    cle = _cle(np.asarray(points, dtype=float)[:, :2], tolerance)
    return tuple(sorted(map(tuple, cle.tolist())))


def _ecarter_guides(
    jeu: JeuDonnees,
    chart: Chart,
    domaine: Polygon,
    tolerance: float,
    journal: Journal,
) -> list[Courbe]:
    references = {_empreinte(jeu.contour, tolerance)}
    for trou in jeu.trous:
        references.add(_empreinte(trou, tolerance))
    retenues: list[Courbe] = []
    trop_courts: list[int] = []
    doublons: list[int] = []
    hors_domaine: list[int] = []
    partiels: dict[int, int] = {}
    for courbe in jeu.guides:
        if len(courbe.points) < 2:
            trop_courts.append(courbe.identifiant)
            continue
        if _empreinte(courbe.points, tolerance) in references:
            doublons.append(courbe.identifiant)
            continue
        uv = chart.projeter(courbe.points)
        interieur = shapely.covers(domaine, shapely.points(uv))
        if not interieur.any():
            hors_domaine.append(courbe.identifiant)
            continue
        if not interieur.all():
            partiels[courbe.identifiant] = int((~interieur).sum())
        retenues.append(courbe)

    if trop_courts:
        journal.avertissement(
            "GUIDE_TROP_COURT",
            "guides ignores : moins de deux points",
            nb=len(trop_courts),
            courbes=trop_courts[:10],
        )
    if doublons:
        journal.information(
            "GUIDE_DOUBLON",
            "guides ignores : duplicates geometriques du contour ou d'un trou",
            nb=len(doublons),
            courbes=doublons[:10],
        )
    if hors_domaine:
        journal.information(
            "GUIDE_HORS_DOMAINE",
            "guides ignores : entierement hors du domaine",
            nb=len(hors_domaine),
            courbes=hors_domaine[:10],
        )
    if partiels:
        journal.avertissement(
            "GUIDE_PARTIEL",
            "guides partiellement hors domaine : conserves tels quels",
            nb=len(partiels),
            points_dehors=sum(partiels.values()),
            courbes=sorted(partiels)[:10],
        )
    return retenues


def _decouper_t_jonctions(
    uv: np.ndarray,
    segments: list[tuple[int, int]],
    tolerance: float,
) -> tuple[int, list[tuple[int, int]]]:
    if not segments:
        return 0, segments
    arbre = cKDTree(uv)
    resultat: list[tuple[int, int]] = []
    modifies = 0
    for a, b in segments:
        origine, extremite = uv[a], uv[b]
        vecteur = extremite - origine
        longueur = float(np.linalg.norm(vecteur))
        if longueur <= tolerance:
            resultat.append((a, b))
            continue
        milieu = (origine + extremite) / 2.0
        interieurs: list[tuple[float, int]] = []
        for candidat in arbre.query_ball_point(milieu, longueur / 2.0 + tolerance):
            if candidat == a or candidat == b:
                continue
            ecart = vecteur[0] * (uv[candidat][1] - origine[1]) - vecteur[1] * (uv[candidat][0] - origine[0])
            if abs(ecart) / longueur > tolerance:
                continue
            position = float(np.dot(uv[candidat] - origine, vecteur) / (longueur * longueur))
            if 0.0 < position < 1.0:
                interieurs.append((position, int(candidat)))
        if not interieurs:
            resultat.append((a, b))
            continue
        modifies += 1
        interieurs.sort()
        precedent = a
        for _, candidat in interieurs:
            resultat.append((precedent, candidat))
            precedent = candidat
        resultat.append((precedent, b))
    return modifies, resultat


PASSES_DECOUPAGE = 12


def _decouper_longueurs(
    uv: np.ndarray,
    xyz: np.ndarray,
    segments: list[tuple[int, int]],
    longueur_max: float,
    tolerance: float,
    hauteur,
) -> tuple[int, np.ndarray, np.ndarray, list[tuple[int, int]]]:
    """Bissecte les segments contraints trop longs, jusqu'a stabilisation."""

    uv = np.asarray(uv, dtype=float)
    xyz = np.asarray(xyz, dtype=float)
    index: dict[tuple[int, ...], int] = {
        tuple(cle.tolist()): position for position, cle in enumerate(_cle(uv, tolerance))
    }
    ajouts_uv: list[np.ndarray] = []

    def nouveau(point_uv: np.ndarray) -> int:
        cle = tuple(_cle(point_uv[None, :], tolerance)[0].tolist())
        existant = index.get(cle)
        if existant is not None:
            return existant
        position = len(uv) + len(ajouts_uv)
        index[cle] = position
        ajouts_uv.append(point_uv)
        return position

    total = 0
    for _ in range(PASSES_DECOUPAGE):
        longueurs = [float(np.linalg.norm(xyz[a] - xyz[b])) for a, b in segments]
        marques = {k for k, longueur in enumerate(longueurs) if longueur > longueur_max * (1.0 + 1e-9)}
        if not marques:
            break
        total += len(marques)
        nouveaux: list[tuple[int, int]] = []
        for k, (a, b) in enumerate(segments):
            if k not in marques:
                nouveaux.append((a, b))
                continue
            milieu = nouveau((uv[a] + uv[b]) / 2.0)
            nouveaux.append((a, milieu))
            nouveaux.append((milieu, b))
        segments = nouveaux
        if ajouts_uv:
            arr = np.array(ajouts_uv, dtype=float)
            uv = np.vstack([uv, arr])
            xyz = np.vstack([xyz, np.asarray(hauteur(arr), dtype=float)])
            ajouts_uv = []
    return total, uv, xyz, segments


def _etiqueter(
    uv: np.ndarray,
    segments: list[tuple[int, int]],
    lignes: list[LineString],
    etiquettes: list[str],
    tolerance: float,
) -> list[str]:
    if not segments:
        return []
    arbre = STRtree(lignes)
    resultat: list[str] = []
    for a, b in segments:
        milieu = Point((uv[a] + uv[b]) / 2.0)
        etiquette = "contrainte"
        for indice in arbre.query(milieu):
            if lignes[int(indice)].distance(milieu) <= tolerance:
                etiquette = etiquettes[int(indice)]
                break
        resultat.append(etiquette)
    return resultat


def construire(
    jeu: JeuDonnees,
    chart: Chart,
    releve: Releve,
    parametres: Parametres,
    journal: Journal,
) -> Pslg:
    tolerance = parametres.tolerance

    uv_contour = chart.projeter(jeu.contour)
    uv_trous = [chart.projeter(trou) for trou in jeu.trous]
    for indice, anneau in enumerate(uv_trous):
        polygone = Polygon(anneau)
        if not polygone.is_valid or polygone.area <= 0:
            raise ErreurEntree(
                "TROU_INVALIDE",
                "l'anneau du trou est invalide apres projection",
                {"trou": indice, "raison": shapely.is_valid_reason(polygone)},
            )
    domaine = Polygon(uv_contour, uv_trous)
    if not domaine.is_valid:
        raise ErreurEntree(
            "DOMAINE_INVALIDE",
            "le contour projete n'est pas un polygone simple : la carte choisie ne convient pas",
            {"raison": shapely.is_valid_reason(domaine), "carte": chart.nom},
        )
    if domaine.area <= 0:
        raise ErreurEntree("DOMAINE_VIDE", "le domaine projeté a une aire nulle", {"carte": chart.nom})
    contour_polygone = Polygon(uv_contour)
    for indice, anneau in enumerate(uv_trous):
        if not contour_polygone.contains(Polygon(anneau)):
            raise ErreurEntree("TROU_HORS_CONTOUR", "un trou n'est pas interieur au contour", {"trou": indice})

    guides = _ecarter_guides(jeu, chart, domaine, tolerance, journal)

    blocs_uv: list[np.ndarray] = [uv_contour]
    blocs_xyz: list[np.ndarray] = [jeu.contour]
    for anneau_uv, anneau_xyz in zip(uv_trous, jeu.trous):
        blocs_uv.append(anneau_uv)
        blocs_xyz.append(anneau_xyz)
    for courbe in guides:
        blocs_uv.append(chart.projeter(courbe.points))
        blocs_xyz.append(courbe.points)

    points = np.asarray(jeu.points, dtype=float)
    if len(points):
        uv_points = chart.projeter(points)
        dedans = shapely.covers(domaine, shapely.points(uv_points))
        if (~dedans).any():
            if parametres.mode == "strict":
                dehors = points[~dedans]
                raise ErreurEntree(
                    "POINTS_HORS_DOMAINE",
                    "le mode strict refuse les points situes hors du domaine",
                    {
                        "hors_domaine": int(len(dehors)),
                        "conserves": int(dedans.sum()),
                        "carte": chart.nom,
                        "emprise_hors_domaine": (
                            round(float(dehors[:, 0].min()), 2),
                            round(float(dehors[:, 0].max()), 2),
                            round(float(dehors[:, 1].min()), 2),
                            round(float(dehors[:, 1].max()), 2),
                            round(float(dehors[:, 2].min()), 2),
                            round(float(dehors[:, 2].max()), 2),
                        ),
                    },
                )
            journal.avertissement(
                "POINTS_HORS_DOMAINE",
                "points source hors du domaine ecartes",
                ecartes=int((~dedans).sum()),
                conserves=int(dedans.sum()),
            )
        points = points[dedans]
        blocs_uv.append(uv_points[dedans])
        blocs_xyz.append(points)

    uv_brut = np.vstack(blocs_uv)
    xyz_brut = np.vstack(blocs_xyz)
    uv, inverse = _souder(uv_brut, tolerance)
    if len(uv) < len(uv_brut):
        journal.information("SOMMETS_FUSIONNES", "sommets confondus fusionnes", avant=len(uv_brut), apres=len(uv))

    exact_xyz: dict[int, np.ndarray] = {}
    conflits: list[float] = []
    quasi_confondus: list[float] = []
    for position, cible in enumerate(inverse):
        point = xyz_brut[position]
        reference = exact_xyz.get(int(cible))
        if reference is None:
            exact_xyz[int(cible)] = point
            continue
        ecart = float(np.linalg.norm(reference - point))
        if ecart > parametres.seuil_pli:
            conflits.append(ecart)
        elif ecart > tolerance:
            quasi_confondus.append(ecart)

    if quasi_confondus:
        journal.information(
            "SOMMETS_QUASI_CONFONDUS",
            "points quasi confondus fusionnes sous le seuil de pli",
            nb=len(quasi_confondus),
            ecart_maximal_metres=round(max(quasi_confondus), 4),
        )

    if conflits:
        ecart_maximal = max(conflits)
        journal.avertissement(
            "PLIS_GEOMETRIQUES",
            "des points distincts en 3D se confondent dans la carte retenue",
            nb=len(conflits),
            ecart_maximal_metres=round(ecart_maximal, 3),
            carte=chart.nom,
        )
        if parametres.politique_plis == "refus":
            raise ErreurEntree(
                "PLIS_NON_TOLERES",
                "la carte retenue replie la surface : decouper la surface en panneaux ou relancer avec --plis ecarter",
                {"carte": chart.nom, "nb_plis": len(conflits), "ecart_maximal_metres": round(ecart_maximal, 3)},
            )

    lignes: list[LineString] = []
    etiquettes_lignes: list[str] = []
    paires: list[tuple[int, int]] = []
    debut = 0
    for position in range(len(jeu.contour) - 1):
        paires.append((int(inverse[debut + position]), int(inverse[debut + position + 1])))
        etiquettes_lignes.append("contour")
    debut += len(jeu.contour)
    for indice, anneau in enumerate(jeu.trous):
        for position in range(len(anneau) - 1):
            paires.append((int(inverse[debut + position]), int(inverse[debut + position + 1])))
            etiquettes_lignes.append(f"trou:{indice}")
        debut += len(anneau)
    for courbe in guides:
        for position in range(len(courbe.points) - 1):
            paires.append((int(inverse[debut + position]), int(inverse[debut + position + 1])))
            etiquettes_lignes.append(f"guide:{courbe.identifiant}")
        debut += len(courbe.points)

    dedans = shapely.covers(domaine, shapely.points(uv))
    hors_domaine = 0
    for (a, b), etiquette in zip(paires, etiquettes_lignes):
        if a == b:
            continue
        if not (dedans[a] and dedans[b]):
            hors_domaine += 1
            continue
        lignes.append(LineString([uv[a], uv[b]]))

    if hors_domaine:
        journal.avertissement(
            "SEGMENTS_HORS_DOMAINE",
            "segments contraints touches par un point hors domaine : ecartes",
            nb=hors_domaine,
        )

    journal.information("SEGMENTS_CONTRINTS", "segments contraints initiaux", nb=len(lignes))

    noeuds = _aplatir(shapely.node(MultiLineString(lignes)))
    coordonnees = np.vstack([np.asarray(noeud.coords, dtype=float) for noeud in noeuds])
    base_sommets = len(uv)
    uv, inverse_complet = _souder(np.vstack([uv, coordonnees]), tolerance)
    inverse_noeuds = inverse_complet[base_sommets:]

    paires_noeuds: list[tuple[int, int]] = []
    offset = 0
    for noeud in noeuds:
        taille = len(noeud.coords)
        indices = inverse_noeuds[offset : offset + taille]
        offset += taille
        for a, b in zip(indices, indices[1:]):
            paires_noeuds.append((int(a), int(b)))
    segments = _segments_uniques(paires_noeuds)
    journal.information("SEGMENTS_NODES", "segments apres nodage des croisements", nb=len(segments))

    xyz, exact_mask = _positions(uv, exact_xyz, releve, chart)

    modifies, segments = _decouper_t_jonctions(uv, segments, tolerance)
    journal.information("T_JONCTIONS", "segments decoupes sur des sommets interieurs", nb=modifies)

    if parametres.mode == "strict":
        decoupes = 0
    else:
        decoupes, uv, xyz, segments = _decouper_longueurs(
            uv,
            xyz,
            segments,
            parametres.longueur_max,
            tolerance,
            lambda points: chart.reconstruire(points, releve(points)),
        )
    if decoupes:
        journal.information("SEGMENTS_DECOUPES", "segments contraints scindes a la longueur maximale", nb=decoupes)
        exact_mask = np.array([indice in exact_xyz for indice in range(len(uv))], dtype=bool)

    segments = _segments_uniques(segments)
    representables: list[tuple[int, int]] = []
    ecrases: list[float] = []
    for a, b in segments:
        longueur_uv = float(np.linalg.norm(uv[a] - uv[b]))
        if longueur_uv <= tolerance:
            ecrases.append(longueur_uv)
            continue
        representables.append((a, b))
    if ecrases:
        journal.avertissement(
            "SEGMENTS_ECRASES",
            "segments confondus en projection (paroi verticale) : non representables dans la carte, ecartes",
            nb=len(ecrases),
            longueur_uv_max=round(max(ecrases), 6),
        )
    segments = representables
    etiquettes = _etiqueter(uv, segments, lignes, etiquettes_lignes, tolerance)

    points_trous = []
    for anneau in uv_trous:
        points_trous.append(list(Polygon(anneau).representative_point().coords)[0])
    trous_uv = np.array(points_trous, dtype=float) if points_trous else np.empty((0, 2))

    statistiques = {
        "carte": chart.nom,
        "sommets": int(len(uv)),
        "sommets_exacts": int(exact_mask.sum()),
        "sommets_releves": int((~exact_mask).sum()),
        "segments": int(len(segments)),
        "guides_retenus": len(guides),
        "guides_ecartes": len(jeu.guides) - len(guides),
        "points_source_retenus": int(len(points)),
        "points_source_ecartes": int(len(jeu.points) - len(points)),
        "aire_domaine": float(domaine.area),
        "releve_hors_enveloppe": int(releve.hors_enveloppe),
    }

    return Pslg(
        uv=uv,
        xyz=xyz,
        exact=exact_mask,
        segments=np.array(segments, dtype=np.int64),
        etiquettes=etiquettes,
        trous_uv=trous_uv,
        domaine=domaine,
        statistiques=statistiques,
    )


def _positions(
    uv: np.ndarray,
    exact_xyz: dict[int, np.ndarray],
    releve: Releve,
    chart: Chart,
) -> tuple[np.ndarray, np.ndarray]:
    xyz = np.full((len(uv), 3), np.nan)
    for indice, point in exact_xyz.items():
        xyz[indice] = point
    a_relever = np.isnan(xyz).any(axis=1)
    if a_relever.any():
        xyz[a_relever] = chart.reconstruire(uv[a_relever], releve(uv[a_relever]))
    return xyz, ~a_relever
