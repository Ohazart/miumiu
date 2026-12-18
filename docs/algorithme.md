# Algorithme de triangulation contrainte

## 1. Chaîne de traitement

```
exports CSV ──► lecture/validation ──► unités ──► choix de carte ──► PSLG ──► CDT ──► contrôles ──► OBJ + rapports
```

Chaque étape peut refuser le calcul avec un diagnostic explicite (code, message,
valeurs mesurées). Un refus est une sortie normale : l'objectif est de ne jamais
produire silencieusement un maillage non conforme.

## 2. Lecture et unités

- Lecture CSV tolérante : séparateur `;`, virgule décimale, BOM UTF-8, colonne `No`
  facultative.
- `info.txt` est analysé (unité déclarée, tolérance absolue, décompte de points).
- La géométrie est convertie en mètres. Si l'unité déclarée conduit à une dimension
  hors de la plage plausible (0,5 à 2000 m), le calcul est refusé
  (`UNITES_INCOHERENTES`) et l'unité doit être imposée par `--unite m` ou `--unite mm`.
  Une unité imposée différente de l'unité déclarée produit un avertissement
  `UNITES_FORCEES`.
- Le décompte de points de `info.txt` est comparé au fichier lu
  (`DECOMPTE_POINTS`) ; une forte proportion de répétitions est signalée
  (`SOUPE_DE_FACES`).

## 3. Choix de la carte de paramétrisation

Candidats : `plan_xy`, `plan_xz`, `plan_yz`, `plan_acp` (plan principal du nuage).

Pour chaque candidat, deux mesures :

- **plis** : points distincts en 3D confondus en projection (à la tolérance de
  soudure). Seuls les plis dont l'écart vertical dépasse le seuil de pli (1 cm par
  défaut) sont « significatifs ».
- **écrasement** : segments contraints dont la projection est plus courte que 25 %
  de leur longueur réelle.

La carte retenue minimise le nombre de plis significatifs, puis d'écrasements, puis
l'écart du ratio médian à 1.

## 4. PSLG (contraintes discrètes)

1. Filtrage : guides duplicates du contour ou d'un trou, guides entièrement hors
   domaine, points source hors domaine.
2. Soudure des sommets à la tolérance (1 mm) par grappes (`cKDTree` + union-find),
   sans effet de grille. Les écarts sous le seuil de pli sont fusionnés et comptés ;
   au-delà, le calcul est refusé (`PLIS_NON_TOLERES`) sauf `--plis ecarter`.
3. Nodage de l'ensemble des segments (`shapely.node`) : chaque croisement devient un
   sommet.
4. Découpage des T-jonctions : tout sommet situé à l'intérieur d'un segment le scinde,
   ce qui évite les « vertex lies on segment » de Triangle.
5. Bissection itérative des segments contraints trop longs : chaque segment dont la
   longueur 3D dépasse `longueur_max` est coupé en son milieu, la hauteur du point
   inséré étant interpolée sur la surface ; l'opération est répétée jusqu'à
   stabilisation (12 passes au plus).
6. Écartement des segments non représentables : un segment dont la projection est
   plus courte que la tolérance de soudure ne peut pas être subdivisé dans la carte
   (paroi verticale). Il est écarté et compté (`SEGMENTS_ECRASES`) plutôt que de
   provoquer une non-conformité trompeuse.

## 5. Triangulation et raffinement

- Triangulation contrainte de Delaunay par `triangle` (Shewchuk) en mode PSLG avec
  contraintes internes et points de trou : toutes les contraintes sont des arêtes du
  maillage par construction.
- Cap d'aire `longueur_max²√3/4` pour pré-conditionner la taille des triangles.
- Raffinement itératif : toute arête (hors contraintes déjà bornées) dépassant
  `longueur_max` en 3D est découpée en `ceil(L / longueur_max)` fractions, puis le
  maillage est reconstruit. Convergence constatée sur les cas synthétiques en 3 à 6
  itérations.

## 6. Contrôles

Conformité des contraintes mesurée **géométriquement** : chaque segment contraint est
découpé par les arêtes du maillage et le taux de couverture est calculé. Un segment
subdivisé par un point de Steiner reste donc conforme.

Autres contrôles : aires UV/3D, orientation, arêtes de bord et nombre de boucles,
caractéristique d'Euler, triangles dans le trou, triangles hors domaine, longueurs
min/max, angles faibles, triangles dégénérés.

## 7. Sorties

- `intrados_maillage.obj` : maillage 3D.
- `rapport_triangulation.txt` : sections entrée, unités, carte, PSLG, maillage,
  contrôles, paramètres, diagnostics, verdict.
- `rapport_triangulation.json` : même contenu, exploitable par un appelant.

Codes de sortie : `0` conforme, `1` non conforme (diagnostics d'erreur), `2` entrée
refusée.

## 8. Limites explicites

- **Une seule carte plane** : une surface comportant des parois quasi verticales ne
  peut pas respecter un critère de longueur 3D, car la projection y écrase la
  géométrie (raideur mesurée jusqu'à 15). Le maillage est alors conforme aux
  contraintes et topologiquement valide, mais le critère de longueur n'est pas
  atteint localement ; le diagnostic `ZONE_PAROI_VERTICALE` fournit le nombre
  d'arêtes concernées, leur raideur médiane et leur emprise. La solution est un
  découpage en panneaux, hors du périmètre de cette version.
- **Longueur minimale** : la densité des points sources impose des arêtes plus
  courtes que `longueur_min` ; elles sont signalées, pas supprimées, car les
  supprimer déplacerait la géométrie.
- **Qualité angulaire** : les lames résiduelles sont comptées
  (`ANGLES_FAIBLES`) sans raffinement angulaire, qui entrerait en conflit avec la
  borne de longueur et la conformité.
