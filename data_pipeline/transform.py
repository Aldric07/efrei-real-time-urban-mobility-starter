"""Nettoyage et normalisation des données Dott (GBFS) et Open-Meteo.

Les fonctions de ce module sont pures : elles ne font aucun appel réseau,
ce qui les rend faciles à tester.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd

# Zone large autour de Paris : un point en dehors est considéré comme invalide.
PARIS_BBOX = {"lat_min": 48.70, "lat_max": 49.00, "lon_min": 2.10, "lon_max": 2.60}

CRITICAL_THRESHOLD = 20.0  # % : en dessous, batterie critique
LOW_THRESHOLD = 40.0       # % : en dessous, batterie faible

VEHICLE_COLUMNS = [
    "vehicle_id",
    "vehicle_type",
    "lat",
    "lon",
    "battery_pct",
    "range_km",
    "is_disabled",
    "is_reserved",
    "is_available",
    "battery_level",
    "last_reported",
    "snapshot_ts",
]


def normalize_battery(value: Any) -> float | None:
    """Convertit la batterie en pourcentage (0-100).

    Le flux GBFS donne current_fuel_percent entre 0 et 1. On accepte aussi
    une valeur déjà en pourcentage (entre 1 et 100). Tout le reste est invalide.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(number) or number < 0 or number > 100:
        return None
    pct = number * 100 if number <= 1 else number
    return round(pct, 1)


def meters_to_km(value: Any) -> float | None:
    """Convertit une autonomie en mètres vers des kilomètres."""
    if value is None or isinstance(value, bool):
        return None
    try:
        meters = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(meters) or meters < 0:
        return None
    return round(meters / 1000, 2)


def battery_level(pct: float | None) -> str | None:
    """Classe la batterie : critique (< 20 %), faible (20 à < 40 %), correct (>= 40 %)."""
    if pct is None or pd.isna(pct):
        return None
    if pct < CRITICAL_THRESHOLD:
        return "critique"
    if pct < LOW_THRESHOLD:
        return "faible"
    return "correct"


def is_available(is_disabled: bool, is_reserved: bool) -> bool:
    """Règle métier simplifiée : disponible = ni désactivé, ni réservé.

    Ce n'est pas une garantie de disponibilité commerciale.
    """
    return not is_disabled and not is_reserved


def _to_bool(value: Any) -> bool:
    """GBFS peut renvoyer des booléens, des 0/1 ou des chaînes."""
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    return bool(value) if value is not None else False


def _in_paris(lat: float, lon: float) -> bool:
    return (
        PARIS_BBOX["lat_min"] <= lat <= PARIS_BBOX["lat_max"]
        and PARIS_BBOX["lon_min"] <= lon <= PARIS_BBOX["lon_max"]
    )


def transform_vehicles(
    raw_vehicles: list[dict[str, Any]],
    snapshot_ts: datetime | None = None,
) -> pd.DataFrame:
    """Nettoie la liste brute des véhicules et renvoie un DataFrame propre.

    Règles appliquées :
    - identifiant obligatoire, doublons supprimés (on garde la remontée la plus récente) ;
    - coordonnées numériques et situées dans la zone de Paris ;
    - batterie en %, autonomie en km, valeurs aberrantes remplacées par None ;
    - date de remontée convertie en datetime UTC.
    """
    snapshot_ts = snapshot_ts or datetime.now(timezone.utc)
    rows = []
    for item in raw_vehicles or []:
        if not isinstance(item, dict):
            continue
        vehicle_id = item.get("bike_id")
        if not vehicle_id:
            continue
        try:
            lat = float(item.get("lat"))
            lon = float(item.get("lon"))
        except (TypeError, ValueError):
            continue
        if not _in_paris(lat, lon):
            continue

        disabled = _to_bool(item.get("is_disabled"))
        reserved = _to_bool(item.get("is_reserved"))
        pct = normalize_battery(item.get("current_fuel_percent"))
        last_reported = pd.to_datetime(item.get("last_reported"), unit="s", utc=True, errors="coerce")

        rows.append(
            {
                "vehicle_id": str(vehicle_id),
                "vehicle_type": item.get("vehicle_type_id") or "inconnu",
                "lat": lat,
                "lon": lon,
                "battery_pct": pct,
                "range_km": meters_to_km(item.get("current_range_meters")),
                "is_disabled": disabled,
                "is_reserved": reserved,
                "is_available": is_available(disabled, reserved),
                "battery_level": battery_level(pct),
                "last_reported": None if pd.isna(last_reported) else last_reported,
                "snapshot_ts": snapshot_ts,
            }
        )

    df = pd.DataFrame(rows, columns=VEHICLE_COLUMNS)
    if df.empty:
        return df
    df = df.sort_values("last_reported", na_position="first")
    df = df.drop_duplicates(subset="vehicle_id", keep="last")
    return df.reset_index(drop=True)


def transform_weather(payload: dict[str, Any], snapshot_ts: datetime | None = None) -> dict[str, Any]:
    """Extrait les mesures météo utiles de la réponse Open-Meteo."""
    current = (payload or {}).get("current") or {}

    def _num(key: str) -> float | None:
        try:
            return float(current[key])
        except (KeyError, TypeError, ValueError):
            return None

    return {
        "observed_at": current.get("time"),
        "temperature_c": _num("temperature_2m"),
        "humidity_pct": _num("relative_humidity_2m"),
        "precipitation_mm": _num("precipitation"),
        "wind_speed_kmh": _num("wind_speed_10m"),
        "snapshot_ts": snapshot_ts or datetime.now(timezone.utc),
    }


def compute_kpis(df: pd.DataFrame) -> dict[str, Any]:
    """Calcule les KPI du dashboard à partir du DataFrame nettoyé."""
    if df.empty:
        return {
            "total": 0, "available": 0, "avg_battery_pct": None, "critical": 0,
            "disabled": 0, "reserved": 0, "avg_range_km": None,
        }

    def _mean(column: str) -> float | None:
        value = df[column].mean()
        return None if pd.isna(value) else round(float(value), 1)

    return {
        "total": int(len(df)),
        "available": int(df["is_available"].sum()),
        "avg_battery_pct": _mean("battery_pct"),
        "critical": int((df["battery_level"] == "critique").sum()),
        "disabled": int(df["is_disabled"].sum()),
        "reserved": int(df["is_reserved"].sum()),
        "avg_range_km": _mean("range_km"),
    }
