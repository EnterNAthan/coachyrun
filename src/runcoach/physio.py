"""Calculs physiologiques indépendants de Garmin (formules de Daniels & Gilbert).

Ces fonctions sont le socle du futur moteur de plans : elles ne dépendent
d'aucune plateforme et sont testables unitairement.
"""

from __future__ import annotations

import math

MARATHON_M = 42195.0


def vo2_at_speed(v_m_min: float) -> float:
    """Coût en O2 (ml/kg/min) à une vitesse donnée (m/min)."""
    return -4.60 + 0.182258 * v_m_min + 0.000104 * v_m_min**2


def fraction_vo2max(t_min: float) -> float:
    """Fraction de VO2max soutenable pendant t minutes."""
    return 0.8 + 0.1894393 * math.exp(-0.012778 * t_min) + 0.2989558 * math.exp(-0.1932605 * t_min)


def vdot(distance_m: float, time_s: float) -> float:
    """VDOT équivalent à une performance (distance en m, temps en s)."""
    t = time_s / 60.0
    return vo2_at_speed(distance_m / t) / fraction_vo2max(t)


def speed_for_vo2(vo2: float) -> float:
    """Inverse de vo2_at_speed : vitesse (m/min) pour un coût en O2 donné."""
    a, b, c = 0.000104, 0.182258, -4.60 - vo2
    return (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)


def predict_time(v: float, distance_m: float) -> float:
    """Temps prédit (s) sur une distance pour un VDOT donné (résolution par dichotomie)."""
    lo, hi = 60.0, 60 * 600.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if vdot(distance_m, mid) > v:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def pace_s_per_km(v_m_min: float) -> float:
    return 60_000.0 / v_m_min


def fmt_pace(s_per_km: float | None) -> str | None:
    if s_per_km is None:
        return None
    s = round(s_per_km)
    return f"{s // 60}:{s % 60:02d}/km"


def fmt_time(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    s = round(seconds)
    h, r = divmod(s, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def parse_time(text: str) -> float:
    """'2:59:59' ou '45:00' -> secondes."""
    parts = [float(p) for p in text.strip().split(":")]
    sec = 0.0
    for p in parts:
        sec = sec * 60 + p
    return sec


# Fourchettes d'intensité en % du VDOT (approximation des tables de Daniels).
PACE_ZONES = {
    "E": (0.62, 0.70),   # endurance fondamentale
    "T": (0.86, 0.89),   # seuil
    "I": (0.97, 1.00),   # VO2max / intervalles
    "R": (1.05, 1.10),   # répétitions / vitesse
}


def training_paces(v: float) -> dict[str, dict]:
    """Allures d'entraînement (fourchettes en s/km) dérivées d'un VDOT."""
    out: dict[str, dict] = {}
    for zone, (lo, hi) in PACE_ZONES.items():
        slow = pace_s_per_km(speed_for_vo2(v * lo))
        fast = pace_s_per_km(speed_for_vo2(v * hi))
        out[zone] = {"min_s_km": fast, "max_s_km": slow, "label": f"{fmt_pace(fast)} – {fmt_pace(slow)}"}
    m = predict_time(v, MARATHON_M) / (MARATHON_M / 1000)
    out["M"] = {"min_s_km": m - 3, "max_s_km": m + 3, "label": f"{fmt_pace(m - 3)} – {fmt_pace(m + 3)}"}
    return out
