"""Historisation des snapshots dans Cassandra."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

SCHEMA_FILE = Path(__file__).resolve().parents[1] / "database" / "cassandra_schema.cql"

INSERT_KPI = """
INSERT INTO kpi_snapshots_by_day (
    snapshot_day, snapshot_ts, total, available, avg_battery_pct, critical,
    disabled, reserved, avg_range_km, temperature_c
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

INSERT_HISTORY = """
INSERT INTO vehicle_history (
    vehicle_id, snapshot_day, snapshot_ts, lat, lon, battery_pct, range_km,
    is_available, battery_level
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def schema_statements(keyspace: str) -> list[str]:
    """Lit le fichier .cql et renvoie ses instructions, sans les commentaires."""
    lines = [
        line for line in SCHEMA_FILE.read_text(encoding="utf-8").splitlines()
        if not line.strip().startswith("--")
    ]
    statements = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
    return [s.replace("mobility.", f"{keyspace}.") for s in statements]


def init_schema(session, keyspace: str, replication_factor: int) -> None:
    """Crée le keyspace (s'il n'existe pas encore) puis les tables."""
    session.execute(
        f"CREATE KEYSPACE IF NOT EXISTS {keyspace} WITH replication = "
        f"{{'class': 'SimpleStrategy', 'replication_factor': {int(replication_factor)}}}"
    )
    for statement in schema_statements(keyspace):
        session.execute(statement)
    session.set_keyspace(keyspace)


def _none_if_nan(value: Any) -> Any:
    return None if value is None or pd.isna(value) else value


def load_kpis(session, kpis: dict[str, Any], weather: dict[str, Any], snapshot_ts: datetime) -> None:
    statement = session.prepare(INSERT_KPI)
    session.execute(
        statement,
        (
            snapshot_ts.date(), snapshot_ts, kpis["total"], kpis["available"],
            kpis["avg_battery_pct"], kpis["critical"], kpis["disabled"],
            kpis["reserved"], kpis["avg_range_km"], weather.get("temperature_c"),
        ),
    )


def history_rows(df: pd.DataFrame, snapshot_ts: datetime) -> list[tuple]:
    day = snapshot_ts.date()
    return [
        (
            row.vehicle_id, day, snapshot_ts, row.lat, row.lon,
            _none_if_nan(row.battery_pct), _none_if_nan(row.range_km),
            bool(row.is_available), _none_if_nan(row.battery_level),
        )
        for row in df.itertuples(index=False)
    ]


def load_vehicle_history(session, df: pd.DataFrame, snapshot_ts: datetime, concurrency: int = 50) -> int:
    """Insère une ligne par véhicule, en parallèle (rapide même pour 5 000 véhicules)."""
    from cassandra.concurrent import execute_concurrent_with_args

    rows = history_rows(df, snapshot_ts)
    if not rows:
        return 0
    statement = session.prepare(INSERT_HISTORY)
    results = execute_concurrent_with_args(
        session, statement, rows, concurrency=concurrency, raise_on_first_error=True
    )
    return sum(1 for ok, _ in results if ok)
