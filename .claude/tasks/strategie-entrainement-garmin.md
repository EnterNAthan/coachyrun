# Stratégie d'entraînement → programmes hebdo → Garmin

## Objectif
Passer de l'analyse du profil à une stratégie d'entraînement (phases, volume),
déclinée en programmes semaine par semaine, envoyés sur la montre Garmin.

## Décisions
- Socle déterministe ; IA (LLM) en option plus tard pour bilan hebdo + ressenti.
  L'IA propose, le validateur déterministe tranche (cf. recherche Runna/Garmin Coach/WHOOP).
- 4 séances/semaine, sortie longue le dimanche (hypothèse, paramétrable).
- Objectif marathon uniquement en V1.
- Cible au choix de l'utilisateur, par zone : `pace` ou `hr` (FC en bpm depuis le seuil lactique).
- Programme généré une semaine à la fois (adaptation au réalisé).
- Pas de nouvelle dépendance : `garminconnect` 0.3.21 gère upload_running_workout / schedule_workout.

## Plan
1. `strategy.py` : phases + courbe de volume → tests pytest  ✅ (voir état)
2. `catalog.py` + `week.py` + validateur (+10 % max, 80/20, SL ≤ 30 %)
3. `garmin_push.py` : séance → workout Garmin, cible pace/hr, `--dry-run`
4. CLI `strategy | week | push | feedback`
5. (plus tard) `review.py` : bilan IA + ressenti (`feedback.json`)

## État
- Tranche 1 : faite (2026-12-04). `strategy.py` + `tests/test_strategy.py`, 10/10 tests OK.
  Hypothèses : pic 70 km, +8 %/sem, décharge 1/4 à 70 %, plafond 80/90/100 % par phase,
  affûtage 75/60/40 %.
- Point ouvert : objectif à 123 semaines → 105 semaines de « base » en plateau à 56 km.
  Prévoir des cycles intermédiaires (10 km / semi) avant le bloc marathon. À trancher avec Nicolas.
- Prochaine étape : tranche 2 (catalogue + semaine + validateur).
