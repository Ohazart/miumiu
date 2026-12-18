# -*- coding: utf-8 -*-
"""MIUMIU - Export geometrie intrados depuis Rhino 6 (IronPython 2.7).

Ecrit dans le dossier choisi, sans modifier le document Rhino :
    points_intrados.csv   X;Y;Z
    contour_exterieur.csv type;courbe;ferme;lineaire;idx;X;Y;Z
    trous.csv             idem
    courbes_guides.csv    idem
    mesh_sommets.csv      maillage;idx;X;Y;Z          (si maillage selectionne)
    mesh_faces.csv        maillage;A;B;C;D            (si maillage selectionne)
    objets_rhino.csv      type;index;guid;nom;calque  (tracabilite)
    info.txt              unites, tolerances, decomptes, erreurs

Conventions :
    - les polylignes et les segments sont exportes exactement ;
    - les autres courbes sont discretisees a la tolerance du document ;
    - une face Rhino triangulaire verifie C == D, un quadrilatere ABCD ;
    - une courbe fermee est toujours refermee sur son premier point.

Aucune ecriture dans le document : uniquement des lectures de geometrie.
"""

import Rhino
import rhinoscriptsyntax as rs
import scriptcontext as sc
import os
import math
import traceback

G = Rhino.Geometry

ANGLE_MAX_DEGRES = 5.0
FICHIERS_CSV = (
    "points_intrados.csv",
    "contour_exterieur.csv",
    "trous.csv",
    "courbes_guides.csv",
    "objets_rhino.csv",
)


def fmt(x):
    return "%.9f" % x


def valid_point(p):
    if p is None:
        return False
    return (
        not math.isnan(p.X)
        and not math.isnan(p.Y)
        and not math.isnan(p.Z)
        and not math.isinf(p.X)
        and not math.isinf(p.Y)
        and not math.isinf(p.Z)
    )


def write_row(f, values):
    f.write(";".join([str(v) for v in values]) + "\n")


def tolerance_discretisation():
    tol = sc.doc.ModelAbsoluteTolerance
    if tol is None or tol <= 0:
        tol = 0.001
    return tol


def seuil_fermeture():
    return max(tolerance_discretisation(), 1e-9)


def get_points(ids):
    points = []
    invalides = 0
    for oid in ids:
        geo = rs.coercegeometry(oid)
        if isinstance(geo, G.Point):
            if valid_point(geo.Location):
                points.append(geo.Location)
            else:
                invalides += 1
        elif isinstance(geo, G.PointCloud):
            for item in geo:
                point = getattr(item, "Location", item)
                if valid_point(point):
                    points.append(point)
                else:
                    invalides += 1
    return points, invalides


def points_polyline(poly):
    """Polyline expose Count et [i] ; PolylineCurve expose PointCount et Point(i)."""
    if poly is None:
        return None
    if hasattr(poly, "Count"):
        return [poly[i] for i in range(poly.Count)]
    return [poly.Point(i) for i in range(poly.PointCount)]


def curve_points(oid):
    c = rs.coercecurve(oid)
    if c is None:
        raise Exception("Courbe introuvable")
    closed = c.IsClosed
    if isinstance(c, G.PolylineCurve):
        return [c.Point(i) for i in range(c.PointCount)], closed, True
    if isinstance(c, G.LineCurve):
        return [c.PointAtStart, c.PointAtEnd], closed, True
    succes, polyline = c.TryGetPolyline()
    if succes:
        return points_polyline(polyline), closed, True
    tol = tolerance_discretisation()
    poly = c.ToPolyline(tol, math.radians(ANGLE_MAX_DEGRES), 0.0, 0.0)
    if poly is None:
        raise Exception("Impossible de discretiser la courbe")
    return points_polyline(poly), closed, False


def export_points(path, points):
    f = open(path, "w")
    try:
        write_row(f, ["X", "Y", "Z"])
        for p in points:
            if not valid_point(p):
                raise Exception("Coordonnee invalide dans le nuage")
            write_row(f, [fmt(p.X), fmt(p.Y), fmt(p.Z)])
    finally:
        f.close()


def export_curves(path, ids, kind):
    nombre = 0
    non_lineaires = 0
    erreurs = []
    f = open(path, "w")
    try:
        write_row(f, ["type", "courbe", "ferme", "lineaire", "idx", "X", "Y", "Z"])
        for k, oid in enumerate(ids):
            try:
                pts, closed, linear = curve_points(oid)
                if len(pts) < 2:
                    raise Exception("courbe a moins de deux points")
                for p in pts:
                    if not valid_point(p):
                        raise Exception("coordonnee invalide")
                pts = list(pts)
                if closed:
                    if pts[0].DistanceTo(pts[-1]) > seuil_fermeture():
                        pts.append(pts[0])
                for i, p in enumerate(pts):
                    write_row(
                        f,
                        [kind, k, int(closed), int(linear), i, fmt(p.X), fmt(p.Y), fmt(p.Z)],
                    )
                nombre += 1
                if not linear:
                    non_lineaires += 1
            except Exception as e:
                erreurs.append("%s %d : %s" % (kind, k, str(e)))
    finally:
        f.close()
    return nombre, non_lineaires, erreurs


def export_meshes(folder, ids):
    if not ids:
        return [], 0, []
    chemin_sommets = os.path.join(folder, "mesh_sommets.csv")
    chemin_faces = os.path.join(folder, "mesh_faces.csv")
    fv = open(chemin_sommets, "w")
    ff = open(chemin_faces, "w")
    lignes = []
    erreurs = []
    try:
        write_row(fv, ["maillage", "idx", "X", "Y", "Z"])
        write_row(ff, ["maillage", "A", "B", "C", "D"])
        for k, oid in enumerate(ids):
            try:
                mesh = rs.coercemesh(oid)
                if mesh is None:
                    raise Exception("maillage illisible")
                for i in range(mesh.Vertices.Count):
                    p = mesh.Vertices.Point3dAt(i)
                    if not valid_point(p):
                        raise Exception("sommet invalide")
                    write_row(fv, [k, i, fmt(p.X), fmt(p.Y), fmt(p.Z)])
                triangles = 0
                quadrilateres = 0
                for i in range(mesh.Faces.Count):
                    face = mesh.Faces[i]
                    if face.IsTriangle:
                        triangles += 1
                    else:
                        quadrilateres += 1
                    write_row(ff, [k, face.A, face.B, face.C, face.D])
                lignes.append(
                    "Maillage %d : %d sommets, %d triangles, %d quadrilateres"
                    % (k, mesh.Vertices.Count, triangles, quadrilateres)
                )
            except Exception as e:
                erreurs.append("maillage %d : %s" % (k, str(e)))
    finally:
        fv.close()
        ff.close()
    return lignes, len(ids), erreurs


def export_objets(path, groupes):
    nombre = 0
    f = open(path, "w")
    try:
        write_row(f, ["type", "index", "guid", "nom", "calque"])
        for kind, ids in groupes:
            for k, oid in enumerate(ids):
                nom = rs.ObjectName(oid) or ""
                calque = rs.ObjectLayer(oid) or ""
                write_row(
                    f,
                    [
                        kind,
                        k,
                        str(oid),
                        nom.replace(";", ","),
                        calque.replace(";", ","),
                    ],
                )
                nombre += 1
    finally:
        f.close()
    return nombre


def verifier_fichiers(folder):
    lignes = []
    erreurs = 0
    for nom in FICHIERS_CSV:
        chemin = os.path.join(folder, nom)
        if not os.path.isfile(chemin):
            lignes.append("Fichier manquant : %s" % nom)
            erreurs += 1
            continue
        flux = open(chemin, "r")
        try:
            nombre = sum(1 for _ in flux)
        finally:
            flux.close()
        if nombre < 2:
            lignes.append("Fichier vide : %s" % nom)
            erreurs += 1
        else:
            lignes.append("%s : %d lignes" % (nom, nombre))
    return lignes, erreurs


def exporter(folder, point_ids, outer_id, hole_ids, guide_ids, mesh_ids):
    """Ecrit les CSV et le rapport dans folder ; renvoie (info, erreurs)."""

    info = []
    erreurs = []

    pts, points_invalides = get_points(point_ids)
    if points_invalides:
        erreurs.append("%d points invalides ignores" % points_invalides)
    if not pts:
        raise Exception("Aucun point valide dans la selection")
    export_points(os.path.join(folder, "points_intrados.csv"), pts)
    info.append("Points : %d" % len(pts))
    for axis in ["X", "Y", "Z"]:
        valeurs = [getattr(p, axis) for p in pts]
        info.append("%s min/max : %s / %s" % (axis, fmt(min(valeurs)), fmt(max(valeurs))))

    groupes = [
        ("contour_exterieur.csv", [outer_id], "CONTOUR"),
        ("trous.csv", hole_ids, "TROU"),
        ("courbes_guides.csv", guide_ids, "GUIDE"),
    ]
    for nom, ids, kind in groupes:
        n, non_lineaires, problemes = export_curves(os.path.join(folder, nom), ids, kind)
        erreurs.extend(problemes)
        info.append("%s : %d courbes, %d non lineaires" % (kind, n, non_lineaires))

    lignes_maillages, _, problemes_maillages = export_meshes(folder, mesh_ids)
    erreurs.extend(problemes_maillages)
    info.extend(lignes_maillages)

    export_objets(
        os.path.join(folder, "objets_rhino.csv"),
        [
            ("POINT", point_ids),
            ("CONTOUR", [outer_id]),
            ("TROU", hole_ids),
            ("GUIDE", guide_ids),
            ("MESH", mesh_ids),
        ],
    )

    info.insert(
        0,
        "Tolerance discretisation : %s" % fmt(tolerance_discretisation()),
    )
    info.insert(
        0,
        "Tolerance absolue du document : %s" % fmt(sc.doc.ModelAbsoluteTolerance),
    )
    info.insert(0, "Unites du document : %s" % str(sc.doc.ModelUnitSystem))

    lignes_verification, erreurs_fichiers = verifier_fichiers(folder)
    info.extend(lignes_verification)
    if erreurs_fichiers:
        erreurs.append("%d fichiers manquants ou vides" % erreurs_fichiers)
    info.append("Erreurs export : %d" % (len(erreurs) + erreurs_fichiers))
    info.extend(erreurs)

    f = open(os.path.join(folder, "info.txt"), "w")
    try:
        f.write("\n".join(info) + "\n")
    finally:
        f.close()

    return info, list(erreurs)


def main():
    folder = rs.BrowseForFolder(message="Dossier export MIUMIU")
    if not folder:
        print("Export annule : aucun dossier choisi")
        return

    point_ids = rs.GetObjects(
        "Selectionner les points de l'intrados",
        rs.filter.point | rs.filter.pointcloud,
        preselect=True,
    )
    if not point_ids:
        print("Aucun point selectionne : export annule")
        return

    outer_id = rs.GetObject("Selectionner le contour exterieur", rs.filter.curve)
    if not outer_id:
        print("Contour exterieur obligatoire : export annule")
        return

    hole_ids = rs.GetObjects("Selectionner les trous (Entree = aucun)", rs.filter.curve) or []
    guide_ids = rs.GetObjects("Selectionner les guides (Entree = aucun)", rs.filter.curve) or []
    mesh_ids = rs.GetObjects("Selectionner les maillages (Entree = aucun)", rs.filter.mesh) or []

    info, erreurs = exporter(folder, point_ids, outer_id, hole_ids, guide_ids, mesh_ids)

    print("\n".join(info))
    if erreurs:
        print("ATTENTION : export incomplet, voir info.txt")
    print("Export termine : %s" % folder)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERREUR : %s" % str(e))
        print(traceback.format_exc())
