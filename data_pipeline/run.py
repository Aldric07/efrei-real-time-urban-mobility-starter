"""Point d'entrée du pipeline : extraction, transformation, chargement.

Lancement :
    python -m data_pipeline.run              # une seule collecte
    RUN_EVERY_SECONDS=300 python -m data_pipeline.run   # boucle toutes les 5 min
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable

from data_pipeline import load_cassandra, load_postgres
from data_pipeline.config import Settings
from data_pipeline.transform import compute_kpis, transform_vehicles, transform_weather
from starter.api.dott_api import get_vehicles
from starter.api.weather_api import WeatherAPIError, get_current_weather

logger = logging.getLogger("data_pipeline")


def extract(settings: Settings) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Récupère les véhicules et la météo. Une panne météo ne bloque pas la collecte."""
    vehicles = get_vehicles()
    try:
        weather = get_current_weather(settings.weather_latitude, settings.weather_longitude)
    except WeatherAPIError as exc:
        logger.warning("Météo indisponible : %s", exc)
        weather = {}
    return vehicles, weather


def run_once(settings: Settings, pg_conn, cass_session, now: Callable[[], datetime] | None = None) -> dict[str, Any]:
    """Exécute une collecte complète et renvoie un résumé."""
    snapshot_ts = (now or (lambda: datetime.now(timezone.utc)))()
    try:
        raw_vehicles, raw_weather = extract(settings)
        df = transform_vehicles(raw_vehicles, snapshot_ts)
        weather = transform_weather(raw_weather, snapshot_ts)
        kpis = compute_kpis(df)

        load_postgres.load_vehicles(pg_conn, df, snapshot_ts)
        load_postgres.load_weather(pg_conn, weather)
        load_cassandra.load_kpis(cass_session, kpis, weather, snapshot_ts)
        load_cassandra.load_vehicle_history(cass_session, df, snapshot_ts)
        load_postgres.record_run(pg_conn, snapshot_ts, "success", len(df))
    except Exception as exc:  # noqa: BLE001 - on trace toute erreur puis on continue
        logger.exception("Échec de la collecte")
        pg_conn.rollback()
        load_postgres.record_run(pg_conn, snapshot_ts, "error", 0, str(exc)[:500])
        return {"status": "error", "snapshot_ts": snapshot_ts, "error": str(exc)}

    logger.info(
        "Collecte OK : %s véhicules (bruts : %s), %s critiques",
        len(df), len(raw_vehicles), kpis["critical"],
    )
    return {"status": "success", "snapshot_ts": snapshot_ts, "kpis": kpis, "raw_count": len(raw_vehicles)}


def connect(settings: Settings):  # pragma: no cover - nécessite de vraies bases
    import psycopg
    from cassandra.cluster import Cluster

    pg_conn = psycopg.connect(settings.postgres_dsn)
    load_postgres.init_schema(pg_conn)
    cluster = Cluster(settings.cassandra_hosts, port=settings.cassandra_port)
    session = cluster.connect()
    load_cassandra.init_schema(session, settings.cassandra_keyspace, settings.cassandra_replication_factor)
    return pg_conn, cluster, session


def main() -> int:  # pragma: no cover - boucle de production
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings()
    pg_conn, cluster, session = connect(settings)
    try:
        while True:
            result = run_once(settings, pg_conn, session)
            if settings.run_every_seconds <= 0:
                return 0 if result["status"] == "success" else 1
            time.sleep(settings.run_every_seconds)
    finally:
        pg_conn.close()
        cluster.shutdown()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
