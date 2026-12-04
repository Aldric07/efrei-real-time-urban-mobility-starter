from datetime import datetime, timezone

from data_pipeline import run
from data_pipeline.config import Settings
from starter.api.dott_api import GBFSError
from starter.api.weather_api import WeatherAPIError

SNAP = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)

VEHICLES = [
    {"bike_id": "a", "lat": 48.85, "lon": 2.35, "current_fuel_percent": 0.1,
     "current_range_meters": 4000, "is_disabled": False, "is_reserved": False},
    {"bike_id": "b", "lat": 48.86, "lon": 2.34, "current_fuel_percent": 0.8,
     "current_range_meters": 50000, "is_disabled": False, "is_reserved": True},
]
WEATHER = {"current": {"time": "2026-12-04T11:00", "temperature_2m": 6.1}}


class Recorder:
    """Remplace les modules de chargement et note les appels."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def _call(*args, **kwargs):
            self.calls.append((name, args))
        return _call


class FakeConn:
    def __init__(self):
        self.rollbacks = 0

    def rollback(self):
        self.rollbacks += 1


def patch_loaders(monkeypatch):
    pg, cass = Recorder(), Recorder()
    monkeypatch.setattr(run, "load_postgres", pg)
    monkeypatch.setattr(run, "load_cassandra", cass)
    return pg, cass


def test_run_once_success(monkeypatch):
    pg, cass = patch_loaders(monkeypatch)
    monkeypatch.setattr(run, "get_vehicles", lambda: VEHICLES)
    monkeypatch.setattr(run, "get_current_weather", lambda lat, lon: WEATHER)

    result = run.run_once(Settings(), FakeConn(), object(), now=lambda: SNAP)

    assert result["status"] == "success"
    assert result["kpis"]["total"] == 2
    assert result["kpis"]["critical"] == 1
    assert [c[0] for c in pg.calls] == ["load_vehicles", "load_weather", "record_run"]
    assert pg.calls[-1][1][1:] == (SNAP, "success", 2)
    assert [c[0] for c in cass.calls] == ["load_kpis", "load_vehicle_history"]


def test_run_once_weather_down_still_loads(monkeypatch):
    pg, _ = patch_loaders(monkeypatch)
    monkeypatch.setattr(run, "get_vehicles", lambda: VEHICLES)

    def broken_weather(lat, lon):
        raise WeatherAPIError("météo HS")

    monkeypatch.setattr(run, "get_current_weather", broken_weather)
    result = run.run_once(Settings(), FakeConn(), object(), now=lambda: SNAP)
    assert result["status"] == "success"
    weather_arg = pg.calls[1][1][1]
    assert weather_arg["temperature_c"] is None


def test_run_once_dott_down_records_error(monkeypatch):
    pg, cass = patch_loaders(monkeypatch)

    def broken_dott():
        raise GBFSError("Dott indisponible")

    monkeypatch.setattr(run, "get_vehicles", broken_dott)
    conn = FakeConn()
    result = run.run_once(Settings(), conn, object(), now=lambda: SNAP)
    assert result["status"] == "error"
    assert "Dott indisponible" in result["error"]
    assert conn.rollbacks == 1
    assert pg.calls == [("record_run", (conn, SNAP, "error", 0, "Dott indisponible"))]
    assert cass.calls == []


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("CASSANDRA_HOSTS", "c1, c2 ,c3")
    monkeypatch.setenv("POSTGRES_PASSWORD", "secret")
    monkeypatch.setenv("CASSANDRA_REPLICATION_FACTOR", "3")
    settings = Settings()
    assert settings.cassandra_hosts == ["c1", "c2", "c3"]
    assert settings.cassandra_replication_factor == 3
    assert "password=secret" in settings.postgres_dsn
