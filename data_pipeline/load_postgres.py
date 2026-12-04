"""Chargement de l'état courant dans PostgreSQL."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

SCHEMA_FILE = Path(__file__).resolve().parents[1] / "database" / "postgres_schema.sql"

UPSERT_VEHICLE = """
INSERT INTO vehicles_current (
    vehicle_id, vehicle_type, lat, lon, battery_pct, range_km, is_disabled,
    is_reserved, is_available, battery_level, last_reported, snapshot_ts
) VALUES (
    %(vehicle_id)s, %(vehicle_type)s, %(lat)s, %(lon)s, %(battery_pct)s, %(range_km)s,
    %(is_disabled)s, %(is_reserved)s, %(is_available)s, %(battery_level)s,
    %(last_reported)s, %(snapshot_ts)s
)
ON CONFLICT (vehicle_id) DO UPDATE SET
    vehicle_type = EXCLUDED.vehicle_type, lat = EXCLUDED.lat, lon = EXCLUDED.lon,
    battery_pct = EXCLUDED.battery_pct, range_km = EXCLUDED.range_km,
    is_disabled = EXCLUDED.is_disabled, is_reserved = EXCLUDED.is_reserved,
    is_available = EXCLUDED.is_available, battery_level = EXCLUDED.battery_level,
    last_reported = EXCLUDED.last_reported, snapshot_ts = EXCLUDED.snapshot_ts
"""

DELETE_STALE = "DELETE FROM vehicles_current WHERE snapshot_ts < %(snapshot_ts)s"

INSERT_WEATHER = """
INSERT INTO weather_observations (
    snapshot_ts, observed_at, temperature_c, humidity_pct, precipitation_mm, wind_speed_kmh
) VALUES (
    %(snapshot_ts)s, %(observed_at)s, %(temperature_c)s, %(humidity_pct)s,
    %(precipitation_mm)s, %(wind_speed_kmh)s
)
ON CONFLICT (snapshot_ts) DO NOTHING
"""

INSERT_RUN = """
INSERT INTO ingestion_runs (snapshot_ts, status, vehicles_count, error)
VALUES (%s, %s, %s, %s)
"""


def dataframe_to_records(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Convertit le DataFrame en dictionnaires, avec None à la place de NaN/NaT."""
    if df.empty:
        return []
    clean = df.astype(object).where(df.notna(), None)
    return clean.to_dict(orient="records")


def init_schema(conn) -> None:
    """Crée les tables si elles n'existent pas."""
    with conn.cursor() as cur:
        cur.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    conn.commit()


def load_vehicles(conn, df: pd.DataFrame, snapshot_ts: datetime) -> int:
    """Remplace l'état courant par le dernier snapshot, en une seule transaction.

    Les véhicules absents du nouveau snapshot sont supprimés de l'état courant
    (leur historique reste dans Cassandra).
    """
    records = dataframe_to_records(df)
    with conn.cursor() as cur:
        if records:
            cur.executemany(UPSERT_VEHICLE, records)
        cur.execute(DELETE_STALE, {"snapshot_ts": snapshot_ts})
    conn.commit()
    return len(records)


def load_weather(conn, weather: dict[str, Any]) -> None:
    with conn.cursor() as cur:
        cur.execute(INSERT_WEATHER, weather)
    conn.commit()


def record_run(conn, snapshot_ts: datetime, status: str, vehicles_count: int, error: str | None = None) -> None:
    """Trace chaque exécution du pipeline (utile pour le dashboard et le monitoring)."""
    with conn.cursor() as cur:
        cur.execute(INSERT_RUN, (snapshot_ts, status, vehicles_count, error))
    conn.commit()
