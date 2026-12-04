"""Analyse du profil coureur : data/raw/*.json -> data/profile.json.

`profile.json` est le contrat d'entrée du futur moteur de plans
(Analyse -> Objectif -> Plan). Tout ce qui est calculé ici est déterministe.
"""

from __future__ import annotations

import json
import statistics as st
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from . import physio
from .normalize import Run, normalize, write_csv

STD_DISTANCES = {  # nom: (distance officielle m, bornes km tolérées)
    "5K": (5000, 4.9, 5.3),
    "10K": (10000, 9.8, 10.5),
    "Semi": (21097.5, 20.9, 21.6),
    "Marathon": (42195, 41.8, 42.8),
}


# --------------------------------------------------------------------------- utilitaires

def _load(raw: Path, name: str) -> Any:
    p = raw / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def deep_find(obj: Any, key: str) -> list:
    """Toutes les valeurs d'une clé, à n'importe quelle profondeur (réponses Garmin hétérogènes)."""
    found: list = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and v is not None:
                found.append(v)
            found.extend(deep_find(v, key))
    elif isinstance(obj, list):
        for x in obj:
            found.extend(deep_find(x, key))
    return found


def _first_num(obj: Any, *keys: str) -> float | None:
    for k in keys:
        for v in deep_find(obj, k):
            if isinstance(v, (int, float)) and v:
                return float(v)
    return None


def _r(x: float | None, n: int = 1) -> float | None:
    return round(x, n) if x is not None else None


def _week(d: datetime | date) -> date:
    d = d.date() if isinstance(d, datetime) else d
    return d - timedelta(days=d.weekday())


# --------------------------------------------------------------------------- métriques Garmin

def garmin_metrics(raw: Path) -> dict:
    lt = _load(raw, "lactate_threshold_latest") or {}
    lt_hr = _first_num(lt, "heartRate")
    lt_speed = _first_num(lt, "speed")
    if lt_speed is not None and lt_speed < 1.5:
        # Garmin stocke la vitesse au seuil en (m/s)/10 sur cet endpoint
        lt_speed *= 10
    lt_pace = 1000 / lt_speed if lt_speed else None

    vo2 = _first_num(_load(raw, "max_metrics_latest"), "vo2MaxPreciseValue", "vo2MaxValue")
    vo2_hist = []
    for part in _load(raw, "vo2max_history") or []:
        for item in deep_find(part.get("data"), "generic") or []:
            v = item.get("vo2MaxPreciseValue") or item.get("vo2MaxValue")
            d = item.get("calendarDate")
            if v and d:
                vo2_hist.append((d, float(v)))
    vo2_hist.sort()

    rp = _load(raw, "race_predictions_latest") or {}
    preds = {
        "5K": _first_num(rp, "time5K"),
        "10K": _first_num(rp, "time10K"),
        "Semi": _first_num(rp, "timeHalfMarathon"),
        "Marathon": _first_num(rp, "timeMarathon"),
    }

    rhr_vals = []
    for part in _load(raw, "resting_hr") or []:
        rhr_vals += [v for v in deep_find(part.get("data"), "value") if isinstance(v, (int, float)) and 30 < v < 100]
        rhr_vals += [v for v in deep_find(part.get("data"), "restingHeartRate") if isinstance(v, (int, float)) and v]

    hrv_nights = []
    for part in _load(raw, "hrv") or []:
        hrv_nights += [v for v in deep_find(part.get("data"), "lastNightAvg") if isinstance(v, (int, float))]

    status = _load(raw, "training_status_today") or {}
    phrase = next(iter(deep_find(status, "trainingStatusFeedbackPhrase")), None)

    return {
        "lactate_threshold": {
            "hr": int(lt_hr) if lt_hr else None,
            "pace_s_km": _r(lt_pace),
            "pace": physio.fmt_pace(lt_pace),
            "date": next(iter(deep_find(lt, "calendarDate")), None),
        },
        "vo2max": {"latest": vo2, "history": vo2_hist[-52:]},
        "race_predictions": {k: {"s": v, "time": physio.fmt_time(v)} for k, v in preds.items() if v},
        "resting_hr": {"recent_avg": _r(st.mean(rhr_vals[-14:])) if rhr_vals else None},
        "hrv": {"last_30_nights_avg": _r(st.mean(hrv_nights[-30:])) if hrv_nights else None},
        "training_status": phrase,
    }


# --------------------------------------------------------------------------- volume et régularité

def weekly_volume(runs: list[Run], weeks: int = 52) -> list[dict]:
    end = _week(date.today())
    start = end - timedelta(weeks=weeks - 1)
    agg: dict[date, dict] = defaultdict(lambda: {"km": 0.0, "runs": 0, "longest_km": 0.0, "time_s": 0.0})
    for r in runs:
        w = _week(r.start)
        if start <= w <= end:
            a = agg[w]
            a["km"] += r.distance_km
            a["runs"] += 1
            a["longest_km"] = max(a["longest_km"], r.distance_km)
            a["time_s"] += r.duration_s
    out = []
    w = start
    while w <= end:
        a = agg.get(w, {"km": 0.0, "runs": 0, "longest_km": 0.0, "time_s": 0.0})
        out.append({"week": w.isoformat(), "km": round(a["km"], 1), "runs": a["runs"],
                    "longest_km": round(a["longest_km"], 1), "hours": round(a["time_s"] / 3600, 2)})
        w += timedelta(weeks=1)
    return out


def volume_summary(weeks: list[dict]) -> dict:
    def avg(n: int, key: str) -> float:
        return round(st.mean(w[key] for w in weeks[-n:]), 1)

    done = weeks[:-1] or weeks  # la semaine en cours est incomplète
    return {
        "avg_km_4w": round(st.mean(w["km"] for w in done[-4:]), 1),
        "avg_km_8w": round(st.mean(w["km"] for w in done[-8:]), 1),
        "avg_km_12w": round(st.mean(w["km"] for w in done[-12:]), 1),
        "avg_km_52w": round(st.mean(w["km"] for w in done), 1),
        "avg_runs_per_week_12w": avg(12, "runs"),
        "max_week_km_52w": max(w["km"] for w in done),
        "longest_run_12w_km": max(w["longest_km"] for w in done[-12:]),
        "weeks_with_3plus_runs_12w": sum(1 for w in done[-12:] if w["runs"] >= 3),
        "zero_weeks_52w": sum(1 for w in done if w["runs"] == 0),
    }


def long_runs(runs: list[Run], weeks: int = 16) -> dict:
    cutoff = datetime.now() - timedelta(weeks=weeks)
    recent = [r for r in runs if r.start >= cutoff]
    return {
        "window_weeks": weeks,
        "count_ge_18km": sum(1 for r in recent if r.distance_km >= 18),
        "count_ge_25km": sum(1 for r in recent if r.distance_km >= 25),
        "count_ge_30km": sum(1 for r in recent if r.distance_km >= 30),
    }


def breaks(runs: list[Run], min_days: int = 10, months: int = 12) -> list[dict]:
    cutoff = datetime.now() - timedelta(days=months * 30)
    recent = [r for r in runs if r.start >= cutoff]
    out = []
    for a, b in zip(recent, recent[1:]):
        gap = (b.start.date() - a.start.date()).days
        if gap >= min_days:
            out.append({"from": a.start.date().isoformat(), "to": b.start.date().isoformat(), "days": gap})
    if recent:
        since_last = (date.today() - recent[-1].start.date()).days
        if since_last >= min_days:
            out.append({"from": recent[-1].start.date().isoformat(), "to": None, "days": since_last})
    return out


def load_ratio(runs: list[Run]) -> dict:
    """Charge aiguë (7 j) / chronique (moyenne hebdo sur 28 j). Fallback sur les km."""
    now = datetime.now()
    use_load = sum(1 for r in runs[-20:] if r.training_load) >= 10
    metric = (lambda r: r.training_load or 0) if use_load else (lambda r: r.distance_km)
    acute = sum(metric(r) for r in runs if r.start >= now - timedelta(days=7))
    chronic = sum(metric(r) for r in runs if r.start >= now - timedelta(days=28)) / 4
    return {"basis": "training_load" if use_load else "km", "acute_7d": round(acute, 1),
            "chronic_weekly_28d": round(chronic, 1),
            "ratio": round(acute / chronic, 2) if chronic else None}


# --------------------------------------------------------------------------- intensité et efficacité

def intensity_split(runs: list[Run], lt_hr: float | None, weeks: int = 12) -> dict | None:
    """Répartition du temps par FC moyenne de séance (approximation : pas de données seconde par seconde)."""
    if not lt_hr:
        return None
    cutoff = datetime.now() - timedelta(weeks=weeks)
    buckets = {"facile": 0.0, "modere": 0.0, "dur": 0.0}
    for r in runs:
        if r.start < cutoff or not r.avg_hr:
            continue
        ratio = r.avg_hr / lt_hr
        key = "facile" if ratio < 0.88 else "modere" if ratio < 0.97 else "dur"
        buckets[key] += r.duration_s
    total = sum(buckets.values())
    if not total:
        return None
    return {k: round(100 * v / total) for k, v in buckets.items()} | {
        "note": "Basé sur la FC moyenne de chaque séance, à affiner avec les données détaillées."}


def aerobic_efficiency(runs: list[Run], ref_hr: float) -> list[dict]:
    """Allure estimée à une FC de référence, par mois (indicateur clé de progression aérobie)."""
    by_month: dict[str, list[float]] = defaultdict(list)
    for r in runs:
        if not r.avg_hr or not (30 * 60 <= r.duration_s <= 150 * 60):
            continue
        speed = (r.gap_speed_m_s * 60) if r.gap_speed_m_s else r.speed_m_min
        if not speed:
            continue
        by_month[r.start.strftime("%Y-%m")].append(speed / r.avg_hr)  # mètres par battement
    out = []
    for m in sorted(by_month):
        vals = by_month[m]
        if len(vals) < 3:
            continue
        eff = st.median(vals)
        pace = physio.pace_s_per_km(eff * ref_hr)
        out.append({"month": m, "runs": len(vals), "m_per_beat": round(eff, 3),
                    "pace_at_ref_hr_s_km": round(pace), "pace_at_ref_hr": physio.fmt_pace(pace)})
    return out


# --------------------------------------------------------------------------- performances

def _is_hard(r: Run, lt_hr: float | None) -> bool:
    """Effort réel (course ou tempo) : FC moyenne proche du seuil. Écarte les footings et les bugs GPS."""
    if not lt_hr or not r.avg_hr:
        return lt_hr is None
    return r.avg_hr >= 0.90 * lt_hr


def best_efforts(runs: list[Run], lt_hr: float | None = None, months: int = 12) -> dict:
    cutoff = datetime.now() - timedelta(days=months * 30)
    best: dict[str, dict] = {}
    for r in runs:
        if r.start < cutoff or not _is_hard(r, lt_hr):
            continue
        for name, (dist_m, lo, hi) in STD_DISTANCES.items():
            if lo <= r.distance_km <= hi:
                # temps ramené à la distance officielle
                t = r.duration_s * (dist_m / 1000) / r.distance_km
                if name not in best or t < best[name]["time_s"]:
                    best[name] = {"time_s": round(t), "time": physio.fmt_time(t), "date": r.start.date().isoformat(),
                                  "activity": r.name, "vdot": round(physio.vdot(dist_m, t), 1)}
    return best


def estimate_vdot(runs: list[Run], efforts: dict, predictions: dict, lt_hr: float | None = None,
                  months: int = 6) -> dict:
    """VDOT actuel : meilleure performance récente, croisée avec les prédictions Garmin."""
    cutoff = datetime.now() - timedelta(days=months * 30)
    candidates = []
    for name, e in efforts.items():
        if datetime.fromisoformat(e["date"]) >= cutoff:
            candidates.append((e["vdot"], f"{name} du {e['date']}"))
    # Tout effort soutenu >= 5 km compte comme borne basse de la capacité actuelle
    for r in runs:
        if r.start >= cutoff and r.distance_km >= 5 and _is_hard(r, lt_hr):
            candidates.append((round(physio.vdot(r.distance_km * 1000, r.duration_s), 1),
                               f"{r.distance_km:.1f} km du {r.start.date()}"))
    from_runs = max(candidates) if candidates else None

    garmin_vdot = None
    for name in ("Marathon", "Semi", "10K"):
        p = predictions.get(name)
        if p:
            garmin_vdot = round(physio.vdot(STD_DISTANCES[name][0], p["s"]), 1)
            break

    chosen = from_runs[0] if from_runs else garmin_vdot
    return {"from_performances": from_runs[0] if from_runs else None,
            "from_performances_source": from_runs[1] if from_runs else None,
            "from_garmin_predictions": garmin_vdot,
            "retained": chosen,
            "note": "VDOT retenu = meilleure performance réelle des 6 derniers mois. "
                    "Les prédictions Garmin sont souvent optimistes sur marathon."}


# --------------------------------------------------------------------------- objectif

def goal_gap(current_vdot: float | None, goal_time_s: float | None, goal_date: date | None) -> dict | None:
    if not goal_time_s:
        return None
    need = round(physio.vdot(physio.MARATHON_M, goal_time_s), 1)
    out: dict[str, Any] = {"goal_time": physio.fmt_time(goal_time_s), "required_vdot": need,
                           "goal_pace": physio.fmt_pace(goal_time_s / 42.195)}
    if current_vdot:
        out["current_vdot"] = current_vdot
        out["gap_vdot"] = round(need - current_vdot, 1)
        out["current_marathon_prediction"] = physio.fmt_time(physio.predict_time(current_vdot, physio.MARATHON_M))
    if goal_date:
        weeks = (goal_date - date.today()).days / 7
        out["weeks_to_goal"] = round(weeks)
        if current_vdot and weeks > 0:
            out["vdot_gain_needed_per_year"] = round((need - current_vdot) / (weeks / 52), 1)
    out["repere"] = ("Repère indicatif : un coureur amateur régulier progresse souvent de 1 à 3 points de VDOT "
                     "par an, davantage les premières années de structuration. À ajuster avec le recul.")
    return out


# --------------------------------------------------------------------------- orchestration

def build_profile(data_dir: Path, goal_time: str | None = None, goal_date: str | None = None) -> dict:
    raw = data_dir / "raw"
    acts = _load(raw, "activities_running") or []
    if not acts:
        acts = _load(raw, "activities_all_6m") or []
    runs = normalize(acts)
    if not runs:
        raise SystemExit("Aucune course trouvée dans data/raw. Lance d'abord : runcoach extract")
    write_csv(runs, data_dir / "runs.csv")

    gm = garmin_metrics(raw)
    lt_hr = gm["lactate_threshold"]["hr"]
    ref_hr = round(lt_hr * 0.82) if lt_hr else 145

    weeks = weekly_volume(runs)
    efforts = best_efforts(runs, lt_hr)
    vd = estimate_vdot(runs, efforts, gm["race_predictions"], lt_hr)
    g_time = physio.parse_time(goal_time) if goal_time else None
    g_date = date.fromisoformat(goal_date) if goal_date else None
    gap = goal_gap(vd["retained"], g_time, g_date)

    profile = {
        "schema": "runcoach.profile/v1",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "data_span": {"first_run": runs[0].start.date().isoformat(),
                      "last_run": runs[-1].start.date().isoformat(), "runs": len(runs)},
        "garmin": gm,
        "volume": {"summary": volume_summary(weeks), "weekly": weeks},
        "long_runs": long_runs(runs),
        "breaks": breaks(runs),
        "load": load_ratio(runs),
        "intensity_split_12w": intensity_split(runs, lt_hr),
        "aerobic_efficiency": {"ref_hr": ref_hr, "monthly": aerobic_efficiency(runs, ref_hr)},
        "best_efforts_12m": efforts,
        "vdot": vd,
        "training_paces": physio.training_paces(vd["retained"]) if vd["retained"] else None,
        "goal": gap,
        "goal_paces": physio.training_paces(gap["required_vdot"]) if gap else None,
    }
    (data_dir / "profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return profile


def _rows(items: Iterable[tuple]) -> str:
    return "\n".join(f"| {' | '.join(str(x) if x is not None else '–' for x in it)} |" for it in items)


def _nd(x: Any) -> Any:
    return "n/d" if x is None else x


def render_report(p: dict) -> str:
    v, s, gm = p["vdot"], p["volume"]["summary"], p["garmin"]
    lines = [
        "# Profil coureur",
        f"_Généré le {p['generated_at']} · {p['data_span']['runs']} courses du "
        f"{p['data_span']['first_run']} au {p['data_span']['last_run']}_",
        "",
        "## Niveau actuel",
        f"- **VDOT retenu : {v['retained']}** ({v['from_performances_source'] or 'prédictions Garmin'})",
        f"- VDOT d'après les prédictions Garmin : {_nd(v['from_garmin_predictions'])}",
        f"- VO2max Garmin : {_nd(gm['vo2max']['latest'])}",
        f"- Seuil lactique : {_nd(gm['lactate_threshold']['hr'])} bpm à {_nd(gm['lactate_threshold']['pace'])}",
        f"- FC repos (14 j) : {_nd(gm['resting_hr']['recent_avg'])} · "
        f"VFC moyenne (30 nuits) : {_nd(gm['hrv']['last_30_nights_avg'])}",
        f"- Statut d'entraînement Garmin : {_nd(gm['training_status'])}",
        "",
        "## Prédictions Garmin",
        "| Distance | Temps |", "|---|---|",
        _rows((k, x["time"]) for k, x in gm["race_predictions"].items()),
        "",
        "## Meilleures performances (12 mois)",
        "| Distance | Temps | Date | VDOT |", "|---|---|---|---|",
        _rows((k, e["time"], e["date"], e["vdot"]) for k, e in p["best_efforts_12m"].items()),
        "",
        "## Volume et régularité",
        f"- Moyenne hebdo : {s['avg_km_4w']} km (4 sem.) · {s['avg_km_12w']} km (12 sem.) · {s['avg_km_52w']} km (52 sem.)",
        f"- Plus grosse semaine sur 1 an : {s['max_week_km_52w']} km",
        f"- Sorties par semaine (12 sem.) : {s['avg_runs_per_week_12w']}",
        f"- Plus longue sortie (12 sem.) : {s['longest_run_12w_km']} km",
        f"- Sorties ≥ 25 km sur 16 sem. : {p['long_runs']['count_ge_25km']} · ≥ 30 km : {p['long_runs']['count_ge_30km']}",
        f"- Semaines sans course sur 1 an : {s['zero_weeks_52w']}",
        f"- Coupures ≥ 10 jours : {len(p['breaks'])}"
        + ("".join(f"\n  - {b['from']} → {b['to'] or 'aujourd’hui'} ({b['days']} j)" for b in p["breaks"])),
        "",
        "## Charge",
        f"- Ratio aigu/chronique : {p['load']['ratio']} (base : {p['load']['basis']}) · zone sûre ≈ 0,8–1,3",
    ]
    if p["intensity_split_12w"]:
        i = p["intensity_split_12w"]
        lines.append(f"- Répartition du temps (12 sem.) : facile {i['facile']} % · modéré {i['modere']} % · dur {i['dur']} %")
    eff = p["aerobic_efficiency"]["monthly"]
    if eff:
        lines += ["", f"## Efficacité aérobie (allure estimée à {p['aerobic_efficiency']['ref_hr']} bpm)",
                  "| Mois | Courses | Allure |", "|---|---|---|",
                  _rows((m["month"], m["runs"], m["pace_at_ref_hr"]) for m in eff[-12:])]
    if p["training_paces"]:
        lines += ["", "## Allures d'entraînement actuelles", "| Zone | Allure |", "|---|---|",
                  _rows((z, x["label"]) for z, x in p["training_paces"].items())]
    if p["goal"]:
        g = p["goal"]
        lines += ["", "## Écart à l'objectif",
                  f"- Objectif : {g['goal_time']} ({g['goal_pace']}) → VDOT requis **{g['required_vdot']}**",
                  f"- Prédiction marathon actuelle : {g.get('current_marathon_prediction')} · écart : **{g.get('gap_vdot')} points**"]
        if "weeks_to_goal" in g:
            lines.append(f"- Échéance : {g['weeks_to_goal']} semaines · gain nécessaire : {g.get('vdot_gain_needed_per_year')} pt/an")
        lines.append(f"- {g['repere']}")
    return "\n".join(lines) + "\n"
