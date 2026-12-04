"""Fonctions sans interface (testables) utilisées par le dashboard."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

PARIS_TZ = ZoneInfo("Europe/Paris")

LEVEL_COLORS = {"critique": "#d62728", "faible": "#ff7f0e", "correct": "#2ca02c"}
UNKNOWN_COLOR = "#7f7f7f"
LEVEL_ORDER = ["critique", "faible", "correct"]

AVAILABILITY_CHOICES = {"Tous": None, "Disponibles": True, "Indisponibles": False}


@dataclass
class DashboardFilters:
    battery_range: tuple[float, float] = (0, 100)
    range_km: tuple[float, float] = (0, 100)
    availability: str = "Tous"
    vehicle_type: str = "Tous"
    battery_level: str = "Tous"
    critical_only: bool = False

    def to_params(self) -> dict[str, Any]:
        """Traduit les choix de l'utilisateur en paramètres de l'API."""
        battery_min, battery_max = self.battery_range
        range_min, range_max = self.range_km
        params: dict[str, Any] = {
            "battery_min": battery_min if battery_min > 0 else None,
            # borne haute incluse pour 100 %, exclue sinon (l'API filtre battery_pct < battery_max)
            "battery_max": battery_max if battery_max < 100 else None,
            "range_min": range_min if range_min > 0 else None,
            "range_max": range_max if range_max < 100 else None,
            "available": AVAILABILITY_CHOICES.get(self.availability),
            "vehicle_type": None if self.vehicle_type == "Tous" else self.vehicle_type,
            "battery_level": None if self.battery_level == "Tous" else self.battery_level,
        }
        if self.critical_only:
            params["battery_max"] = 20
            params["battery_min"] = None
        return params


def battery_color(battery_level: str | None) -> str:
    return LEVEL_COLORS.get(battery_level or "", UNKNOWN_COLOR)


def format_timestamp(value: str | None) -> str:
    """Affiche une date ISO de l'API en heure de Paris."""
    if not value:
        return "aucune collecte"
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=ZoneInfo("UTC"))
    return moment.astimezone(PARIS_TZ).strftime("%d/%m/%Y %H:%M:%S")


def format_number(value: Any, suffix: str = "") -> str:
    if value is None or (isinstance(value, float) and value != value):  # None ou NaN
        return "n/d"
    if isinstance(value, float):
        return f"{value:.1f}{suffix}"
    return f"{value}{suffix}"


def vehicles_dataframe(vehicles: list[dict[str, Any]] | None) -> pd.DataFrame:
    columns = ["vehicle_id", "vehicle_type", "lat", "lon", "battery_pct", "range_km",
               "is_available", "is_disabled", "is_reserved", "battery_level", "last_reported"]
    return pd.DataFrame(vehicles or [], columns=columns)


def history_dataframe(points: list[dict[str, Any]] | None) -> pd.DataFrame:
    df = pd.DataFrame(points or [], columns=["snapshot_ts", "avg_battery_pct", "critical", "total"])
    if not df.empty:
        df["snapshot_ts"] = pd.to_datetime(df["snapshot_ts"], utc=True).dt.tz_convert(PARIS_TZ)
    return df


def level_for_bin(bin_start: int) -> str:
    """Niveau de batterie d'une tranche de 10 % (0-10 et 10-20 sont critiques, etc.)."""
    if bin_start < 20:
        return "critique"
    if bin_start < 40:
        return "faible"
    return "correct"


def battery_bins_dataframe(bins: list[dict[str, Any]] | None) -> pd.DataFrame:
    df = pd.DataFrame(bins or [], columns=["bin_start", "count"])
    df["niveau"] = df["bin_start"].map(level_for_bin)
    return df


def level_counts(df: pd.DataFrame) -> pd.DataFrame:
    """Nombre de véhicules par niveau de batterie, dans l'ordre critique / faible / correct."""
    counts = df["battery_level"].value_counts().reindex(LEVEL_ORDER, fill_value=0)
    return counts.rename_axis("niveau").reset_index(name="véhicules")


def type_counts(df: pd.DataFrame) -> pd.DataFrame:
    return df["vehicle_type"].value_counts().rename_axis("type").reset_index(name="véhicules")


LEVEL_RGB = {"critique": [214, 39, 40], "faible": [255, 127, 14], "correct": [44, 160, 44]}
UNKNOWN_RGB = [127, 127, 127]


def battery_rgb(battery_level: str | None) -> list[int]:
    return LEVEL_RGB.get(battery_level or "", UNKNOWN_RGB)


def map_dataframe(vehicles: list[dict[str, Any]] | None) -> pd.DataFrame:
    """Données de la carte : une couleur par niveau de batterie, valeurs vides remplacées par None."""
    df = vehicles_dataframe(vehicles)
    df["color"] = df["battery_level"].map(battery_rgb) if not df.empty else []
    df["battery_label"] = df["battery_pct"].map(lambda v: format_number(v, " %"))
    df["range_label"] = df["range_km"].map(lambda v: format_number(v, " km"))
    return df.astype(object).where(df.notna(), None)


def vehicle_details(vehicle: dict[str, Any]) -> dict[str, str]:
    """Fiche affichée quand on clique sur un véhicule de la carte."""
    if vehicle.get("is_disabled"):
        status = "désactivé"
    elif vehicle.get("is_reserved"):
        status = "réservé"
    else:
        status = "disponible"
    return {
        "Identifiant": str(vehicle.get("vehicle_id")),
        "Type": str(vehicle.get("vehicle_type")),
        "Batterie": format_number(vehicle.get("battery_pct"), " %"),
        "Niveau": vehicle.get("battery_level") or "inconnu",
        "Autonomie": format_number(vehicle.get("range_km"), " km"),
        "Statut": status,
        "Position": f"{vehicle.get('lat')}, {vehicle.get('lon')}",
        "Dernière remontée": format_timestamp(vehicle.get("last_reported")),
    }
