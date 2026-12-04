from collections import namedtuple
from datetime import date, datetime, timezone

import pytest

from backend import repository as repo

SNAP = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        self.conn.queries.append((sql, params))

    def fetchall(self):
        return self.conn.results.pop(0)

    def fetchone(self):
        rows = self.conn.results.pop(0)
        return rows[0] if rows else None


class FakeConn:
    """Renvoie, dans l'ordre, les résultats préparés pour chaque requête."""

    def __init__(self, *results):
        self.results = list(results)
        self.queries = []

    def cursor(self, row_factory=None):
        return FakeCursor(self)


def test_filters_params_include_extra_values():
    filters = repo.VehicleFilters(battery_max=20, available=True)
    params = filters.params(limit=10)
    assert params["battery_max"] == 20
    assert params["available"] is True
    assert params["vehicle_type"] is None
    assert params["limit"] == 10


def test_sql_is_static_and_parameterized():
    assert "%(battery_max)s" in repo.VEHICLES_SQL
    assert "%(limit)s" in repo.VEHICLES_SQL
    assert "{" not in repo.FILTER_CLAUSE


def test_fetch_vehicles_passes_filters():
    conn = FakeConn([{"vehicle_id": "a"}])
    rows = repo.fetch_vehicles(conn, repo.VehicleFilters(battery_max=20), 50)
    assert rows == [{"vehicle_id": "a"}]
    sql, params = conn.queries[0]
    assert sql == repo.VEHICLES_SQL
    assert params["battery_max"] == 20 and params["limit"] == 50


def test_fetch_vehicle_found_and_missing():
    assert repo.fetch_vehicle(FakeConn([{"vehicle_id": "a"}]), "a") == {"vehicle_id": "a"}
    assert repo.fetch_vehicle(FakeConn([]), "zzz") is None


def test_fetch_kpis_adds_last_ingestion_and_weather():
    conn = FakeConn(
        [{"total": 3, "critical": 1}],
        [{"snapshot_ts": SNAP}],
        [{"temperature_c": 6.1}],
    )
    kpis = repo.fetch_kpis(conn, repo.VehicleFilters())
    assert kpis == {"total": 3, "critical": 1, "last_ingestion": SNAP, "temperature_c": 6.1}


def test_fetch_kpis_without_ingestion_or_weather():
    kpis = repo.fetch_kpis(FakeConn([{"total": 0}], [], []), repo.VehicleFilters())
    assert kpis["last_ingestion"] is None
    assert kpis["temperature_c"] is None


@pytest.mark.parametrize(
    "function, sql",
    [
        (repo.fetch_battery_distribution, repo.BATTERY_BINS_SQL),
        (repo.fetch_range_distribution, repo.RANGE_BINS_SQL),
        (repo.fetch_status_distribution, repo.STATUS_SQL),
    ],
)
def test_distributions(function, sql):
    conn = FakeConn([{"bin_start": 0, "count": 2}])
    assert function(conn, repo.VehicleFilters()) == [{"bin_start": 0, "count": 2}]
    assert conn.queries[0][0] == sql


def test_fetch_vehicle_types():
    conn = FakeConn([{"vehicle_type": "dott_bicycle"}, {"vehicle_type": "dott_scooter"}])
    assert repo.fetch_vehicle_types(conn) == ["dott_bicycle", "dott_scooter"]


def test_fetch_last_ingestion_and_weather():
    assert repo.fetch_last_ingestion(FakeConn([{"snapshot_ts": SNAP}])) == {"snapshot_ts": SNAP}
    assert repo.fetch_latest_weather(FakeConn([])) is None


def test_days_between():
    assert repo.days_between(date(2026, 12, 1), date(2026, 12, 3)) == [
        date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)
    ]
    with pytest.raises(ValueError):
        repo.days_between(date(2026, 12, 3), date(2026, 12, 1))
    with pytest.raises(ValueError):
        repo.days_between(date(2026, 1, 1), date(2026, 3, 1))


Row = namedtuple("Row", ["snapshot_ts", "total"])


class FakeSession:
    def __init__(self, rows_by_day):
        self.rows_by_day = rows_by_day
        self.calls = []

    def execute(self, query, params=None):
        self.calls.append((query, params))
        if params is None:
            return []
        return self.rows_by_day.get(params[0], [])


def test_fetch_history_reads_each_day_and_sorts():
    day1, day2 = date(2026, 12, 3), date(2026, 12, 4)
    session = FakeSession({
        day1: [Row(datetime(2026, 12, 3, 23, 55), 10)],
        day2: [Row(datetime(2026, 12, 4, 10, 5), 12), Row(datetime(2026, 12, 4, 10, 0), 11)],
    })
    points = repo.fetch_history(session, day1, day2)
    assert [p["total"] for p in points] == [10, 11, 12]
    assert len(session.calls) == 2


def test_health_checks():
    conn = FakeConn()
    repo.check_postgres(conn)
    assert conn.queries == [("SELECT 1", None)]
    session = FakeSession({})
    repo.check_cassandra(session)
    assert "system.local" in session.calls[0][0]
