# -*- coding: utf-8 -*-
"""
MIUMIU - commande Rhino 6 : export, calcul externe, import controle.

Rhino 6 / IronPython 2.7.

Deroulement :
1. selection des points, du contour, des trous, des guides et du maillage ;
2. export des CSV dans un sous-dossier horodate ;
3. execution du moteur Python 3 hors de Rhino (System.Diagnostics.Process) ;
4. lecture du rapport JSON et de la verification independante ;
5. import du maillage OBJ sur un calque dedie, uniquement si les controles passent.

Aucune geometrie existante n'est modifiee.
"""

import datetime
import json
import os
import sys
import traceback

import rhinoscriptsyntax as rs

_ICI = os.getcwd()
try:
    _ICI = os.path.dirname(os.path.abspath(__file__))
except NameError:
    pass
if _ICI not in sys.path:
    sys.path.insert(0, _ICI)

import export_intrados_rhino6 as exportateur

CALQUE_CONFORME = "MIUMIU_MAILLAGE_CONFORME"
CALQUE_A_VERIFIER = "MIUMIU_MAILLAGE_A_VERIFIER"
PYTHON_PAR_DEFAUT = r"C:\MIUMIU\.venv\Scripts\python.exe"
NOM_RESUME = "rapport_triangulation.json"
NOM_MAILLAGE = "intrados_maillage.obj"
NOM_RAPPORT = "rapport_triangulation.txt"
NOM_VERIFICATION = "verification_triangulation.txt"
NOM_IDENTIFIANTS = "points_identifiants.csv"
NOM_ARETES = "contraintes_aretes.csv"
MODULE = "intrados"

OPTIONS_PAR_DEFAUT = [
    "--mode", "strict",
    "--unite", "auto",
    "--longueur-max", "1.2",
    "--longueur-min", "0.2",
    "--tolerance", "0.001",
    "--verifier",
]

VERDICTS_PAR_CODE = {0: "CONFORME", 1: "AVERTISSEMENT", 2: "REFUSE", 3: "ENTREE_INVALIDE"}

SCHEMA_ATTENDU = "miumiu.strict.v1"

CHAMPS_OBLIGATOIRES = [
    ("input", "point_count"),
    ("input", "guide_count"),
    ("input", "outer_count"),
    ("input", "hole_count"),
    ("mesh", "vertex_count"),
    ("mesh", "triangle_count"),
    ("mesh", "new_vertices"),
    ("mesh", "moved_vertices"),
    ("mesh", "unused_input_points"),
    ("mesh", "degenerate_faces"),
    ("mesh", "nonmanifold_edges"),
    ("mesh", "self_intersections"),
    ("mesh", "triangles_outside_domain"),
    ("mesh", "triangles_inside_holes"),
    ("mesh", "max_edge_length_m"),
    ("constraints", "required_edges"),
    ("constraints", "covered_edges"),
    ("constraints", "missing_edges"),
    ("constraints", "point_curve_connections_expected"),
    ("constraints", "point_curve_connections_preserved"),
]

EXIGENCES_NULLES = [
    ("mesh", "new_vertices"),
    ("mesh", "unused_input_points"),
    ("mesh", "degenerate_faces"),
    ("mesh", "nonmanifold_edges"),
    ("mesh", "self_intersections"),
    ("mesh", "triangles_outside_domain"),
    ("mesh", "triangles_inside_holes"),
    ("constraints", "missing_edges"),
]


def horodatage():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def dossier_execution(racine):
    dossier = os.path.join(racine, "executions", horodatage())
    for nom in ("export", "sortie", "journal"):
        chemin = os.path.join(dossier, nom)
        if not os.path.isdir(chemin):
            os.makedirs(chemin)
    return dossier


def python_du_moteur(exe=None):
    chemin = exe or os.environ.get("MIUMIU_PYTHON") or PYTHON_PAR_DEFAUT
    if not os.path.isfile(chemin):
        raise Exception(
            "Executable Python du moteur introuvable : %s "
            "(definir MIUMIU_PYTHON ou le parametre python_exe)" % chemin
        )
    return chemin


def citer(chemin):
    chemin = os.path.abspath(chemin)
    if '"' in chemin:
        raise Exception("Chemin contenant un guillemet : %s" % chemin)
    return '"%s"' % chemin


def construire_arguments(dossier_export, dossier_sortie, options=None):
    morceaux = ["-m", MODULE]
    morceaux.extend(["--dossier", citer(dossier_export)])
    morceaux.extend(["--sortie", citer(dossier_sortie)])
    morceaux.extend(list(options if options is not None else OPTIONS_PAR_DEFAUT))
    return " ".join(morceaux)


def executer_moteur(python_exe, arguments):
    """Lance le moteur hors de Rhino et renvoie (code, sortie, erreurs)."""

    from System.Diagnostics import Process, ProcessStartInfo

    demarrage = ProcessStartInfo()
    demarrage.FileName = python_exe
    demarrage.Arguments = arguments
    demarrage.UseShellExecute = False
    demarrage.CreateNoWindow = True
    demarrage.RedirectStandardOutput = True
    demarrage.RedirectStandardError = True

    processus = Process.Start(demarrage)
    sortie = processus.StandardOutput.ReadToEnd()
    erreurs = processus.StandardError.ReadToEnd()
    processus.WaitForExit()
    return processus.ExitCode, sortie, erreurs


def lire_obj_complet(chemin):
    """Sommets et faces triangulaires de l'OBJ, indices ramenes a zero."""

    sommets = []
    faces = []
    flux = open(chemin, "r")
    try:
        for ligne in flux:
            morceaux = ligne.split()
            if not morceaux:
                continue
            if morceaux[0] == "v" and len(morceaux) >= 4:
                sommets.append(
                    (float(morceaux[1]), float(morceaux[2]), float(morceaux[3]))
                )
            elif morceaux[0] == "f" and len(morceaux) == 4:
                faces.append(
                    tuple(int(jeton.split("/")[0]) - 1 for jeton in morceaux[1:])
                )
    finally:
        flux.close()
    return sommets, faces


def lire_identifiants(chemin):
    lignes = []
    flux = open(chemin, "r")
    try:
        next(flux, None)
        for ligne in flux:
            morceaux = ligne.strip().replace(",", ".").split(";")
            if len(morceaux) < 4:
                continue
            lignes.append(
                (
                    int(morceaux[0]),
                    (float(morceaux[1]), float(morceaux[2]), float(morceaux[3])),
                )
            )
    finally:
        flux.close()
    return lignes


def lire_aretes_contraintes(chemin):
    lignes = []
    flux = open(chemin, "r")
    try:
        next(flux, None)
        for ligne in flux:
            morceaux = ligne.strip().split(";")
            if len(morceaux) < 3:
                continue
            lignes.append((int(morceaux[0]), int(morceaux[1]), int(morceaux[2])))
    finally:
        flux.close()
    return lignes


def controler_aretes_obligatoires(dossier_sortie, tolerance=0.001):
    """Refait le controle E_C inclus dans E_M a partir des fichiers, sans le rapport."""

    bloquants = []
    mesures = {}
    chemin_obj = os.path.join(dossier_sortie, NOM_MAILLAGE)
    chemin_identifiants = os.path.join(dossier_sortie, NOM_IDENTIFIANTS)
    chemin_aretes = os.path.join(dossier_sortie, NOM_ARETES)
    for chemin in (chemin_identifiants, chemin_aretes):
        if not os.path.isfile(chemin):
            bloquants.append("table d'identifiants absente : %s" % os.path.basename(chemin))
    if bloquants:
        return bloquants, mesures

    sommets, faces = lire_obj_complet(chemin_obj)
    identifiants = lire_identifiants(chemin_identifiants)
    aretes = lire_aretes_contraintes(chemin_aretes)
    mesures["identifiants"] = len(identifiants)
    mesures["sommets_obj"] = len(sommets)
    mesures["aretes_obligatoires"] = len(aretes)

    if len(identifiants) != len(sommets):
        bloquants.append(
            "identifiants : %d entrees pour %d sommets OBJ" % (len(identifiants), len(sommets))
        )
    else:
        ecart = 0.0
        for (_, reference), sommet in zip(identifiants, sommets):
            for a, b in zip(reference, sommet):
                ecart = max(ecart, abs(a - b))
        mesures["ecart_maximal_identifiants"] = ecart
        if ecart > tolerance:
            bloquants.append(
                "coordonnees des identifiants different de l'OBJ : %.6f m" % ecart
            )

    edges = set()
    for a, b, c in faces:
        edges.add((min(a, b), max(a, b)))
        edges.add((min(b, c), max(b, c)))
        edges.add((min(a, c), max(a, c)))
    manquantes = [
        (courbe, a, b)
        for courbe, a, b in aretes
        if (min(a, b), max(a, b)) not in edges
    ]
    mesures["aretes_obligatoires_absentes"] = len(manquantes)
    if manquantes:
        courbes = sorted(set(courbe for courbe, _, _ in manquantes))
        mesures["courbes_concernees"] = courbes[:20]
        bloquants.append(
            "CONTRAINTE_ABSENTE : %d aretes obligatoires hors du maillage (courbes %s)"
            % (len(manquantes), courbes[:10])
        )
    return bloquants, mesures


def lire_conformite(dossier_sortie):
    """Le contrat miumiu.strict.v1 est le rapport de triangulation lui-meme."""

    chemin = os.path.join(dossier_sortie, NOM_RESUME)
    if not os.path.isfile(chemin):
        return None
    flux = open(chemin, "r")
    try:
        return json.load(flux)
    finally:
        flux.close()


def inspecter_obj(chemin):
    """Compte sommets et faces de l'OBJ sans le charger dans Rhino."""

    bilan = {"sommets": 0, "faces": 0, "non_triangulaires": 0}
    if not os.path.isfile(chemin):
        return bilan
    flux = open(chemin, "r")
    try:
        for ligne in flux:
            morceaux = ligne.split()
            if not morceaux:
                continue
            if morceaux[0] == "v":
                bilan["sommets"] += 1
            elif morceaux[0] == "f":
                bilan["faces"] += 1
                if len(morceaux) != 4:
                    bilan["non_triangulaires"] += 1
    finally:
        flux.close()
    return bilan


def verdict_verification(chemin):
    """Extrait le verdict du rapport de verification independante."""

    if not chemin or not os.path.isfile(chemin):
        return None
    flux = open(chemin, "r")
    try:
        lignes = [ligne.strip() for ligne in flux if ligne.strip()]
    finally:
        flux.close()
    if not lignes:
        return None
    dernier = lignes[-1]
    for verdict in ("CONFORME", "AVERTISSEMENT", "REFUSE"):
        if dernier == verdict:
            return verdict
    return None


def controler_conformite(conformite, code, chemin_obj, chemin_verification=None, longueur_max=1.2):
    """Controles bloquants et remarques avant de creer un objet dans Rhino."""

    bloquants = []
    remarques = []
    contenu = inspecter_obj(chemin_obj)

    if code not in (0, 1):
        bloquants.append("code de sortie du moteur : %s" % code)
    if not conformite:
        bloquants.append("rapport de conformite absent ou illisible")
    else:
        if conformite.get("schema_version") != SCHEMA_ATTENDU:
            bloquants.append(
                "schema de conformite inattendu : %s" % conformite.get("schema_version")
            )
        manquants = [
            "%s.%s" % (bloc, champ)
            for bloc, champ in CHAMPS_OBLIGATOIRES
            if not isinstance(conformite.get(bloc), dict) or champ not in conformite.get(bloc, {})
        ]
        if manquants:
            bloquants.append("champs de conformite absents : %s" % ", ".join(manquants))
        else:
            if conformite.get("mode") != "strict":
                bloquants.append("calcul realise hors mode strict")
            if conformite.get("status") == "REFUSE":
                bloquants.append("statut de conformite : REFUSE")
            for bloc, champ in EXIGENCES_NULLES:
                valeur = conformite[bloc][champ]
                if valeur != 0:
                    bloquants.append("%s.%s = %s" % (bloc, champ, valeur))
            contraintes = conformite["constraints"]
            if contraintes["point_curve_connections_preserved"] != contraintes[
                "point_curve_connections_expected"
            ]:
                bloquants.append(
                    "connexions points/courbes : %s / %s"
                    % (
                        contraintes["point_curve_connections_preserved"],
                        contraintes["point_curve_connections_expected"],
                    )
                )
            if contraintes["covered_edges"] != contraintes["required_edges"]:
                bloquants.append(
                    "contraintes couvertes : %s / %s"
                    % (contraintes["covered_edges"], contraintes["required_edges"])
                )
            if conformite["mesh"]["moved_vertices"]:
                remarques.append(
                    "points confondus soudes a moins de la tolerance : %s"
                    % conformite["mesh"]["moved_vertices"]
                )
            if conformite["mesh"]["max_edge_length_m"] > longueur_max:
                remarques.append(
                    "arete maximale %.3f m pour %.2f m recherchees"
                    % (conformite["mesh"]["max_edge_length_m"], longueur_max)
                )

    if contenu["sommets"] <= 0 or contenu["faces"] <= 0:
        bloquants.append("OBJ absent ou vide")
    if contenu["non_triangulaires"]:
        bloquants.append("faces non triangulaires : %d" % contenu["non_triangulaires"])

    verification = verdict_verification(chemin_verification)
    if verification is None:
        remarques.append("verification independante indisponible")
    elif verification == "REFUSE":
        bloquants.append("verification independante : REFUSE")
    elif verification != "CONFORME":
        remarques.append("verification independante : %s" % verification)

    return bloquants, remarques, contenu


def assurer_calque(nom):
    if not rs.IsLayer(nom):
        rs.AddLayer(nom)
    return nom


def importer_maillage(chemin_obj, calque):
    """Importe l'OBJ avec le lecteur de Rhino, puis range les objets sur un calque."""

    if not os.path.isfile(chemin_obj):
        raise Exception("Maillage OBJ introuvable : %s" % chemin_obj)
    assurer_calque(calque)
    avant = set(rs.AllObjects())
    rs.Command('_-Import "%s" _Enter' % os.path.abspath(chemin_obj), False)

    nouveaux = None
    if hasattr(rs, "LastCreatedObjects"):
        try:
            nouveaux = rs.LastCreatedObjects(select=False)
        except Exception:
            nouveaux = None
    if not nouveaux:
        nouveaux = [identifiant for identifiant in rs.AllObjects() if identifiant not in avant]

    for identifiant in nouveaux:
        rs.ObjectLayer(identifiant, calque)
    return list(nouveaux)


def compter_maillages(identifiants):
    if not hasattr(rs, "IsMesh"):
        return len(identifiants)
    return sum(1 for identifiant in identifiants if rs.IsMesh(identifiant))


def demander_confirmation(message):
    if not hasattr(rs, "GetString"):
        return False
    reponse = rs.GetString(message + " (Oui/Non)", "Oui")
    if not reponse:
        return False
    return reponse.strip().lower()[:1] in ("o", "y")


def selectionner():
    points = rs.GetObjects(
        "Selectionner les points de l'intrados",
        rs.filter.point | rs.filter.pointcloud,
        preselect=True,
    )
    if not points:
        print("Aucun point selectionne : commande annulee")
        return None

    contour = rs.GetObject("Selectionner le contour exterieur", rs.filter.curve)
    if not contour:
        print("Contour exterieur obligatoire : commande annulee")
        return None

    return {
        "points": points,
        "contour": contour,
        "trous": rs.GetObjects("Selectionner les trous (Entree = aucun)", rs.filter.curve) or [],
        "guides": rs.GetObjects("Selectionner les guides (Entree = aucun)", rs.filter.curve) or [],
        "maillages": rs.GetObjects("Selectionner les maillages (Entree = aucun)", rs.filter.mesh) or [],
    }


def _ecrire_journal(dossier, code, arguments, sortie, erreurs):
    chemin = os.path.join(dossier, "journal", "moteur.log")
    flux = open(chemin, "w")
    try:
        flux.write("commande : %s\n" % arguments)
        flux.write("code : %s\n\n" % code)
        flux.write("[sortie]\n%s\n" % (sortie or ""))
        flux.write("[erreurs]\n%s\n" % (erreurs or ""))
    finally:
        flux.close()
    return chemin


def _longueur_max(options):
    options = list(options if options is not None else OPTIONS_PAR_DEFAUT)
    if "--longueur-max" in options:
        position = options.index("--longueur-max")
        if position + 1 < len(options):
            try:
                return float(options[position + 1])
            except ValueError:
                return 1.2
    return 1.2


def executer(racine, python_exe=None, options=None, confirmer=None, selections=None):
    """Exporte, calcule, controle et importe ; renvoie le bilan de l'execution."""

    confirmer = confirmer or demander_confirmation
    dossier = dossier_execution(racine)
    dossier_export = os.path.join(dossier, "export")
    dossier_sortie = os.path.join(dossier, "sortie")
    bilan = {
        "dossier": dossier,
        "code": None,
        "verdict": "ANNULE",
        "importe": [],
        "calque": None,
        "rapport": None,
        "verification": None,
        "conformite": None,
        "journal": None,
        "bloquants": [],
        "remarques": [],
        "aretes": {},
        "message": "",
    }

    choix = selections if selections is not None else selectionner()
    if choix is None:
        bilan["message"] = "Selection incomplete : aucune geometrie exportee"
        return bilan

    info, erreurs = exportateur.exporter(
        dossier_export,
        choix["points"],
        choix["contour"],
        choix["trous"],
        choix["guides"],
        choix["maillages"],
    )
    for ligne in info:
        print(ligne)
    if erreurs:
        print("ATTENTION : export incomplet (%d erreurs), voir info.txt" % len(erreurs))

    arguments = construire_arguments(dossier_export, dossier_sortie, options)
    code, sortie, sortie_erreurs = executer_moteur(python_du_moteur(python_exe), arguments)
    bilan["code"] = code
    bilan["journal"] = _ecrire_journal(dossier, code, arguments, sortie, sortie_erreurs)
    if sortie:
        print(sortie)
    if sortie_erreurs:
        print(sortie_erreurs)

    conformite = lire_conformite(dossier_sortie)
    verdict = (conformite or {}).get("status") or VERDICTS_PAR_CODE.get(code, "INCONNU")
    erreurs_moteur = (conformite or {}).get("detail", {}).get("erreurs", [])
    bilan["verdict"] = verdict
    bilan["rapport"] = os.path.join(dossier_sortie, NOM_RAPPORT)
    bilan["conformite"] = os.path.join(dossier_sortie, NOM_RESUME)
    bilan["verification"] = os.path.join(dossier_sortie, NOM_VERIFICATION)

    chemin_obj = os.path.join(dossier_sortie, NOM_MAILLAGE)
    longueur_max = _longueur_max(options)
    bloquants, remarques, contenu = controler_conformite(
        conformite, code, chemin_obj, bilan["verification"], longueur_max
    )
    bloquants_aretes, mesures_aretes = controler_aretes_obligatoires(dossier_sortie)
    bloquants.extend(bloquants_aretes)
    bilan["aretes"] = mesures_aretes
    bilan["bloquants"] = bloquants
    bilan["remarques"] = remarques
    for motif in bloquants:
        print("BLOQUANT : " + motif)
    for motif in remarques:
        print("REMARQUE : " + motif)

    if bloquants:
        bilan["message"] = "Maillage refuse : aucun objet cree dans le document"
        for ligne in erreurs_moteur[:10]:
            print("  " + ligne)
        return bilan

    if verdict == "AVERTISSEMENT" or remarques:
        autorise = confirmer(
            "Maillage retenu mais a verifier (%s). Importer sur le calque %s ?"
            % (", ".join(remarques) or "critere secondaire depasse", CALQUE_A_VERIFIER)
        )
        if not autorise:
            bilan["message"] = "Import refuse par l'utilisateur"
            return bilan
        calque = CALQUE_A_VERIFIER
    else:
        calque = CALQUE_CONFORME

    identifiants = importer_maillage(chemin_obj, calque)
    maillages = compter_maillages(identifiants)
    bilan["importe"] = identifiants
    bilan["calque"] = calque
    if not identifiants:
        bilan["message"] = "Import OBJ sans objet cree : verifier le lecteur OBJ de Rhino"
    elif maillages != len(identifiants):
        bilan["message"] = "Import partiel : %d objets crees, %d maillages" % (
            len(identifiants),
            maillages,
        )
    else:
        bilan["message"] = "Maillage importe sur %s (%d sommets, %d faces)" % (
            calque,
            contenu["sommets"],
            contenu["faces"],
        )
    return bilan


def main():
    racine = rs.BrowseForFolder(message="Dossier de travail MIUMIU")
    if not racine:
        print("MIUMIU annule : aucun dossier choisi")
        return
    bilan = executer(racine)
    print("Verdict : %s" % bilan["verdict"])
    print(bilan["message"])
    print("Dossier : %s" % bilan["dossier"])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERREUR : %s" % str(e))
        print(traceback.format_exc())
