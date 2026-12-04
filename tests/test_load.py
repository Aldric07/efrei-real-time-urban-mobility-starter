from datetime import datetime, timezone

import pandas as pd
import pytest

from data_pipeline import load_cassandra, load_postgres
from data_pipeline.transform import compute_kpis, transform_vehicles

SNAP = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)


def raw(**overrides):
    base = {
        "bike_id": "v1", "vehicle_type_id": "dott_bicycle", "lat": 48.85, "lon": 2.35,
        "current_fuel_percent": 0.1, "current_range_meters": 4000,
        "is_disabled": False, "is_reserved": False, "last_reported": 1796378400,
    }
    base.update(overrides)
    return base


class FakeCursor:
    def __init__(self, log):
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        self.log.append(("execute", sql, params))

    def executemany(self, sql, rows):
        self.log.append(("executemany", sql, list(rows)))


class FakeConn:
    def __init__(self):
        self.log = []
        self.commits = 0

    def cursor(self):
        return FakeCursor(self.log)

    def commit(self):
        self.commits += 1


class FakeSession:
    def __init__(self):
        self.executed = []
        self.keyspace = None

    def execute(self, statement, params=None):
        self.executed.append((statement, params))

    def prepare(self, query):
        return query

    def set_keyspace(self, keyspace):
        self.keyspace = keyspace


# ---------- PostgreSQL ----------

def test_dataframe_to_records_replaces_nan_by_none():
    df = transform_vehicles([raw(current_fuel_percent=None, last_reported=None)], SNAP)
    record = load_postgres.dataframe_to_records(df)[0]
    assert record["battery_pct"] is None
    assert record["last_reported"] is None
    assert record["vehicle_id"] == "v1"


def test_dataframe_to_records_empty():
    assert load_postgres.dataframe_to_records(pd.DataFrame()) == []


def test_init_schema_runs_sql_file():
    conn = FakeConn()
    load_postgres.init_schema(conn)
    assert "CREATE TABLE IF NOT EXISTS vehicles_current" in conn.log[0][1]
    assert conn.commits == 1


def test_load_vehicles_upserts_then_deletes_stale():
    conn = FakeConn()
    df = transform_vehicles([raw(bike_id="a"), raw(bike_id="b")], SNAP)
    count = load_postgres.load_vehicles(conn, df, SNAP)
    assert count == 2
    kind, sql, rows = conn.log[0]
    assert kind == "executemany" and "ON CONFLICT (vehicle_id)" in sql and len(rows) == 2
    assert conn.log[1][1] == load_postgres.DELETE_STALE
    assert conn.log[1][2] == {"snapshot_ts": SNAP}
    assert conn.commits == 1


def test_load_vehicles_empty_only_deletes():
    conn = FakeConn()
    assert load_postgres.load_vehicles(conn, transform_vehicles([], SNAP), SNAP) == 0
    assert [entry[0] for entry in conn.log] == ["execute"]


def test_load_weather_and_record_run():
    conn = FakeConn()
    load_postgres.load_weather(conn, {"snapshot_ts": SNAP, "temperature_c": 6.1})
    load_postgres.record_run(conn, SNAP, "error", 0, "boom")
    assert conn.log[0][1] == load_postgres.INSERT_WEATHER
    assert conn.log[1][2] == (SNAP, "error", 0, "boom")
    assert conn.commits == 2


# ---------- Cassandra ----------

def test_schema_statements_use_keyspace_and_skip_comments():
    statements = load_cassandra.schema_statements("ks_test")
    assert len(statements) == 2
    assert all("ks_test." in s for s in statements)
    assert all(not s.startswith("--") for s in statements)


def test_init_schema_creates_keyspace_tables_and_selects_keyspace():
    session = FakeSession()
    load_cassandra.init_schema(session, "mobility", 3)
    assert "'replication_factor': 3" in session.executed[0][0]
    assert len(session.executed) == 3
    assert session.keyspace == "mobility"


def test_load_kpis():
    session = FakeSession()
    df = transform_vehicles([raw()], SNAP)
    load_cassandra.load_kpis(session, compute_kpis(df), {"temperature_c": 6.1}, SNAP)
    statement, params = session.executed[0]
    assert statement == load_cassandra.INSERT_KPI
    assert params[0] == SNAP.date() and params[2] == 1 and params[5] == 1 and params[-1] == 6.1


def test_history_rows_handle_missing_values():
    df = transform_vehicles([raw(current_fuel_percent=None, current_range_meters=None)], SNAP)
    row = load_cassandra.history_rows(df, SNAP)[0]
    assert row[0] == "v1" and row[1] == SNAP.date()
    assert row[5] is None and row[6] is None and row[8] is None
    assert row[7] is True


def test_load_vehicle_history(monkeypatch):
    calls = {}

    def fake_concurrent(session, statement, rows, concurrency, raise_on_first_error):
        calls["rows"] = rows
        return [(True, None) for _ in rows]

    import cassandra.concurrent
    monkeypatch.setattr(cassandra.concurrent, "execute_concurrent_with_args", fake_concurrent)
    df = transform_vehicles([raw(bike_id="a"), raw(bike_id="b")], SNAP)
    assert load_cassandra.load_vehicle_history(FakeSession(), df, SNAP) == 2
    assert len(calls["rows"]) == 2


def test_load_vehicle_history_empty():
    assert load_cassandra.load_vehicle_history(FakeSession(), transform_vehicles([], SNAP), SNAP) == 0
