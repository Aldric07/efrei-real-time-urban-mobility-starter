"""API REST de la plateforme Urban Mobility (FastAPI).

Lancement en local :
    uvicorn backend.main:app --reload --port 8000
Documentation interactive : http://localhost:8000/docs
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from prometheus_client import REGISTRY
from prometheus_fastapi_instrumentator import Instrumentator

from backend import repository as repo
from backend.metrics import PipelineCollector
from backend.schemas import Bin, Health, HistoryPoint, Ingestion, Kpis, StatusCount, Vehicle, Weather
from data_pipeline.config import Settings

logger = logging.getLogger("backend")


@asynccontextmanager
async def lifespan(app: FastAPI):  # pragma: no cover - nécessite de vraies bases
    from cassandra.cluster import Cluster
    from psycopg_pool import ConnectionPool

    settings = Settings()
    app.state.pg_pool = ConnectionPool(settings.postgres_dsn, min_size=1, max_size=5, open=True)
    app.state.cass_cluster = Cluster(settings.cassandra_hosts, port=settings.cassandra_port)
    app.state.cass_session = app.state.cass_cluster.connect(settings.cassandra_keyspace)
    try:
        yield
    finally:
        app.state.pg_pool.close()
        app.state.cass_cluster.shutdown()


app = FastAPI(
    title="Urban Mobility API",
    description="KPI, véhicules et historique de la flotte Dott à Paris.",
    version="1.0.0",
    lifespan=lifespan,
)
Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)
REGISTRY.register(PipelineCollector(lambda: app.state.pg_pool))


def get_pg(request: Request):  # pragma: no cover - remplacé dans les tests
    with request.app.state.pg_pool.connection() as conn:
        yield conn


def get_cassandra(request: Request):  # pragma: no cover - remplacé dans les tests
    return request.app.state.cass_session


PgConn = Annotated[object, Depends(get_pg)]
CassSession = Annotated[object, Depends(get_cassandra)]


def get_filters(
    battery_min: Annotated[float | None, Query(ge=0, le=100, description="Batterie minimale (%)")] = None,
    battery_max: Annotated[float | None, Query(ge=0, le=100, description="Batterie maximale (%), exclue")] = None,
    range_min: Annotated[float | None, Query(ge=0, description="Autonomie minimale (km)")] = None,
    range_max: Annotated[float | None, Query(ge=0, description="Autonomie maximale (km)")] = None,
    available: Annotated[bool | None, Query(description="true = disponibles seulement")] = None,
    vehicle_type: Annotated[str | None, Query(description="Type de véhicule")] = None,
    battery_level: Annotated[
        Literal["critique", "faible", "correct"] | None, Query(description="Niveau de batterie")
    ] = None,
) -> repo.VehicleFilters:
    return repo.VehicleFilters(
        battery_min, battery_max, range_min, range_max, available, vehicle_type, battery_level
    )


Filters = Annotated[repo.VehicleFilters, Depends(get_filters)]


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Erreur inattendue sur %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Erreur interne du serveur."})


@app.get("/api/health", response_model=Health, tags=["santé"])
def health(request: Request) -> JSONResponse:
    """Vérifie l'accès à PostgreSQL et à Cassandra. 503 si l'un des deux est indisponible."""
    status = {"postgres": "ok", "cassandra": "ok"}
    try:
        with request.app.state.pg_pool.connection() as conn:
            repo.check_postgres(conn)
    except Exception:  # noqa: BLE001
        status["postgres"] = "error"
    try:
        repo.check_cassandra(request.app.state.cass_session)
    except Exception:  # noqa: BLE001
        status["cassandra"] = "error"
    healthy = all(value == "ok" for value in status.values())
    body = {"status": "ok" if healthy else "degraded", **status}
    return JSONResponse(status_code=200 if healthy else 503, content=body)


@app.get("/api/kpis", response_model=Kpis, tags=["indicateurs"])
def kpis(conn: PgConn, filters: Filters):
    """Les indicateurs du dashboard, calculés sur les véhicules qui respectent les filtres."""
    return repo.fetch_kpis(conn, filters)


@app.get("/api/vehicles", response_model=list[Vehicle], tags=["véhicules"])
def vehicles(conn: PgConn, filters: Filters, limit: Annotated[int, Query(ge=1, le=10000)] = 5000):
    """Véhicules courants filtrés, triés par batterie croissante (les plus critiques d'abord)."""
    return repo.fetch_vehicles(conn, filters, limit)


@app.get("/api/vehicles/{vehicle_id}", response_model=Vehicle, tags=["véhicules"])
def vehicle(conn: PgConn, vehicle_id: str):
    """Fiche détaillée d'un véhicule (pour le clic sur la carte)."""
    found = repo.fetch_vehicle(conn, vehicle_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Véhicule introuvable.")
    return found


@app.get("/api/vehicle-types", response_model=list[str], tags=["véhicules"])
def vehicle_types(conn: PgConn):
    """Types de véhicules présents (pour le filtre du dashboard)."""
    return repo.fetch_vehicle_types(conn)


@app.get("/api/stats/battery", response_model=list[Bin], tags=["graphiques"])
def battery_distribution(conn: PgConn, filters: Filters):
    """Répartition des niveaux de batterie par tranches de 10 %."""
    return repo.fetch_battery_distribution(conn, filters)


@app.get("/api/stats/range", response_model=list[Bin], tags=["graphiques"])
def range_distribution(conn: PgConn, filters: Filters):
    """Distribution des autonomies par tranches de 5 km."""
    return repo.fetch_range_distribution(conn, filters)


@app.get("/api/stats/status", response_model=list[StatusCount], tags=["graphiques"])
def status_distribution(conn: PgConn, filters: Filters):
    """Répartition des statuts : disponible, réservé, désactivé."""
    return repo.fetch_status_distribution(conn, filters)


@app.get("/api/history", response_model=list[HistoryPoint], tags=["graphiques"])
def history(
    session: CassSession,
    start: Annotated[date | None, Query(description="Premier jour (AAAA-MM-JJ), défaut : aujourd'hui")] = None,
    end: Annotated[date | None, Query(description="Dernier jour (AAAA-MM-JJ), défaut : aujourd'hui")] = None,
):
    """Évolution des KPI (batterie moyenne, véhicules critiques...) lue dans Cassandra."""
    today = datetime.now(timezone.utc).date()
    try:
        return repo.fetch_history(session, start or today, end or today)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/ingestion/latest", response_model=Ingestion, tags=["pipeline"])
def last_ingestion(conn: PgConn):
    """Date de la dernière collecte réussie."""
    found = repo.fetch_last_ingestion(conn)
    if found is None:
        raise HTTPException(status_code=404, detail="Aucune collecte réussie pour le moment.")
    return found


@app.get("/api/weather/latest", response_model=Weather, tags=["météo"])
def latest_weather(conn: PgConn):
    """Dernière observation météo enregistrée."""
    found = repo.fetch_latest_weather(conn)
    if found is None:
        raise HTTPException(status_code=404, detail="Aucune donnée météo pour le moment.")
    return found
