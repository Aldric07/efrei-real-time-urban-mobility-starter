from contextlib import contextmanager
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend import repository as repo

SNAP = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)

VEHICLE = {
    "vehicle_id": "v1", "vehicle_type": "dott_bicycle", "lat": 48.85, "lon": 2.35,
    "battery_pct": 12.0, "range_km": 5.5, "is_disabled": False, "is_reserved": False,
    "is_available": True, "battery_level": "critique", "last_reported": SNAP, "snapshot_ts": SNAP,
}


class FakeConn:
    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql):
        return None


class FakePool:
    def __init__(self, fail=False):
        self.fail = fail

    @contextmanager
    def connection(self):
        if self.fail:
            raise RuntimeError("postgres down")
        yield FakeConn()


class FakeSession:
    def __init__(self, fail=False):
        self.fail = fail

    def execute(self, *args):
        if self.fail:
            raise RuntimeError("cassandra down")
        return []


@pytest.fixture
def client(monkeypatch):
    main.app.dependency_overrides[main.get_pg] = lambda: object()
    main.app.dependency_overrides[main.get_cassandra] = lambda: FakeSession()
    main.app.state.pg_pool = FakePool()
    main.app.state.cass_session = FakeSession()
    # Les bases ne sont pas ouvertes pendant les tests : on n'exécute pas le lifespan.
    with TestClient(main.app, raise_server_exceptions=False) as test_client:
        yield test_client
    main.app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def no_lifespan(monkeypatch):
    @__import__("contextlib").asynccontextmanager
    async def empty(app):
        yield

    monkeypatch.setattr(main.app.router, "lifespan_context", empty)


def test_health_ok(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "postgres": "ok", "cassandra": "ok"}


def test_health_degraded(client):
    main.app.state.pg_pool = FakePool(fail=True)
    main.app.state.cass_session = FakeSession(fail=True)
    response = client.get("/api/health")
    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
    assert response.json()["postgres"] == "error"
    assert response.json()["cassandra"] == "error"


def test_kpis_with_filters(client, monkeypatch):
    seen = {}

    def fake_kpis(conn, filters):
        seen["filters"] = filters
        return {"total": 5, "available": 4, "avg_battery_pct": 50.0, "critical": 1, "disabled": 0,
                "reserved": 1, "avg_range_km": 30.0, "last_ingestion": SNAP, "temperature_c": 6.1}

    monkeypatch.setattr(repo, "fetch_kpis", fake_kpis)
    response = client.get("/api/kpis?battery_max=20&available=true&vehicle_type=dott_bicycle")
    assert response.status_code == 200
    assert response.json()["critical"] == 1
    assert seen["filters"] == repo.VehicleFilters(battery_max=20, available=True, vehicle_type="dott_bicycle")


def test_vehicles_list_and_limit(client, monkeypatch):
    seen = {}

    def fake_vehicles(conn, filters, limit):
        seen["limit"] = limit
        return [VEHICLE]

    monkeypatch.setattr(repo, "fetch_vehicles", fake_vehicles)
    response = client.get("/api/vehicles?battery_level=critique&limit=10")
    assert response.status_code == 200
    assert response.json()[0]["vehicle_id"] == "v1"
    assert seen["limit"] == 10


@pytest.mark.parametrize("query", ["battery_max=150", "battery_level=vide", "limit=0", "range_min=-1"])
def test_invalid_parameters_are_rejected(client, query):
    assert client.get(f"/api/vehicles?{query}").status_code == 422


def test_vehicle_detail_and_404(client, monkeypatch):
    monkeypatch.setattr(repo, "fetch_vehicle", lambda conn, vid: VEHICLE if vid == "v1" else None)
    assert client.get("/api/vehicles/v1").json()["battery_level"] == "critique"
    assert client.get("/api/vehicles/inconnu").status_code == 404


def test_vehicle_types(client, monkeypatch):
    monkeypatch.setattr(repo, "fetch_vehicle_types", lambda conn: ["dott_bicycle"])
    assert client.get("/api/vehicle-types").json() == ["dott_bicycle"]


def test_distributions(client, monkeypatch):
    monkeypatch.setattr(repo, "fetch_battery_distribution", lambda c, f: [{"bin_start": 0, "count": 3}])
    monkeypatch.setattr(repo, "fetch_range_distribution", lambda c, f: [{"bin_start": 5, "count": 2}])
    monkeypatch.setattr(repo, "fetch_status_distribution", lambda c, f: [{"status": "disponible", "count": 9}])
    assert client.get("/api/stats/battery").json() == [{"bin_start": 0, "count": 3}]
    assert client.get("/api/stats/range").json() == [{"bin_start": 5, "count": 2}]
    assert client.get("/api/stats/status").json() == [{"status": "disponible", "count": 9}]


def test_history_defaults_to_today_and_validates(client, monkeypatch):
    seen = {}

    def fake_history(session, start, end):
        seen["range"] = (start, end)
        if end < start:
            raise ValueError("bad range")
        return [{"snapshot_ts": SNAP, "total": 5, "available": 5, "avg_battery_pct": 50.0, "critical": 1,
                 "disabled": 0, "reserved": 0, "avg_range_km": 30.0, "temperature_c": None}]

    monkeypatch.setattr(repo, "fetch_history", fake_history)
    response = client.get("/api/history")
    assert response.status_code == 200
    assert seen["range"][0] == seen["range"][1] == datetime.now(timezone.utc).date()
    assert client.get("/api/history?start=2026-12-04&end=2026-12-01").status_code == 422


def test_last_ingestion_and_weather(client, monkeypatch):
    monkeypatch.setattr(repo, "fetch_last_ingestion", lambda c: {"snapshot_ts": SNAP, "finished_at": SNAP, "vehicles_count": 5000})
    monkeypatch.setattr(repo, "fetch_latest_weather", lambda c: None)
    assert client.get("/api/ingestion/latest").json()["vehicles_count"] == 5000
    assert client.get("/api/weather/latest").status_code == 404


def test_missing_ingestion_and_weather_found(client, monkeypatch):
    monkeypatch.setattr(repo, "fetch_last_ingestion", lambda c: None)
    monkeypatch.setattr(repo, "fetch_latest_weather", lambda c: {
        "snapshot_ts": SNAP, "observed_at": "2026-12-04T11:00", "temperature_c": 6.1,
        "humidity_pct": 93.0, "precipitation_mm": 0.0, "wind_speed_kmh": 2.8})
    assert client.get("/api/ingestion/latest").status_code == 404
    assert client.get("/api/weather/latest").json()["temperature_c"] == 6.1


def test_unexpected_error_returns_clean_500(client, monkeypatch):
    def boom(conn):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(repo, "fetch_vehicle_types", boom)
    response = client.get("/api/vehicle-types")
    assert response.status_code == 500
    assert "secret" not in response.text


def test_metrics_endpoint(client):
    client.get("/api/health")
    assert "http_requests_total" in client.get("/metrics").text
