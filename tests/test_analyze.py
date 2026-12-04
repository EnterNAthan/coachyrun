"""Tests sur données synthétiques (aucun accès Garmin nécessaire)."""

import json
import random
from datetime import datetime, timedelta

from runcoach import physio
from runcoach.analyze import build_profile, render_report


def test_vdot_reference_values():
    # Valeurs des tables de Daniels : marathon 3:00:00 ≈ 53.5 ; 10K 45:00 ≈ 45.3
    assert abs(physio.vdot(42195, physio.parse_time("3:00:00")) - 53.5) < 0.5
    assert abs(physio.vdot(10000, physio.parse_time("45:00")) - 45.3) < 0.6
    t = physio.predict_time(50, 42195)
    assert abs(physio.vdot(42195, t) - 50) < 0.01


def _fake_activity(i, start, km, pace, hr, load=None, kind="running"):
    dur = km * pace
    return {
        "activityId": 1000 + i,
        "activityName": f"Course {i}",
        "startTimeLocal": start.strftime("%Y-%m-%d %H:%M:%S"),
        "activityType": {"typeKey": kind},
        "distance": km * 1000,
        "duration": dur,
        "movingDuration": dur,
        "averageHR": hr,
        "maxHR": hr + 15,
        "elevationGain": 50,
        "averageRunningCadenceInStepsPerMinute": 172,
        "aerobicTrainingEffect": 3.0,
        "activityTrainingLoad": load or km * 6,
        "vO2MaxValue": 52,
    }


def make_dataset(tmp_path):
    random.seed(1)
    raw = tmp_path / "raw"
    raw.mkdir(parents=True)
    acts, i = [], 0
    day = datetime.now() - timedelta(days=540)
    while day < datetime.now() - timedelta(days=1):
        progress = (day - (datetime.now() - timedelta(days=540))).days / 540
        if day.weekday() in (1, 3, 6):
            if day.weekday() == 6:
                km, pace, hr = 16 + 10 * progress, 320, 148
            elif day.weekday() == 1:
                km, pace, hr = 8, 260 - 15 * progress, 168
            else:
                km, pace, hr = 9, 330 - 20 * progress, 142
            acts.append(_fake_activity(i, day.replace(hour=18), km, pace, hr))
            i += 1
        day += timedelta(days=1)
    # Un 10K "course" il y a 2 mois
    acts.append(_fake_activity(i, datetime.now() - timedelta(days=60), 10.02, 266, 176))
    (raw / "activities_running.json").write_text(json.dumps(acts))
    (raw / "lactate_threshold_latest.json").write_text(json.dumps(
        {"speed_and_heart_rate": {"speed": 0.36, "heartRate": 172, "calendarDate": "2026-11-20"}, "power": {}}))
    (raw / "race_predictions_latest.json").write_text(json.dumps(
        {"time5K": 1260, "time10K": 2640, "timeHalfMarathon": 5880, "timeMarathon": 12480}))
    (raw / "max_metrics_latest.json").write_text(json.dumps([{"generic": {"vo2MaxPreciseValue": 52.4}}]))
    return tmp_path


def test_profile_end_to_end(tmp_path):
    data = make_dataset(tmp_path)
    p = build_profile(data, goal_time="2:59:59", goal_date="2029-04-15")
    assert p["data_span"]["runs"] > 100
    assert p["garmin"]["lactate_threshold"]["hr"] == 172
    assert p["garmin"]["lactate_threshold"]["pace"] == "4:38/km"
    assert p["best_efforts_12m"]["10K"]["time"].startswith("44:")
    assert 40 < p["vdot"]["retained"] < 60
    assert p["goal"]["required_vdot"] > p["vdot"]["retained"]
    assert len(p["volume"]["weekly"]) == 52
    assert p["aerobic_efficiency"]["monthly"]
    md = render_report(p)
    assert "Écart à l'objectif" in md
    assert (data / "profile.json").exists() and (data / "runs.csv").exists()
