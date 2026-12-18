# Contrat d'export Rhino 6 et traitement des anomalies

## 1. Fichiers attendus par `src/intrados`

| Fichier | Colonnes | Obligatoire |
|---|---|---|
| `points_intrados.csv` | `X;Y;Z` | oui |
| `contour_exterieur.csv` | `type;courbe;ferme;lineaire;idx;X;Y;Z` | oui |
| `trous.csv` | idem | oui (peut être vide) |
| `courbes_guides.csv` | idem | oui (peut être vide) |
| `mesh_sommets.csv` | `maillage;idx;X;Y;Z` | non |
| `mesh_faces.csv` | `maillage;A;B;C;D` (+ `type_face` facultative) | non |
| `objets_rhino.csv` | `type;index;guid;nom;calque` | non |
| `info.txt` | lignes `clé : valeur` | non |

Conventions lues par le pipeline :

- une face est triangulaire lorsque `C == D` (convention RhinoCommon), sinon
  quadrilatère `ABCD` décomposé en `ABC` + `ACD` ; si la colonne `type_face` existe,
  elle est prioritaire ;
- une courbe est fermée lorsque `ferme = 1`, discrétisée lorsque `lineaire = 0` ;
- `info.txt` accepte `Maillage N : S sommets, T triangles, Q quadrilateres` comme
  l'ancienne forme `Maillage N : S sommets, F faces` ; le décompte de points et
  l'unité déclarés sont contrôlés.

## 2. Traitement des anomalies signalées

| # | Anomalie | Traitement livré |
|---|---|---|
| 1 | Courbes non linéaires exportées par leurs extrémités | `curve_points` conserve les polylignes et les segments exactement, et discrétise le reste à la tolérance du document ; la colonne `lineaire` distingue les deux cas, comptée par le pipeline (`COURBES_DISCRETISEES`) |
| 2 | Coordonnées invalides non contrôlées | `valid_point` filtre NaN et infinis partout (points, nuage, sommets de maillage, courbes) ; les rejets sont comptés dans `Erreurs export` |
| 3 | Quadrilatères non identifiés | convention `C == D` documentée et vérifiée, colonne `type_face` acceptée en entrée, décompte triangles/quadrilatères écrit dans `info.txt` |
| 4 | Identifiants Rhino absents | `objets_rhino.csv` écrit pour tous les objets sélectionnés, index → GUID, nom, calque |
| 5 | Fermeture des courbes non vérifiée | `ferme` est exporté, et une courbe fermée est toujours refermée sur son premier point (`seuil_fermeture`), y compris après discrétisation |
| 6 | Unités non converties | `Unites du document` écrit ; le pipeline refuse une unité incohérente (`UNITES_INCOHERENTES`) ou trace une unité imposée (`UNITES_FORCEES`) |
| 7 | Fichiers produits non contrôlés | `verifier_fichiers` vérifie existence et nombre de lignes de chaque CSV avant d'écrire `info.txt`, et compte les erreurs |
| 8 | Sélections vides peu robustes | sortie explicite avec message, sans exception ; une courbe ou un maillage en erreur n'interrompt plus l'export (erreur comptée et listée) |

## 3. Défauts des versions proposées, établis par l'exécution

Ces défauts ont été constatés en exécutant le script fourni avec des modules Rhino
simulés (`tests/test_export_rhino.py`) :

| Défaut | Preuve | Correction |
|---|---|---|
| `if name == "main":` au lieu de `if __name__ == "__main__":` | `NameError: name 'name' is not defined` à l'exécution, le script ne démarre jamais | garde corrigé |
| `poly.PointCount` sur un objet retourné par `Curve.ToPolyline` | `AttributeError` : `ToPolyline` retourne un `Polyline` qui expose `Count` et `[i]`, pas `PointCount`/`Point(i)` | `points_polyline` accepte les deux formes |
| `item.Location` sur l'énumération d'un `PointCloud` | l'énumérateur de `PointCloud` produit des `Point3d`, pas des `Point` | `getattr(item, "Location", item)` |
| `info.txt` vérifié avant d'être écrit | `Fichier manquant : info.txt` alors que l'export est complet | seuls les CSV sont vérifiés avant, `info.txt` est écrit ensuite |
| Ligne d'encodage `# -- coding: utf-8 --` | déclaration invalide : un caractère accentué ferait échouer IronPython 2.7 | `# -*- coding: utf-8 -*-` |
| Accentuation des commentaires | IronPython 2.7 lit le source en ASCII si la déclaration est absente ou invalide | source sans accent |
| Abandon de l'export à la première courbe en erreur | une courbe non discrétisable faisait perdre tout l'export | erreur comptée, export poursuivi |
| `objets_rhino.csv` absent de la seconde version | régression de traçabilité | réintégré |

## 4. Points d'API à vérifier dans votre installation

Ces points ne peuvent pas être validés hors de Rhino 6 :

- `Curve.ToPolyline(tolerance, angleToleranceRadians, minimumLength, maximumLength)` :
  signature à quatre arguments, retour `Polyline` ; `maximumLength = 0` signifie
  « pas de maximum » ;
- `Curve.TryGetPolyline()` : paramètre de sortie, en IronPython
  `succes, polyline = c.TryGetPolyline()` ;
- `PointCloud` : énumération de `Point3d` ;
- `Mesh.Faces[i]`, `MeshFace.IsTriangle`, `MeshFace.IsQuad`, `Mesh.Vertices.Point3dAt` ;
- `str(sc.doc.ModelUnitSystem)` : doit produire `Millimeters` en configuration
  millimétrique ; c'est cette chaîne qui déclenche le contrôle d'unités.

## 5. Ce que couvre le test automatisé

`tests/test_export_rhino.py` remplace les modules `Rhino`, `rhinoscriptsyntax` et
`scriptcontext` par des simulacres, exécute `main()` sur une voûte synthétique
(polyligne fermée, arc discrétisé, trou, guides, maillage quadrangulaire), puis :

1. vérifie la présence et le contenu des huit fichiers ;
2. relit l'export avec `lire_jeu` : 117 sommets, 95 quadrilatères, 1 guide
   discrétisé, 8 GUID ;
3. contrôle `info.txt` : unité, tolérance de discrétisation, décompte de points,
   décompte de maillage, `Erreurs export : 0` ;
4. exécute le pipeline complet et exige un maillage conforme, sans triangle dans le
   trou, avec les diagnostics `MAILLAGE_REFERENCE`, `REFERENCE_COHERENTE`,
   `COURBES_DISCRETISEES` et `TRAABILITE`.

Ce test valide le **contrat** d'échange, pas l'exécution dans Rhino.

## 6. Reste à valider dans Rhino 6

1. exécuter le script sur une copie du modèle avec un contour fermé, un arc et
   quelques points, puis comparer les coordonnées aux objets Rhino ;
2. vérifier que les courbes fermées restent fermées après discrétisation ;
3. contrôler les unités et tolérances de `info.txt` sur le document réel ;
4. comparer le maillage de référence exporté aux aires calculées par Rhino ;
5. relancer l'export complet de l'intrados et rejouer `intrados --dossier ... --unite m`.

Aucun calcul structurel ne doit s'appuyer sur le maillage produit avant validation
géométrique et revue par un ingénieur structure.
