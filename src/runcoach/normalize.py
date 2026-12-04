"""Transforme les activités Garmin brutes en un format neutre (contrat de données).

Ce format `Run` est celui que consommeront l'analyse et le moteur de plans,
quelle que soit la source (Garmin, Coros, fichiers FIT...).
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path
from typing import Any

RUN_TYPES = {"running", "street_running", "track_running", "trail_running", "treadmill_running", "indoor_running", "virtual_run"}


@dataclass
class Run:
    activity_id: str
    start: datetime
    type: str
    name: str
    distance_km: float
    duration_s: float
    moving_s: float | None
    avg_hr: float | None
    max_hr: float | None
    elevation_gain_m: float | None
    cadence_spm: float | None
    gap_speed_m_s: float | None  # vitesse ajustée à la pente
    aerobic_te: float | None
    anaerobic_te: float | None
    training_load: float | None
    vo2max: float | None

    @property
    def pace_s_km(self) -> float | None:
        t = self.moving_s or self.duration_s
        return t / self.distance_km if self.distance_km > 0 else None

    @property
    def speed_m_min(self) -> float | None:
        t = self.moving_s or self.duration_s
        return self.distance_km * 1000 / (t / 60) if t else None


def _num(a: dict, *keys: str) -> float | None:
    for k in keys:
        v = a.get(k)
        if isinstance(v, (int, float)) and v != 0:
            return float(v)
    return None


def to_run(a: dict[str, Any]) -> Run | None:
    t = (a.get("activityType") or {}).get("typeKey", "")
    if t not in RUN_TYPES:
        return None
    dist = (a.get("distance") or 0) / 1000
    dur = a.get("duration") or 0
    if dist < 0.5 or dur < 120:
        return None
    try:
        start = datetime.fromisoformat(str(a["startTimeLocal"]).replace(" ", "T"))
    except (KeyError, ValueError):
        return None
    return Run(
        activity_id=str(a.get("activityId")),
        start=start,
        type=t,
        name=a.get("activityName") or "",
        distance_km=round(dist, 3),
        duration_s=float(dur),
        moving_s=_num(a, "movingDuration"),
        avg_hr=_num(a, "averageHR"),
        max_hr=_num(a, "maxHR"),
        elevation_gain_m=_num(a, "elevationGain"),
        cadence_spm=_num(a, "averageRunningCadenceInStepsPerMinute"),
        gap_speed_m_s=_num(a, "avgGradeAdjustedSpeed"),
        aerobic_te=_num(a, "aerobicTrainingEffect"),
        anaerobic_te=_num(a, "anaerobicTrainingEffect"),
        training_load=_num(a, "activityTrainingLoad"),
        vo2max=_num(a, "vO2MaxValue"),
    )


def normalize(activities: list[dict]) -> list[Run]:
    runs = [r for r in (to_run(a) for a in activities or []) if r]
    runs.sort(key=lambda r: r.start)
    return runs


def write_csv(runs: list[Run], path: Path) -> None:
    names = [f.name for f in fields(Run)] + ["pace_s_km"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=names)
        w.writeheader()
        for r in runs:
            row = asdict(r)
            row["start"] = r.start.isoformat()
            row["pace_s_km"] = round(r.pace_s_km, 1) if r.pace_s_km else None
            w.writerow(row)
