"""Client HTTP du dashboard : toutes les données viennent de l'API FastAPI."""
from __future__ import annotations

import os
from typing import Any

import requests

API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
TIMEOUT_SECONDS = 15


class ApiError(RuntimeError):
    """L'API est injoignable ou a renvoyé une erreur."""


def clean_params(params: dict[str, Any] | None) -> dict[str, Any]:
    """Retire les filtres vides et convertit les booléens au format attendu par l'API."""
    cleaned = {}
    for key, value in (params or {}).items():
        if value is None or value == "":
            continue
        cleaned[key] = str(value).lower() if isinstance(value, bool) else value
    return cleaned


def get(path: str, params: dict[str, Any] | None = None) -> Any:
    """Appelle GET {API_URL}{path} et renvoie le JSON. 404 renvoie None."""
    url = f"{API_URL}{path}"
    try:
        response = requests.get(url, params=clean_params(params), timeout=TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise ApiError(f"API injoignable ({url}) : {exc}") from exc
    if response.status_code == 404:
        return None
    if response.status_code >= 400:
        raise ApiError(f"Erreur {response.status_code} sur {path} : {response.text[:200]}")
    return response.json()
