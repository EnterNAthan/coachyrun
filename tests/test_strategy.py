"""Tests de la stratégie (déterministe, sans Garmin)."""

from datetime import date

import pytest

from runcoach.strategy import build_strategy

PROFILE = {"volume": {"summary": {"avg_km_4w": 22.0}}, "goal": {"goal_time": "2:59:59"}}
START = date(2026, 12, 7)  # lundi


def _s(goal="2027-10-24", **kw):
    return build_strategy(PROFILE, goal, start=START, **kw)


def test_weeks_cover_start_to_race_week():
    s = _s()
    weeks = s["weeks"]
    assert weeks[0]["start"] == "2026-12-07"
    assert weeks[-1]["start"] == "2027-10-18"  # lundi de la semaine de course
    assert weeks[-1]["kind"] == "race"
    assert sum(s["phases"].values()) == len(weeks)


def test_phase_order_and_lengths():
    s = _s()
    order = [w["phase"] for w in s["weeks"]]
    assert order == sorted(order, key=["base", "build", "specific", "taper"].index)
    assert s["phases"]["taper"] == 3 and s["phases"]["specific"] == 8 and s["phases"]["build"] == 7


def test_short_horizon_compresses_phases():
    s = _s(goal="2027-02-28")  # 12 semaines
    assert len(s["weeks"]) == 12
    assert s["phases"]["base"] == 0 and s["phases"]["taper"] == 2


def test_volume_rules():
    s = _s(peak_km=70)
    weeks = s["weeks"]
    assert weeks[0]["target_km"] == 22.0
    last_load = None
    for w in weeks:
        assert w["target_km"] <= 70
        if w["kind"] == "load":
            if last_load is not None:
                assert w["target_km"] <= last_load * 1.10 + 0.1  # +10 % max vs dernière semaine de charge
            last_load = w["target_km"]
    assert max(w["target_km"] for w in weeks) == 70


def test_deload_every_fourth_week():
    kinds = [w["kind"] for w in _s()["weeks"] if w["phase"] != "taper"]
    assert kinds[3] == "deload" and kinds[7] == "deload"
    assert kinds.count("deload") == len(kinds) // 4


def test_taper_decreases():
    taper = [w["target_km"] for w in _s()["weeks"] if w["phase"] == "taper"]
    assert taper == sorted(taper, reverse=True)


def test_targets_default_and_custom():
    assert _s()["settings"]["targets"]["E"] == "pace"
    assert _s(targets={"E": "hr", "M": "pace"})["settings"]["targets"]["E"] == "hr"


def test_goal_in_past_rejected():
    with pytest.raises(ValueError):
        _s(goal="2026-11-01")
