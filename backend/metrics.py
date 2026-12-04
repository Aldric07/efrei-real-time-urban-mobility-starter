"""Métriques Prometheus métier : état du pipeline et date de dernière ingestion.

Elles sont calculées à chaque scrape de /metrics à partir de la table ingestion_runs,
et s'ajoutent aux métriques HTTP (requêtes, latence, erreurs) de l'instrumentator.
"""
from __future__ import annotations

from typing import Any, Callable

from prometheus_client.core import GaugeMetricFamily

LATEST_RUN_SQL = """
SELECT status, snapshot_ts, finished_at, vehicles_count
FROM ingestion_runs ORDER BY id DESC LIMIT 1
"""
LAST_SUCCESS_SQL = "SELECT max(finished_at) FROM ingestion_runs WHERE status = 'success'"


class PipelineCollector:
    """Collecteur appelé par prometheus_client à chaque lecture de /metrics."""

    def __init__(self, get_pool: Callable[[], Any]):
        self._get_pool = get_pool

    def collect(self):
        up = GaugeMetricFamily("mobility_database_up", "1 si PostgreSQL répond à l'API")
        last_success = GaugeMetricFamily(
            "mobility_last_successful_ingestion_timestamp_seconds",
            "Date (epoch) de la dernière collecte réussie")
        last_status = GaugeMetricFamily(
            "mobility_last_ingestion_success", "1 si la dernière collecte a réussi, 0 sinon")
        vehicles = GaugeMetricFamily(
            "mobility_ingested_vehicles", "Nombre de véhicules de la dernière collecte réussie")
        try:
            with self._get_pool().connection() as conn:
                latest = conn.execute(LATEST_RUN_SQL).fetchone()
                success_ts = conn.execute(LAST_SUCCESS_SQL).fetchone()
        except Exception:  # noqa: BLE001 - une base absente ne doit pas casser /metrics
            up.add_metric([], 0)
            yield up
            return

        up.add_metric([], 1)
        yield up
        if latest:
            status, _snapshot, _finished, count = latest
            last_status.add_metric([], 1 if status == "success" else 0)
            yield last_status
            if status == "success":
                vehicles.add_metric([], count)
                yield vehicles
        if success_ts and success_ts[0]:
            last_success.add_metric([], success_ts[0].timestamp())
            yield last_success
