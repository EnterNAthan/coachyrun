# runcoach

Moteur open source d'analyse et de planification d'entraînement running.

Pipeline visé : **Analyse → Objectif → Plan → Envoi sur la montre**.
Ce dépôt contient la **brique 1 : l'analyse du profil coureur** à partir de Garmin Connect.

## Installation

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## Utilisation

```bash
# 1. Extraction brute (24 mois d'historique, splits des 30 dernières courses)
runcoach extract --months 24 --detail-runs 30

# 2. Analyse, avec un objectif marathon optionnel
runcoach analyze --goal 2:59:59 --goal-date 2029-04-15

# Ou les deux d'un coup
runcoach all --goal 2:59:59 --goal-date 2029-04-15
```

Au premier lancement, l'email et le mot de passe Garmin sont demandés (plus le code MFA si activé).
Ensuite, seuls les tokens sauvegardés dans `~/.runcoach/garmin_tokens` sont utilisés (fichier en 0600).

## Ce qui est produit

```
data/
├── raw/              réponses brutes de Garmin, une par endpoint (+ _manifest.json)
├── runs.csv          toutes les courses au format neutre
├── profile.json      le profil complet (contrat d'entrée du moteur de plans)
└── profile.md        le rapport lisible
```

### Données extraites

| Domaine | Sources Garmin |
|---|---|
| Courses | activités running (24 mois), splits des courses récentes, toutes activités sur 6 mois |
| Physiologie | seuil lactique (dernier + historique), VO2max (historique), économie de course, courbe d'endurance |
| Performance | prédictions de course (dernières + mensuelles), records, meilleurs splits, endurance score, hill score |
| Charge | statut d'entraînement, historique hebdo, tolérance de course, training readiness |
| Récupération | VFC (90 j), FC de repos (12 mois), sommeil (90 j) |

Les endpoints disponibles varient selon la montre : un échec est noté dans `raw/_manifest.json` sans bloquer le reste.

### Analyses calculées

- **Niveau** : VDOT (meilleure performance réelle des 6 derniers mois, efforts près du seuil uniquement), croisé avec les prédictions Garmin.
- **Allures d'entraînement** E / M / T / I / R en fourchettes, dérivées du VDOT.
- **Volume** : moyennes 4/8/12/52 semaines, pic, régularité, sorties longues, coupures.
- **Charge** : ratio aigu/chronique (training load Garmin, sinon km).
- **Intensité** : répartition facile / modéré / dur sur 12 semaines.
- **Efficacité aérobie** : allure estimée à FC fixe, mois par mois (le meilleur indicateur de progression de fond).
- **Écart à l'objectif** : VDOT requis, écart, gain nécessaire par an.

## Architecture

```
src/runcoach/
├── auth.py        adaptateur Garmin (remplaçable par l'API officielle)
├── extract.py     extraction brute, tolérante aux échecs
├── normalize.py   format neutre `Run`, indépendant de la plateforme
├── physio.py      formules (VDOT, prédictions, allures), sans dépendance
├── analyze.py     profil + rapport
└── cli.py
```

Règle de conception : seuls `auth.py` et `extract.py` connaissent Garmin. Tout le reste travaille sur le format neutre,
pour pouvoir ajouter Coros, Suunto, Polar ou des fichiers FIT plus tard.

## Données personnelles

`data/` et les tokens ne doivent jamais être versionnés (déjà dans `.gitignore`).
L'accès passe par `python-garminconnect`, une librairie non officielle : réservé à un usage personnel.
La version multi-utilisateurs passera par le Garmin Connect Developer Program.

## Suite

- [ ] Brique 2 : choix d'objectif (court terme + long terme)
- [ ] Brique 3 : import d'une stratégie d'entraînement → plan
- [ ] Format de séance + compilateur vers le JSON Garmin
- [ ] Serveur MCP exposant ces briques

## Licence

AGPL-3.0-or-later (ajouter le texte complet dans `LICENSE` avant publication).
