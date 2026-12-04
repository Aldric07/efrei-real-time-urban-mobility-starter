"""Requêtes de lecture pour l'API (PostgreSQL pour l'état courant, Cassandra pour l'historique).

Toutes les requêtes SQL sont statiques : les filtres optionnels sont passés en
paramètres (une valeur NULL désactive le filtre). Aucune concaténation de chaînes,
donc pas de risque d'injection SQL.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

VEHICLE_FIELDS = (
    "vehicle_id, vehicle_type, lat, lon, battery_pct, range_km, is_disabled, "
    "is_reserved, is_available, battery_level, last_reported, snapshot_ts"
)

FILTER_CLAUSE = """
WHERE (%(battery_min)s::real IS NULL OR battery_pct >= %(battery_min)s::real)
  AND (%(battery_max)s::real IS NULL OR battery_pct <  %(battery_max)s::real)
  AND (%(range_min)s::real IS NULL OR range_km >= %(range_min)s::real)
  AND (%(range_max)s::real IS NULL OR range_km <= %(range_max)s::real)
  AND (%(available)s::boolean IS NULL OR is_available = %(available)s::boolean)
  AND (%(vehicle_type)s::text IS NULL OR vehicle_type = %(vehicle_type)s::text)
  AND (%(battery_level)s::text IS NULL OR battery_level = %(battery_level)s::text)
"""

VEHICLES_SQL = (
    f"SELECT {VEHICLE_FIELDS} FROM vehicles_current {FILTER_CLAUSE} "
    "ORDER BY battery_pct ASC NULLS LAST, vehicle_id LIMIT %(limit)s"
)

VEHICLE_BY_ID_SQL = f"SELECT {VEHICLE_FIELDS} FROM vehicles_current WHERE vehicle_id = %(vehicle_id)s"

KPIS_SQL = f"""
SELECT count(*)                                        AS total,
       count(*) FILTER (WHERE is_available)            AS available,
       round(avg(battery_pct)::numeric, 1)::float      AS avg_battery_pct,
       count(*) FILTER (WHERE battery_level = 'critique') AS critical,
       count(*) FILTER (WHERE is_disabled)             AS disabled,
       count(*) FILTER (WHERE is_reserved)             AS reserved,
       round(avg(range_km)::numeric, 1)::float         AS avg_range_km
FROM vehicles_current {FILTER_CLAUSE}
"""

BATTERY_BINS_SQL = f"""
SELECT (LEAST(floor(battery_pct / 10), 9) * 10)::int AS bin_start, count(*) AS count
FROM vehicles_current {FILTER_CLAUSE} AND battery_pct IS NOT NULL
GROUP BY bin_start ORDER BY bin_start
"""

RANGE_BINS_SQL = f"""
SELECT (floor(range_km / 5) * 5)::int AS bin_start, count(*) AS count
FROM vehicles_current {FILTER_CLAUSE} AND range_km IS NOT NULL
GROUP BY bin_start ORDER BY bin_start
"""

STATUS_SQL = f"""
SELECT CASE WHEN is_disabled THEN 'désactivé'
            WHEN is_reserved THEN 'réservé'
            ELSE 'disponible' END AS status,
       count(*) AS count
FROM vehicles_current {FILTER_CLAUSE}
GROUP BY status ORDER BY status
"""

VEHICLE_TYPES_SQL = "SELECT DISTINCT vehicle_type FROM vehicles_current ORDER BY vehicle_type"

LAST_INGESTION_SQL = """
SELECT snapshot_ts, finished_at, vehicles_count
FROM ingestion_runs WHERE status = 'success'
ORDER BY snapshot_ts DESC LIMIT 1
"""

LATEST_WEATHER_SQL = """
SELECT snapshot_ts, observed_at, temperature_c, humidity_pct, precipitation_mm, wind_speed_kmh
FROM weather_observations ORDER BY snapshot_ts DESC LIMIT 1
"""

HISTORY_CQL = (
    "SELECT snapshot_ts, total, available, avg_battery_pct, critical, disabled, "
    "reserved, avg_range_km, temperature_c FROM kpi_snapshots_by_day "
    "WHERE snapshot_day = %s AND snapshot_ts >= %s AND snapshot_ts <= %s"
)

MAX_HISTORY_DAYS = 31


@dataclass
class VehicleFilters:
    battery_min: float | None = None
    battery_max: float | None = None
    range_min: float | None = None
    range_max: float | None = None
    available: bool | None = None
    vehicle_type: str | None = None
    battery_level: str | None = None

    def params(self, **extra: Any) -> dict[str, Any]:
        return {**asdict(self), **extra}


def _fetch_all(conn, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params or {})
        return cur.fetchall()


def _fetch_one(conn, sql: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params or {})
        return cur.fetchone()


def fetch_vehicles(conn, filters: VehicleFilters, limit: int) -> list[dict[str, Any]]:
    return _fetch_all(conn, VEHICLES_SQL, filters.params(limit=limit))


def fetch_vehicle(conn, vehicle_id: str) -> dict[str, Any] | None:
    return _fetch_one(conn, VEHICLE_BY_ID_SQL, {"vehicle_id": vehicle_id})


def fetch_kpis(conn, filters: VehicleFilters) -> dict[str, Any]:
    kpis = _fetch_one(conn, KPIS_SQL, filters.params()) or {}
    last = _fetch_one(conn, LAST_INGESTION_SQL)
    weather = _fetch_one(conn, LATEST_WEATHER_SQL)
    return {
        **kpis,
        "last_ingestion": last["snapshot_ts"] if last else None,
        "temperature_c": weather["temperature_c"] if weather else None,
    }


def fetch_battery_distribution(conn, filters: VehicleFilters) -> list[dict[str, Any]]:
    return _fetch_all(conn, BATTERY_BINS_SQL, filters.params())


def fetch_range_distribution(conn, filters: VehicleFilters) -> list[dict[str, Any]]:
    return _fetch_all(conn, RANGE_BINS_SQL, filters.params())


def fetch_status_distribution(conn, filters: VehicleFilters) -> list[dict[str, Any]]:
    return _fetch_all(conn, STATUS_SQL, filters.params())


def fetch_vehicle_types(conn) -> list[str]:
    return [row["vehicle_type"] for row in _fetch_all(conn, VEHICLE_TYPES_SQL)]


def fetch_last_ingestion(conn) -> dict[str, Any] | None:
    return _fetch_one(conn, LAST_INGESTION_SQL)


def fetch_latest_weather(conn) -> dict[str, Any] | None:
    return _fetch_one(conn, LATEST_WEATHER_SQL)


def days_between(start: date, end: date) -> list[date]:
    """Liste des jours (partitions Cassandra) à lire, bornée à MAX_HISTORY_DAYS."""
    if end < start:
        raise ValueError("La date de fin doit être postérieure à la date de début.")
    if (end - start).days + 1 > MAX_HISTORY_DAYS:
        raise ValueError(f"Période limitée à {MAX_HISTORY_DAYS} jours.")
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def fetch_history(session, start: date, end: date) -> list[dict[str, Any]]:
    """Lit les KPI historisés, jour par jour, et les renvoie du plus ancien au plus récent."""
    begin = datetime.combine(start, time.min, tzinfo=timezone.utc)
    finish = datetime.combine(end, time.max, tzinfo=timezone.utc)
    points: list[dict[str, Any]] = []
    for day in days_between(start, end):
        for row in session.execute(HISTORY_CQL, (day, begin, finish)):
            points.append(row._asdict())
    return sorted(points, key=lambda point: point["snapshot_ts"])


def check_postgres(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("SELECT 1")


def check_cassandra(session) -> None:
    session.execute("SELECT release_version FROM system.local")
