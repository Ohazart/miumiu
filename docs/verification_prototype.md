# Vérification et analyse du prototype de triangulation

## 1. Objet

Le prototype fourni (`proto_original.py`) lit quatre exports Rhino (sommets, contour
extérieur, trous, courbes guides), les projette sur un cylindre de révolution autour
d'un axe parallèle à X, triangule avec une triangulation de Delaunay de SciPy puis
rejette les triangles hors domaine ou trop grands, et écrit un OBJ de diagnostic
accompagné d'un rapport.

La présente note consigne la vérification factuelle du prototype sur les exports
réels, l'analyse de ses défauts et les mesures qui motivent la réécriture
(`src/intrados`).

## 2. Jeux de données examinés

| Export | Points (`points_intrados.csv`) | Guides | Contour | Trous |
|---|---|---|---|---|
| Version initiale | 8107 lignes, 1917 points uniques, 705 triangles dégénérés | 3941 courbes | 73 points | 16 points |
| Version nettoyée | 1908 points uniques | 5905 courbes | 73 points | 16 points |

`info.txt` déclare invariablement :

```
Unites du document : Millimeters
Tolerance absolue du document : 0.001000000
```

## 3. Vérification sur les données réelles

### 3.1 Unités

Les coordonnées s'étendent sur 42,35 m × 17,99 m × 8,26 m et l'altitude varie de
69,96 à 78,22 m. Déclarées en millimètres, ces valeurs décriraient un objet de 42 mm
avec une altitude de 70 mm : incompatible avec un ouvrage. Les valeurs sont donc
métriques alors que l'export annonce des millimètres.

Le prototype ne lit jamais `info.txt` et code en dur l'hypothèse « coordonnées en
mètres » (`MAX_EDGE = 1.20`, commentaire « Coordonnees presumees en metres »). Le
facteur 1000 n'est donc jamais contrôlé : la cohérence des unités repose sur une
supposition non vérifiée.

### 3.2 Fichier de points

`info.txt` déclare 8107 points ; `points_intrados.csv` en contient 8107 lignes mais
seulement 1917 points distincts, avec 705 triplets dégénérés : ce n'est pas un nuage
de points mais une **soupe de triangles** (2702 triplets). Le prototype lit au
contraire `BCH_CAVE_SOMMETS.csv` (1794 points), sans lien avec le décompte déclaré.

Ce fichier contient en outre des points aberrants (X ≈ −10, Y ≈ 47, Z ≈ 151) que le
prototype écarte par une boîte englobante du contour élargie de 2 m. Cette boîte
s'applique aussi à Z : la couronne du contour plafonne à Z = 75,84 m, donc les points
légitimes jusqu'à Z = 78,22 m sont rejetés. Mesure : **72 points valides écartés**
dont des points à Z = 77,84 m.

### 3.3 Contour, trou et guides

- Le contour est un anneau fermé de 72 points distincts, d'aire projetée 477,9 m²,
  valide en projection XY ; son altitude varie de 69,96 à 75,84 m : ce n'est pas un
  anneau plan.
- Le trou est un anneau de 15 points distincts, intérieur au contour, d'aire 4,45 m².
- Les guides de la version initiale comprennent 3935 segments à deux points. Les
  courbes 3939, 3940 et 79 sont respectivement une copie du contour, une copie du
  trou et un cadre rectangulaire à Z = 0 : leur exclusion codée en dur dans
  `EXCLUDED = {79, 3939, 3940}` est donc justifiée, mais fragile (elle ne survit pas
  à une réexportation qui renumérote les courbes).
- Les guides ne sont pas les arêtes du maillage : seuls 2702 des 3936 segments
  coïncident avec une arête de la soupe de faces (13 % avec les sommets soudés).
- Le réseau de guides n'est pas plan : **1177 croisements en X** en projection,
  dont 41 dans la zone du trou. Aucune contrainte croisée ne peut appartenir à une
  triangulation planaire sans être nodée au préalable.

### 3.4 Géométrie de la surface

- Ajustement circulaire de la section (Y, Z) : rayon 5,57 m, écart-type 1,65 m,
  rayon variant de 0,21 à 10,0 m. **La surface n'est pas un cylindre de révolution**.
- 91 points descendent sous Z = 70 m, valeur utilisée comme centre de l'`arctan2` :
  l'angle change de signe et la paramétrisation se replie.
- Des points distincts se projettent au même endroit : jusqu'à 1,48 m d'écart
  vertical pour une même abscisse (parois quasi verticales, raideur 3D/UV jusqu'à 15).

### 3.5 Exécution

```
$ python proto_original.py
ECHEC : contour UV invalide. Une parametrisation en panneaux est necessaire.
```

Le prototype s'arrête sur les deux exports. Le diagnostic est correct dans son
principe ; il est atteint pour de mauvaises raisons (repli de l'angle et non absence
de carte) et le code sort avec le code 0, donc un échec n'est pas détectable par un
appelant.

## 4. Défauts du code et conséquences

| # | Défaut | Conséquence |
|---|---|---|
| 1 | `info.txt` ignoré, unités supposées | facteur 1000 non contrôlé |
| 2 | mauvais fichier de points, bbox 3D ±2 m | 72 points valides perdus, 1794 au lieu de 1908 |
| 3 | exclusions codées en dur `{79, 3939, 3940}` | rupture à la première réexportation |
| 4 | fusion par `np.round(..., 5)` | tolérance 10 µm alors que le document déclare 1 mm ; sommets quasi confondus conservés |
| 5 | `unwrap` par `arctan2(Z-70, Y-y0)` | repli dès que Z < 70 ou que la section n'est pas circulaire ; hypothèse jamais testée |
| 6 | `Delaunay(..., 'QJ')` systématique | qhull jiggle les sommets : les triangles ne correspondent plus aux positions réelles |
| 7 | Delaunay + rejet par `prepared.covers` | trous de maillage le long des frontières concaves, non-conformité par construction |
| 8 | arêtes contraintes non découpées | les guides atteignent 5,72 m pour `MAX_EDGE = 1,20` : **aucune triangulation par rejet ne peut les conserver** |
| 9 | croisements de guides non traités | 1177 contraintes incompatibles, jamais signalées comme telles |
| 10 | `MIN_EDGE`/`MAX_EDGE` en rejet | aucun raffinement : les critères de taille sont des filtres, pas des objectifs |
| 11 | aucun contrôle topologique | pas de vérification de variété, d'orientation, d'Euler ni d'aire |
| 12 | `return` au lieu d'exception | code de sortie 0 en cas d'échec |
| 13 | aucun test | aucune régression possible à mesurer |

## 5. Ce que le prototype avait juste

- Traiter les guides comme des contraintes prioritaires sur les points source.
- Exiger un rapport explicite plutôt qu'un silence.
- Annoncer qu'un découpage en panneaux peut être nécessaire : c'est effectivement la
  conclusion à laquelle conduit la mesure (paragraphe 3.4).

## 6. Conclusion

Sur ces exports, une paramétrisation plane globale et une triangulation conforme aux
contraintes ne peuvent pas coexister avec le critère de longueur d'arête : les parois
quasi verticales (raideur 3D/UV ≈ 10, jusqu'à 15) écrasent la surface dans la carte.
Le remplacement (`src/intrados`) implémente les étapes manquantes (contrôle des
unités, choix explicite de carte, nodage des croisements, découpage des contraintes,
triangulation contrainte de Shewchuk, contrôles de conformité) et **localise** la
non-conformité résiduelle sur les parois verticales au lieu de l'annoncer globalement.
