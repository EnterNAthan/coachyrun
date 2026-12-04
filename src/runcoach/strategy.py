"""Stratégie d'entraînement : phases et courbe de volume jusqu'à l'objectif.

Déterministe et sans dépendance Garmin : prend le profil (format neutre) et
produit le squelette semaine par semaine. Le contenu des séances est construit
ensuite, une semaine à la fois (week.py).
"""

from __future__ import annotations

from datetime import date, timedelta

# Longueurs cibles des phases, comptées depuis la course (en semaines).
TAPER_WEEKS = 3
SPECIFIC_WEEKS = 8
BUILD_WEEKS = 7

# Plafond de volume par phase, en fraction du pic.
PHASE_CAP = {"base": 0.80, "build": 0.90, "specific": 1.00}
# Zones mises en avant par phase (consommées par le générateur de semaine).
PHASE_FOCUS = {
    "base": ["E", "R"],
    "build": ["T", "I"],
    "specific": ["M", "T"],
    "taper": ["M"],
}
TAPER_FACTORS = (0.75, 0.60, 0.40)  # 3 dernières semaines, la dernière contient la course

WEEKLY_INCREASE = 0.08  # +8 %/semaine sur les semaines de charge (validateur : 10 % max)
DELOAD_EVERY = 4        # 1 semaine allégée toutes les 4
DELOAD_FACTOR = 0.70
MIN_START_KM = 15.0


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _phase_lengths(n: int) -> dict[str, int]:
    taper = min(TAPER_WEEKS, max(1, n // 6))
    specific = min(SPECIFIC_WEEKS, n - taper)
    build = min(BUILD_WEEKS, n - taper - specific)
    return {"base": n - taper - specific - build, "build": build, "specific": specific, "taper": taper}


def build_strategy(
    profile: dict,
    goal_date: str,
    start: date | None = None,
    runs_per_week: int = 4,
    long_run_day: int = 6,
    peak_km: float = 70.0,
    targets: dict[str, str] | None = None,
) -> dict:
    """Construit la stratégie : une entrée par semaine, du lundi de départ à la semaine de course."""
    race = date.fromisoformat(goal_date)
    first = _monday(start or date.today() + timedelta(days=7 - date.today().weekday()))
    n = (_monday(race) - first).days // 7 + 1
    if n < 1:
        raise ValueError(f"date d'objectif {goal_date} antérieure au début de la stratégie {first}")

    lengths = _phase_lengths(n)
    phases = [p for p, k in lengths.items() for _ in range(k)]

    start_km = max(MIN_START_KM, profile.get("volume", {}).get("summary", {}).get("avg_km_4w") or 0.0)
    level = min(start_km, peak_km)
    weeks, cycle_pos, taper_idx = [], 0, 0
    for i, phase in enumerate(phases):
        monday = first + timedelta(weeks=i)
        if phase == "taper":
            # Les facteurs s'appliquent aux dernières semaines ; si l'affûtage est court, on garde les derniers.
            factor = TAPER_FACTORS[len(TAPER_FACTORS) - lengths["taper"] + taper_idx]
            taper_idx += 1
            km, kind = level * factor, "race" if i == n - 1 else "taper"
        else:
            cycle_pos += 1
            if cycle_pos == DELOAD_EVERY:
                cycle_pos = 0
                km, kind = level * DELOAD_FACTOR, "deload"
            else:
                # Pas de hausse la 1re semaine ni après une décharge : on reprend au niveau d'avant.
                if i > 0 and weeks[-1]["kind"] != "deload":
                    level *= 1 + WEEKLY_INCREASE
                level = min(level, peak_km * PHASE_CAP[phase])
                km, kind = level, "load"
        weeks.append({
            "index": i + 1,
            "start": monday.isoformat(),
            "phase": phase,
            "kind": kind,
            "target_km": round(km, 1),
            "focus": PHASE_FOCUS[phase],
        })

    return {
        "schema": "runcoach.strategy/v1",
        "goal": {"distance": "marathon", "date": goal_date, "time": (profile.get("goal") or {}).get("goal_time")},
        "settings": {
            "runs_per_week": runs_per_week,
            "long_run_day": long_run_day,
            "peak_km": peak_km,
            "start_km": round(start_km, 1),
            "targets": targets or {z: "pace" for z in ("E", "M", "T", "I", "R")},
        },
        "phases": lengths,
        "weeks": weeks,
    }
