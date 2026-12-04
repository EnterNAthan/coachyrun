"""Extraction brute des données Garmin vers data/raw/*.json.

Principe : on stocke la réponse brute de chaque endpoint, sans interprétation.
Les endpoints disponibles varient selon la montre : un échec est journalisé
dans le manifeste, jamais bloquant.
"""

from __future__ import annotations

import json
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from garminconnect import Garmin


def _d(x: date) -> str:
    return x.isoformat()


def _chunks(start: date, end: date, days: int):
    cur = start
    while cur <= end:
        stop = min(cur + timedelta(days=days - 1), end)
        yield cur, stop
        cur = stop + timedelta(days=1)


class Extractor:
    def __init__(self, client: Garmin, out_dir: Path, pause: float = 0.4):
        self.client = client
        self.raw = out_dir / "raw"
        self.raw.mkdir(parents=True, exist_ok=True)
        self.pause = pause
        self.manifest: dict[str, Any] = {"ok": [], "failed": {}}

    def _save(self, name: str, payload: Any) -> None:
        (self.raw / f"{name}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
        )

    def grab(self, name: str, fn: Callable[[], Any]) -> Any:
        try:
            data = fn()
            self._save(name, data)
            self.manifest["ok"].append(name)
            print(f"  ✓ {name}")
            return data
        except Exception as e:  # noqa: BLE001 - un endpoint absent ne doit rien bloquer
            self.manifest["failed"][name] = f"{type(e).__name__}: {e}"[:300]
            print(f"  ✗ {name} ({type(e).__name__})")
            return None
        finally:
            time.sleep(self.pause)

    def grab_range(self, name: str, fn: Callable[[str, str], Any], start: date, end: date, chunk_days: int) -> list:
        """Appelle un endpoint par tranches de dates et concatène les résultats."""
        parts: list = []
        errors: list[str] = []
        for a, b in _chunks(start, end, chunk_days):
            try:
                res = fn(_d(a), _d(b))
                parts.append({"start": _d(a), "end": _d(b), "data": res})
            except Exception as e:  # noqa: BLE001
                errors.append(f"{_d(a)}→{_d(b)} {type(e).__name__}")
            time.sleep(self.pause)
        if parts:
            self._save(name, parts)
            self.manifest["ok"].append(name)
            print(f"  ✓ {name} ({len(parts)} tranches)")
        if errors:
            self.manifest["failed"][name] = errors[:10]
            if not parts:
                print(f"  ✗ {name}")
        return parts


def run_extraction(client: Garmin, out_dir: Path, months: int = 24, detail_runs: int = 30) -> dict:
    """Récupère tout ce qui compte pour construire un plan d'entraînement."""
    today = date.today()
    start = today - timedelta(days=int(months * 30.5))
    last_90 = today - timedelta(days=90)
    last_365 = today - timedelta(days=365)
    ex = Extractor(client, out_dir)
    c = client

    print("Profil et zones")
    ex.grab("user_profile", c.get_user_profile)
    ex.grab("userprofile_settings", c.get_userprofile_settings)
    ex.grab("heart_rate_zones", c.get_heart_rate_zones)

    print("Activités de course")
    runs = ex.grab(
        "activities_running",
        lambda: c.get_activities_by_date(_d(start), _d(today), activitytype="running"),
    ) or []
    # Toutes activités confondues (renfo, vélo...) pour la charge globale, sur 6 mois
    ex.grab(
        "activities_all_6m",
        lambda: c.get_activities_by_date(_d(today - timedelta(days=183)), _d(today)),
    )

    print("Physiologie et performance")
    ex.grab("lactate_threshold_latest", lambda: c.get_lactate_threshold(latest=True))
    ex.grab_range(
        "lactate_threshold_history",
        lambda a, b: c.get_lactate_threshold(latest=False, start_date=a, end_date=b, aggregation="weekly"),
        start, today, 365,
    )
    ex.grab("max_metrics_latest", lambda: c.get_max_metrics_latest())
    ex.grab_range(
        "vo2max_history",
        lambda a, b: c.get_max_metrics_range(a, b, aggregation="weekly", sport="running"),
        start, today, 365,
    )
    ex.grab("race_predictions_latest", c.get_race_predictions)
    ex.grab_range(
        "race_predictions_history",
        lambda a, b: c.get_race_predictions(a, b, "monthly"),
        start, today, 360,
    )
    ex.grab("personal_records", lambda: c.get_personal_record())
    ex.grab("fastest_splits_12m", lambda: c.get_fastest_splits(_d(last_365), _d(today), "running", 5))
    ex.grab("running_economy_latest", lambda: c.get_running_economy())
    ex.grab("stamina_curve", lambda: c.get_stamina_curve())
    ex.grab_range("endurance_score", lambda a, b: c.get_endurance_score(a, b, "weekly"), last_365, today, 180)
    ex.grab_range("hill_score", lambda a, b: c.get_hill_score(a, b), last_365, today, 180)

    print("Charge et état de forme")
    ex.grab("training_status_today", lambda: c.get_training_status(_d(today)))
    ex.grab_range("training_status_weekly", c.get_weekly_training_status, last_365, today, 180)
    ex.grab_range("running_tolerance_weekly", lambda a, b: c.get_running_tolerance(a, b, "weekly"), last_365, today, 180)
    ex.grab_range("training_readiness", c.get_training_readiness_range, last_90, today, 30)

    print("Récupération")
    ex.grab_range("hrv", c.get_hrv_data_range, last_90, today, 30)
    ex.grab_range("resting_hr", c.get_rhr_daily, last_365, today, 90)
    ex.grab_range("sleep", c.get_sleep_daily, last_90, today, 30)

    if detail_runs and runs:
        print(f"Détail des {detail_runs} dernières courses (splits)")
        recent = sorted(runs, key=lambda r: r.get("startTimeLocal", ""), reverse=True)[:detail_runs]
        details = {}
        for r in recent:
            aid = r.get("activityId")
            if not aid:
                continue
            try:
                details[str(aid)] = c.get_activity_splits(str(aid))
            except Exception as e:  # noqa: BLE001
                details[str(aid)] = {"error": type(e).__name__}
            time.sleep(ex.pause)
        ex._save("activity_splits", details)
        ex.manifest["ok"].append("activity_splits")

    ex.manifest["extracted_at"] = today.isoformat()
    ex.manifest["months"] = months
    ex._save("_manifest", ex.manifest)
    print(f"\n{len(ex.manifest['ok'])} sources récupérées, {len(ex.manifest['failed'])} en échec (voir raw/_manifest.json)")
    return ex.manifest
