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
intrados --dossier exports/ --sortie sortie/ --unite m
```

| Option | Défaut | Rôle |
|---|---|---|
| `--dossier` | requis | dossier des quatre exports CSV et de `info.txt` |
| `--sortie` | `sortie` | dossier des livrables |
| `--unite` | `auto` | `m`, `mm` ou `auto` (unité déclarée par `info.txt`) |
| `--longueur-max` | `1.20` | longueur d'arête maximale en mètres |
| `--longueur-min` | `0.20` | seuil d'alerte sur les arêtes courtes |
| `--tolerance` | `0.001` | tolérance de soudure (mètres) |
| `--plis` | `refus` | `refus` ou `ecarter` face aux replis de la carte |
| `--points` | détecté | fichier de points à utiliser |

Codes de sortie : `0` conforme, `1` maillage produit mais non conforme, `2` entrée
refusée. Le détail figure dans `sortie/rapport_triangulation.txt` et
`sortie/rapport_triangulation.json`.

### Livrables

- `intrados_maillage.obj` : maillage 3D.
- `rapport_triangulation.txt` : sections, diagnostics, verdict.
- `rapport_triangulation.json` : mêmes données, exploitables par un appelant.

### Garanties

- Toutes les courbes guides, le contour et les trous sont des arêtes du maillage,
  vérifié par mesure de couverture géométrique.
- Le trou n'est pas maillé, le domaine est couvert, le maillage est varié et orienté
  de façon homogène, la caractéristique d'Euler est contrôlée.
- Une non-conformité n'est jamais silencieuse : elle est localisée (par exemple
  `ZONE_PAROI_VERTICALE`) et le code de sortie est non nul.
- Quand l'export contient un maillage de référence, son étendue, son aire et ses
  sommets sont recoupés avec le nuage de points (`REFERENCE_INCOHERENTE` en cas
  d'unité ou de sélection erronée).

### Résultats mesurés sur les exports du projet

| Export | Triangles | Contraintes couvertes | Boucles de bord | Euler | Arêtes > 1,20 m |
|---|---|---|---|---|---|
| Export nettoyé (points réels) | 5 500 | 5 516 / 5 516 | 2 | 0 | 28 (max 3,37 m) |
| Export initial (soupe de faces) | 6 752 | 5 891 / 6 009 | — | — | 105 (max 16,96 m) |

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
sur l'exécution du script d'export Rhino avec des modules simulés, jusqu'à la lecture
et au maillage par `src/intrados`.
La validation sur les exports réels s'active par variable d'environnement :

```bash
MIUMIU_DONNEES_REELLES=chemin/vers/exports pytest tests/test_reel.py
```
