"""Tests des métriques Prometheus du pipeline."""
from __future__ import annotations

from datetime import datetime, timezone

from backend.metrics import PipelineCollector

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)


class FakeResult:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class FakeConn:
    def __init__(self, latest, success):
        self.latest, self.success = latest, success

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql):
        return FakeResult(self.latest if "ORDER BY id" in sql else self.success)


class FakePool:
    def __init__(self, latest=None, success=None, fail=False):
        self.latest, self.success, self.fail = latest, success, fail

    def connection(self):
        if self.fail:
            raise RuntimeError("base indisponible")
        return FakeConn(self.latest, self.success)


def collect(pool):
    return {m.name: m.samples[0].value for m in PipelineCollector(lambda: pool).collect()}


def test_metrics_after_successful_run():
    values = collect(FakePool(("success", NOW, NOW, 4900), (NOW,)))
    assert values["mobility_database_up"] == 1
    assert values["mobility_last_ingestion_success"] == 1
    assert values["mobility_ingested_vehicles"] == 4900
    assert values["mobility_last_successful_ingestion_timestamp_seconds"] == NOW.timestamp()


def test_metrics_after_failed_run():
    values = collect(FakePool(("error", NOW, NOW, 0), (NOW,)))
    assert values["mobility_last_ingestion_success"] == 0
    assert "mobility_ingested_vehicles" not in values


def test_metrics_without_any_run():
    values = collect(FakePool(None, (None,)))
    assert values == {"mobility_database_up": 1}


def test_metrics_when_database_is_down():
    assert collect(FakePool(fail=True)) == {"mobility_database_up": 0}
