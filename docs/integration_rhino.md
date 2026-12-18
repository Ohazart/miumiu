# Intégration Rhino 6 → MIUMIU → Rhino 6

Rhino 6 reste l'interface de travail ; la triangulation est exécutée par le moteur
Python 3 dans un environnement virtuel séparé. Aucune géométrie existante n'est
modifiée.

## 1. Composants

| Composant | Environnement | Rôle |
|---|---|---|
| `rhino/miumiu_command.py` | Rhino 6 / IronPython 2.7 | sélection, export, lancement, contrôle, import |
| `rhino/export_intrados_rhino6.py` | Rhino 6 / IronPython 2.7 | écriture des CSV (appelée par la commande) |
| `intrados` (`python -m intrados`) | Python 3 | triangulation contrainte et rapports |
| `intrados-verification` | Python 3 | vérification indépendante d'un maillage déjà écrit |

## 2. Installation

```powershell
py -3 -m venv C:\MIUMIU\.venv
C:\MIUMIU\.venv\Scripts\python -m pip install -e "C:\MIUMIU"
C:\MIUMIU\.venv\Scripts\python -m intrados --help
```

L'exécutable du moteur est choisi dans cet ordre : argument `python_exe`, variable
d'environnement `MIUMIU_PYTHON`, puis `C:\MIUMIU\.venv\Scripts\python.exe` par défaut.
La commande s'arrête avec un message explicite si l'exécutable est introuvable. Un
appel direct à `C:\MIUMIU\.venv\Scripts\intrados.exe` avec les mêmes options est
équivalent.

`python -m intrados` fonctionne parce que le paquet expose `intrados/__main__.py` ;
l'appel de l'exécutable `intrados.exe` de l'environnement virtuel est équivalent.

## 3. Utilisation dans Rhino 6

1. ouvrir le modèle ;
2. exécuter `miumiu_command.py` depuis l'éditeur Python de Rhino (`EditPythonScript`) ;
3. choisir le dossier de travail ;
4. sélectionner successivement les points XYZ, le contour extérieur, les trous, les
   courbes guides, puis éventuellement le maillage existant ;
5. attendre la fin du calcul.

Chaque exécution crée un sous-dossier horodaté, sans écraser le précédent :

```
<dossier de travail>\executions\<AAAAMMJJ-HHMMSS>\
    export\        points_intrados.csv, contour_exterieur.csv, trous.csv,
                   courbes_guides.csv, objets_rhino.csv, info.txt
    sortie\        intrados_maillage.obj, rapport_triangulation.{txt,json},
                   contraintes_retenues.csv, verification_triangulation.txt
    journal\       moteur.log (ligne de commande, code de sortie, sorties standard)
```

## 4. Paramètres par défaut

| Paramètre | Valeur | Option transmise |
|---|---|---|
| Mode | strict | `--mode strict` |
| Longueur maximale recherchée | 1,20 m | `--longueur-max 1.2` |
| Longueur minimale indicative | 0,20 m | `--longueur-min 0.2` |
| Tolérance | 0,001 m | `--tolerance 0.001` |
| Création de sommets | interdite | imposé par `--mode strict` |
| Déplacement de points | interdit | imposé par `--mode strict` |
| Respect des CRV | obligatoire | imposé par `--mode strict` |
| Vérification indépendante | activée | `--verifier` |
| Unité | déclarée par l'export | `--unite auto` |

Les valeurs sont exprimées en mètres, indépendamment de l'unité du document Rhino.

## 5. Contrat d'échange `miumiu.strict.v1`

Le contrat est le rapport `sortie/rapport_triangulation.json`. Les valeurs sont
mesurées par le moteur, jamais déclarées :

```json
{
  "schema_version": "miumiu.strict.v1",
  "status": "CONFORME",
  "mode": "strict",
  "units": "m",
  "tolerance_m": 0.001,
  "input":    {"point_count": 0, "guide_count": 0, "outer_count": 1, "hole_count": 0},
  "mesh":     {"vertex_count": 0, "triangle_count": 0, "new_vertices": 0,
               "moved_vertices": 0, "unused_input_points": 0, "degenerate_faces": 0,
               "nonmanifold_edges": 0, "self_intersections": 0,
               "triangles_outside_domain": 0, "triangles_inside_holes": 0,
               "max_edge_length_m": 0.0},
  "constraints": {"required_edges": 0, "covered_edges": 0, "missing_edges": 0,
                  "point_curve_connections_expected": 0,
                  "point_curve_connections_preserved": 0},
  "diagnostics": [{"code": "...", "severity": "ERROR", "message": "...",
                   "point_ids": [], "curve_ids": []}],
  "detail": {"verdict": "...", "maillage": {}, "controles": {}, "chemins": {}}
}
```

## 6. Contrôle indépendant des connexions

Deux tables permettent à Rhino de refaire le contrôle sans croire le rapport :

| Fichier | Contenu |
|---|---|
| `points_identifiants.csv` | `point_id;X;Y;Z;type;origine`, dans l'ordre des sommets de l'OBJ |
| `contraintes_aretes.csv` | `curve_id;point_a;point_b;type`, arêtes obligatoires dans cet espace d'identifiants |

La commande vérifie alors, à partir des fichiers seuls :

1. `len(points_identifiants) == nombre de sommets OBJ`, coordonnées égales à la
   tolérance près (convention : mètres partout) ;
2. `E_C ⊆ E_M` : chaque arête de `contraintes_aretes.csv` existe dans l'OBJ ;
   une arête manquante donne `CONTRAINTE_ABSENTE` avec les `curve_ids` concernés.

## 7. Décision d'import

Un seul contrôle bloquant suffit à ne rien créer dans le document.

| Contrôle | Source | Bloquant |
|---|---|---|
| code de sortie du moteur dans {0, 1} | processus | oui |
| `schema_version` = `miumiu.strict.v1` et champs obligatoires présents | JSON | oui |
| `status` différent de `REFUSE` | JSON | oui |
| `mode` = `strict` | JSON | oui |
| `new_vertices`, `unused_input_points`, `degenerate_faces`, `nonmanifold_edges`, `self_intersections`, `triangles_outside_domain`, `triangles_inside_holes`, `missing_edges` à 0 | JSON | oui |
| `covered_edges == required_edges` | JSON | oui |
| `point_curve_connections_preserved == expected` | JSON | oui |
| OBJ présent, non vide, uniquement triangulaire | lecture de l'OBJ | oui |
| `E_C ⊆ E_M` et table d'identifiants cohérente | fichiers | oui |
| vérification indépendante différente de `REFUSE` | `verification_triangulation.txt` | oui |
| `max_edge_length_m` supérieur à la longueur recherchée | JSON | non, confirmation |
| `moved_vertices` non nul (points soudés sous la tolérance) | JSON | non, confirmation |
| vérification indépendante en `AVERTISSEMENT` | fichier de vérification | non, confirmation |

| `status` | Contrôles | Décision |
|---|---|---|
| `CONFORME` | aucun bloquant, aucune remarque | import sur `MIUMIU_MAILLAGE_CONFORME` |
| `AVERTISSEMENT` | aucun bloquant | confirmation, puis `MIUMIU_MAILLAGE_A_VERIFIER` |
| `REFUSE` | — | aucun objet créé, motifs affichés |

L'import utilise le lecteur OBJ de Rhino (`_-Import`) puis range les objets créés sur
le calque de destination ; le nombre d'objets créés et le nombre effectivement
reconnus comme maillages sont comparés. Un import partiel est signalé.

Un `moved_vertices` non nul signale des points du relevé soudés à un autre point situé
à moins d'un millimètre : ce n'est pas un déplacement, mais la fusion déclarée de
points confondus (`SOMMETS_FUSIONNES`), d'où une confirmation et non un refus.

## 8. Ce que la commande ne fait pas

- elle ne modifie ni les points, ni les CRV, ni le maillage d'origine ;
- elle ne remplace pas la validation d'un ingénieur structure ;
- elle n'atteste pas la conformité géométrique du maillage au-delà des contrôles
  listés : le verdict `AVERTISSEMENT` reste un état à instruire.

## 9. Vérifications à faire avant toute exploitation en calcul

1. comparer le maillage importé aux points et CRV d'origine ;
2. lire `verification_triangulation.txt` et vérifier `points_source_manquants`,
   `sommets_non_justifies`, `contraintes_non_couvertes`, `ecart_maximal_contraintes` ;
3. traiter les `ARETES_TROP_LONGUES` localisées par `ZONE_PAROI_VERTICALE` (découpage
   en panneaux nécessaire) ;
4. faire valider le maillage par un ingénieur structure compétent.
