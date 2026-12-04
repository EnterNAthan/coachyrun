"""Connexion à Garmin Connect via python-garminconnect.

Adaptateur volontairement isolé : pour le futur SaaS, il sera remplacé par
la Training/Activity API officielle sans toucher au reste du code.
"""

from __future__ import annotations

import getpass
import os
from pathlib import Path

from garminconnect import Garmin, GarminConnectAuthenticationError

TOKEN_DIR = Path(os.getenv("RUNCOACH_TOKENS", "~/.runcoach/garmin_tokens")).expanduser()


def _ask_mfa() -> str:
    return input("Code MFA Garmin : ").strip()


def connect() -> Garmin:
    """Retourne un client connecté. Réutilise les tokens sauvegardés si possible."""
    email = os.getenv("GARMIN_EMAIL") or None
    password = os.getenv("GARMIN_PASSWORD") or None

    client = Garmin(email, password, prompt_mfa=_ask_mfa)
    try:
        client.login(str(TOKEN_DIR))
        return client
    except GarminConnectAuthenticationError:
        if email and password:
            raise
    # Pas de tokens valides et pas d'identifiants en variables d'env : on demande.
    email = input("Email Garmin : ").strip()
    password = getpass.getpass("Mot de passe Garmin : ")
    client = Garmin(email, password, prompt_mfa=_ask_mfa)
    client.login(str(TOKEN_DIR))  # sauvegarde les tokens pour les prochains lancements
    return client
