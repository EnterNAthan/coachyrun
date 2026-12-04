"""Ligne de commande : runcoach extract | analyze | all."""

from __future__ import annotations

import argparse
import os
from pathlib import Path


def _load_dotenv() -> None:
    env = Path(".env")
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main() -> None:
    _load_dotenv()
    p = argparse.ArgumentParser(prog="runcoach", description="Analyse de profil coureur à partir de Garmin Connect")
    p.add_argument("--data", default=os.getenv("RUNCOACH_DATA", "./data"), help="dossier des données (défaut ./data)")
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("extract", help="récupère les données brutes depuis Garmin")
    e.add_argument("--months", type=int, default=24, help="profondeur d'historique (défaut 24 mois)")
    e.add_argument("--detail-runs", type=int, default=30, help="nb de courses récentes dont on récupère les splits")

    for name in ("analyze", "all"):
        a = sub.add_parser(name, help="calcule le profil" if name == "analyze" else "extract + analyze")
        a.add_argument("--goal", help="objectif marathon, ex. 2:59:59")
        a.add_argument("--goal-date", help="date de l'objectif, ex. 2029-04-15")
        if name == "all":
            a.add_argument("--months", type=int, default=24)
            a.add_argument("--detail-runs", type=int, default=30)

    args = p.parse_args()
    data = Path(args.data)
    data.mkdir(parents=True, exist_ok=True)

    if args.cmd in ("extract", "all"):
        from .auth import connect
        from .extract import run_extraction

        print("Connexion à Garmin Connect…")
        run_extraction(connect(), data, months=args.months, detail_runs=args.detail_runs)

    if args.cmd in ("analyze", "all"):
        from .analyze import build_profile, render_report

        profile = build_profile(data, goal_time=args.goal, goal_date=args.goal_date)
        report = render_report(profile)
        (data / "profile.md").write_text(report, encoding="utf-8")
        print(report)
        print(f"→ {data / 'profile.json'} et {data / 'profile.md'} générés")


if __name__ == "__main__":
    main()
