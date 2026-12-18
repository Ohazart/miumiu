# miumiu

Dépôt d'études d'ouvrages d'art.

## Triangulation contrainte de l'intrados

`src/intrados` remplace le prototype de triangulation spatiale et produit un maillage
conforme aux courbes guides, avec contrôle des unités et rapport de conformité.

### Installation

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
```

Dépendances : `numpy`, `scipy`, `shapely`, `triangle` (triangulation contrainte de
Shewchuk).

### Export depuis Rhino 6

`rhino/export_intrados_rhino6.py` (IronPython 2.7) écrit les fichiers attendus sans
modifier le document : points, contour, trous, guides, maillage de référence, GUID des
objets et `info.txt`. Le contrat d'échange et le traitement des anomalies sont décrits
dans `docs/export_rhino.md`. Le script est exécuté par les tests avec des modules Rhino
simulés ; son exécution dans Rhino 6 reste à valider sur une copie du modèle.

### Utilisation

```bash
intrados --dossier exports/ --sortie sortie/ --unite m --mode strict --verifier
```

| Option | Défaut | Rôle |
|---|---|---|
| `--dossier` | requis | dossier des quatre exports CSV et de `info.txt` |
| `--sortie` | `sortie` | dossier des livrables |
| `--unite` | `auto` | `m`, `mm` ou `auto` (unité déclarée par `info.txt`) |
| `--mode` | `standard` | `standard` (raffinement autorisé) ou `strict` (aucun sommet ajouté) |
| `--longueur-max` | `1.20` | longueur d'arête maximale en mètres (recherchée en mode strict) |
| `--longueur-min` | `0.20` | seuil d'alerte sur les arêtes courtes |
| `--tolerance` | `0.001` | tolérance de soudure (mètres) |
| `--plis` | `refus` | `refus` ou `ecarter` face aux replis de la carte (`ecarter` est refusé en mode strict) |
| `--verifier` | désactivé | relance une vérification indépendante du maillage écrit |
| `--points` | détecté | fichier de points à utiliser |
| `--silencieux` | désactivé | n'affiche pas le journal détaillé |

Le verdict est à trois niveaux, et le code de sortie le reprend :

| Verdict | Sens | Importable | Code |
|---|---|---|---|
| `CONFORME` | aucun diagnostic bloquant ni secondaire | oui | 0 |
| `AVERTISSEMENT` | contrat respecté, critères secondaires dépassés | oui, après confirmation | 1 |
| `REFUSE` | au moins une erreur (contrat rompu) | non | 2 |
| — | entrée illisible ou incohérente | non | 3 |

### Livrables

- `intrados_maillage.obj` : maillage 3D, en mètres.
- `rapport_triangulation.json` : contrat d'interface `miumiu.strict.v1`
  (`status`, `mode`, `input`, `mesh`, `constraints`, `diagnostics`), chaque valeur
  mesurée, plus un bloc `detail` (PSLG, maillage, contrôles, chemins).
- `rapport_triangulation.txt` : sections, diagnostics, verdict.
- `points_identifiants.csv` : sommets du maillage dans l'ordre de l'OBJ, avec type
  (`POINT`, `CONTOUR`, `TROU`, `GUIDE`, `NOEUD`, `RAFFINEMENT`) et origine.
- `contraintes_aretes.csv` : arêtes obligatoires des courbes dans ce même espace
  d'identifiants.
- `contraintes_retenues.csv` : segments contraints que le maillage doit honorer.
- `verification_triangulation.txt` : vérification indépendante, avec `--verifier` ou
  via `intrados-verification --sortie sortie/ --dossier exports/`.

### Intégration Rhino 6

`rhino/miumiu_command.py` enchaîne sélection, export, calcul externe (`System.Diagnostics.Process`),
lecture du rapport JSON et import du maillage sur `MIUMIU_MAILLAGE_CONFORME` ou
`MIUMIU_MAILLAGE_A_VERIFIER`, et ne crée aucun objet si un contrôle bloquant échoue.
L'architecture, les paramètres par défaut et la table de décision d'import sont dans
`docs/integration_rhino.md`.

### Garanties

- Toutes les courbes guides, le contour et les trous sont des arêtes du maillage,
  vérifié par mesure de couverture géométrique, puis recontrôlé en 3D sur l'OBJ par
  la vérification indépendante.
- Chaque point du relevé est un sommet du maillage ; un point manquant ou un sommet
  étranger est signalé par la vérification indépendante.
- En mode strict, la triangulation n'ajoute et ne déplace aucun sommet : le décompte
  `sommets_ajoutes` est nul et le mode est publié dans le rapport.
- Le trou n'est pas maillé, le domaine est couvert, le maillage est varié et orienté
  de façon homogène, la caractéristique d'Euler est contrôlée.
- Une non-conformité n'est jamais silencieuse : elle est localisée (par exemple
  `ZONE_PAROI_VERTICALE`) et le code de sortie est non nul.
- Quand l'export contient un maillage de référence, son étendue, son aire et ses
  sommets sont recoupés avec le nuage de points (`REFERENCE_INCOHERENTE` en cas
  d'unité ou de sélection erronée).

### Résultats mesurés sur les exports du projet

| Export | Triangles | Contraintes couvertes | Boucles de bord | Euler | Arêtes > 1,20 m | Verdict |
|---|---|---|---|---|---|---|
| Export nettoyé (points réels) | 5 500 | 5 516 / 5 516 | 2 | 0 | 28 (max 3,37 m) | `REFUSE` |
| Export initial (soupe de faces) | 6 752 | 5 891 / 6 009 | — | — | 105 (max 16,96 m) | `REFUSE` |

Mesures de la vérification indépendante sur l'export nettoyé : 5 500 faces toutes
triangulaires, 8 360 arêtes, 0 arête non-manifold, 0 orientation incohérente,
0 sommet confondu, 2 boucles de bord, Euler 0, couverture des contraintes retenues
1,000, mais **36 points du relevé absents du maillage** (écart maximal 0,81 m) et
1 110 sommets relevés dont 435 hors géométrie exportée (raffinement). Le verdict du
moteur est `REFUSE` pour les 28 arêtes trop longues ; la vérification indépendante est
elle aussi `REFUSE`, pour les 36 points manquants. Le maillage n'est donc pas encore
admissible pour un calcul.

En mode strict, le même export est refusé à l'entrée : 131 points du relevé tombent
hors du domaine projeté (`POINTS_HORS_DOMAINE`, carte `plan_acp`, emprise
X 1,88–44,14 m, Y 2,58–19,71 m, Z 70,00–77,35 m). Conformément à l'exigence « points
XYZ conservés à 100 % », ces points ne sont pas ignorés en silence : le contour
exporté ne délimite pas encore l'ensemble du relevé dans cette projection.

Sur l'export nettoyé, le maillage est topologiquement valide et conforme à toutes les
contraintes ; la seule non-conformité résiduelle est localisée sur une bande de paroi
quasi verticale (X 2–7 m, Y 5–19 m, Z 70–74 m, raideur 3D/UV ≈ 10), où aucune carte
plane ne peut respecter le critère de longueur. Le diagnostic `ZONE_PAROI_VERTICALE`
en donne le nombre d'arêtes, la raideur médiane et l'emprise.

L'export initial contient une soupe de triangles (705 faces dégénérées, points répétés)
et des guides non planaires : le pipeline le signale (`SOUPE_DE_FACES`,
`SEGMENTS_ECRASES`) et son maillage n'est pas exploitable en l'état. C'est cet export
qui a motivé l'analyse de `docs/verification_prototype.md` ; la description de
l'algorithme est dans `docs/algorithme.md`.

### Tests

```bash
pytest
```

Les tests s'appuient sur une voûte synthétique dont la géométrie est connue
exactement (contraintes croisées, T-jonctions, trou, guides hors domaine, repli) et
sur l'exécution des scripts Rhino avec des modules simulés, jusqu'à la lecture, au
maillage et à la vérification indépendante, et sur la commande d'intégration complète
(export → `python -m intrados` → contrôle → import) exécutée avec un
`System.Diagnostics` simulé. Le mode strict, les trois verdicts, les codes de sortie
et les défauts volontairement injectés dans un OBJ (indice hors limites, sommet
dupliqué, face inversée, contrainte perdue) sont couverts.
La validation sur les exports réels s'active par variable d'environnement :

```bash
MIUMIU_DONNEES_REELLES=chemin/vers/exports pytest tests/test_reel.py
```
