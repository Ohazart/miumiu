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

## 7. Mode strict

`--mode strict` remplace la triangulation de Delaunay raffinée par une triangulation
contrainte **sans aucun point de Steiner** :

| Contrainte | Comportement en mode strict |
|---|---|
| Sommets créés par la triangulation | interdits (`pQY` de `triangle`, aucun raffinage) |
| Points du relevé | tous conservés ; un point hors domaine fait **refuser l'entrée** (`POINTS_HORS_DOMAINE`) au lieu d'être écarté |
| Points déplacés | aucun : chaque sommet provient d'un point, d'une courbe ou d'un nœud de courbe |
| Connexions CRV | obligatoires (`CONTRAINTES_NON_COUVERTES` bloque) |
| Contour et trous | limites infranchissables (`TRIANGLES_HORS_DOMAINE`, `TROU_ENVAHI`) |
| Longueur maximale | critère *recherché* : `ARETES_TROP_LONGUES` devient un avertissement, car l'atteindre exigerait d'ajouter des sommets |
| Longueur minimale | seuil d'alerte (`ARETES_TROP_COURTES`) |
| Replis géométriques | refusés : `--plis ecarter` est rejeté par la configuration |
| Taille des arêtes | `--longueur-max` ne pilote plus l'aire cible de `triangle` |

Le mode strict est donc plus faible sur la taille des mailles et plus fort sur la
fidélité à la géométrie : il ne peut pas, par construction, garantir 1,20 m sur des
zones où les points sources sont éloignés.

## 8. Verdict et codes de sortie

Le verdict est calculé sur les diagnostics produits :

| Verdict | Condition | `importable` | Code de sortie |
|---|---|---|---|
| `CONFORME` | aucune erreur, aucun avertissement | oui | 0 |
| `AVERTISSEMENT` | aucun diagnostic d'erreur, au moins un avertissement | oui | 1 |
| `REFUSE` | au moins une erreur | non | 2 |
| — | entrée illisible ou incohérente (`ErreurEntree`) | non | 3 |

Les avertissements sont des critères secondaires dépassés (arêtes longues, arêtes
courtes, angles faibles, zone de paroi verticale, unité imposée, plis écartés) ; les
erreurs sont des ruptures de contrat (contrainte non couverte, triangle hors domaine
ou dans un trou, orientation incohérente, non-manifold, points manquants, sommets
ajoutés en mode strict).

## 9. Vérification indépendante

`intrados-verification` (ou `--verifier`) relit l'OBJ et les exports sans réutiliser le
PSLG, la carte ni les contrôles internes, et refait ses propres mesures :

| Mesure | Méthode | Conséquence |
|---|---|---|
| `INDICES_INVALIDES`, `FACES_REPETITIVES`, `FACES_DEGENEREES`, `AIRE_NULLE` | relecture de l'OBJ | erreur |
| `NON_MANIFOLD` | arêtes partagées par plus de deux faces | erreur |
| `ORIENTATION_INCOHERENTE` | arêtes parcourues dans le même sens par deux faces | erreur |
| `BOUCLES_FRONTIERE`, `CARACTERISTIQUE_EULER` | nombre de boucles de bord, Euler | avertissement |
| `SOMMETS_CONFONDUS` | paires de sommets sous la tolérance | erreur |
| `CONTRAINTES_NON_COUVERTES` | couverture en 3D des segments retenus par les arêtes de l'OBJ | erreur |
| `POINTS_SOURCE_MANQUANTS` | chaque point du relevé doit être un sommet | erreur |
| `SOMMETS_NON_JUSTIFIES` | sommets absents de la géométrie exportée | avertissement (erreur en mode strict) |
| `CONTRAT_INCOHERENT` | écart des contraintes retenues à la géométrie exportée > max(20 mm, 10 × tolérance) | avertissement |
| `IDENTIFIANTS_INCOHERENTS` | `points_identifiants.csv` ne décrit pas exactement les sommets de l'OBJ | erreur |
| `CONTRAINTE_ABSENTE` | une arête de `contraintes_aretes.csv` n'existe pas dans l'OBJ (`E_C ⊆ E_M`) | erreur |

Le contrat vérifié est celui que le moteur déclare : `contraintes_retenues.csv`
contient les segments qu'il s'engage à respecter. Les contraintes exportées qu'il
écarte sont motivées dans son journal (`POINTS_HORS_DOMAINE`, `PLIS_GEOMETRIQUES`,
`SEGMENTS_ECRASES`, `guides_ecartes`), et la comparaison des décomptes
(`contraintes_exportees`, `contraintes_retenues`) est publiée.

## 10. Sorties

- `intrados_maillage.obj` : maillage 3D, coordonnées en mètres.
- `rapport_triangulation.json` : contrat `miumiu.strict.v1` (voir ci-dessous).
- `rapport_triangulation.txt` : sections entrée, unités, carte, PSLG, maillage,
  contrôles, référence, conformité, paramètres, diagnostics, verdict.
- `contraintes_retenues.csv` : segments contraints que le maillage doit honorer,
  `idx;x1;y1;z1;x2;y2;z2`.
- `points_identifiants.csv` : table des sommets du maillage **dans l'ordre de l'OBJ**,
  `point_id;X;Y;Z;type;origine` ; `point_id` = indice OBJ (0-based), `type` vaut
  `POINT`, `CONTOUR`, `TROU`, `GUIDE`, `NOEUD` (nœud de croisement sur une courbe) ou
  `RAFFINEMENT`.
- `contraintes_aretes.csv` : arêtes obligatoires dans cet espace d'identifiants,
  `curve_id;point_a;point_b;type` (`curve_id` = identifiant de la courbe guide,
  index de trou, `-1` pour le contour).
- `verification_triangulation.txt` : rapport de vérification indépendante, écrit
  avec `--verifier` ou par `intrados-verification`.

### Contrat `miumiu.strict.v1`

`rapport_triangulation.json` porte le schéma d'interface ; chaque valeur est mesurée :

| Champ | Mesure |
|---|---|
| `schema_version` | `miumiu.strict.v1` |
| `status` / `mode` / `units` / `tolerance_m` | verdict, mode, `m`, tolérance appliquée |
| `input.*` | décomptes réellement lus (points, guides, contour, trous) |
| `mesh.vertex_count`, `triangle_count` | maillage produit |
| `mesh.new_vertices` | sommets qui ne viennent ni d'un point, ni du tracé d'une courbe |
| `mesh.moved_vertices` | points du relevé représentés par un autre point à moins de la tolérance |
| `mesh.unused_input_points` | points du relevé absents du maillage |
| `mesh.degenerate_faces`, `nonmanifold_edges`, `self_intersections` | contrôles topologiques |
| `mesh.triangles_outside_domain`, `triangles_inside_holes` | triangles hors contrat |
| `mesh.max_edge_length_m` | arête 3D la plus longue |
| `constraints.required_edges`, `covered_edges`, `missing_edges` | couverture des segments contraints |
| `constraints.point_curve_connections_*` | points situés sur une courbe, et ceux restés connectés au maillage |
| `diagnostics[]` | `code`, `severity` (`ERROR`/`WARNING`/`INFO`), `message`, et `point_ids` / `curve_ids` lorsqu'ils sont connus |
| `detail` | sections détaillées (PSLG, maillage, contrôles, paramètres, chemins) |

Le contrôle `E_C ⊆ E_M` est refait indépendamment depuis ces deux tables : chaque
arête de `contraintes_aretes.csv` doit exister dans l'OBJ. Une arête manquante produit
`CONTRAINTE_ABSENTE` avec les `curve_ids` concernés ; une table qui ne correspond pas
aux sommets de l'OBJ produit `IDENTIFIANTS_INCOHERENTS`.

## 11. Limites explicites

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
