from datetime import datetime, timezone

import pandas as pd
import pytest

from data_pipeline import transform as t

SNAP = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)


def vehicle(**overrides):
    base = {
        "bike_id": "v1",
        "vehicle_type_id": "dott_bicycle",
        "lat": 48.8566,
        "lon": 2.3522,
        "current_fuel_percent": 0.5,
        "current_range_meters": 25000,
        "is_disabled": False,
        "is_reserved": False,
        "last_reported": 1796378400,
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    "raw, expected",
    [(0.88, 88.0), (0.1, 10.0), (1, 100.0), (0, 0.0), (55, 55.0),
     (None, None), (-0.2, None), (150, None), ("abc", None), (True, None)],
)
def test_normalize_battery(raw, expected):
    assert t.normalize_battery(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [(67562, 67.56), (0, 0.0), (None, None), (-5, None), ("x", None), (False, None)],
)
def test_meters_to_km(raw, expected):
    assert t.meters_to_km(raw) == expected


@pytest.mark.parametrize(
    "pct, expected",
    [(0, "critique"), (19.9, "critique"), (20, "faible"), (39.9, "faible"),
     (40, "correct"), (100, "correct"), (None, None), (float("nan"), None)],
)
def test_battery_level(pct, expected):
    assert t.battery_level(pct) == expected


@pytest.mark.parametrize(
    "disabled, reserved, expected",
    [(False, False, True), (True, False, False), (False, True, False), (True, True, False)],
)
def test_is_available(disabled, reserved, expected):
    assert t.is_available(disabled, reserved) is expected


def test_transform_vehicles_nominal():
    df = t.transform_vehicles([vehicle()], SNAP)
    row = df.iloc[0]
    assert list(df.columns) == t.VEHICLE_COLUMNS
    assert row["battery_pct"] == 50.0
    assert row["range_km"] == 25.0
    assert row["battery_level"] == "correct"
    assert bool(row["is_available"]) is True
    assert row["snapshot_ts"] == SNAP
    assert row["last_reported"] == pd.Timestamp(1796378400, unit="s", tz="UTC")


def test_transform_vehicles_rejects_invalid_rows():
    raw = [
        vehicle(bike_id=None),                 # pas d'identifiant
        vehicle(bike_id="v2", lat="abc"),      # latitude invalide
        vehicle(bike_id="v3", lat=45.76, lon=4.83),  # hors Paris (Lyon)
        "pas un dict",
        vehicle(bike_id="ok"),
    ]
    df = t.transform_vehicles(raw, SNAP)
    assert df["vehicle_id"].tolist() == ["ok"]


def test_transform_vehicles_keeps_latest_duplicate():
    raw = [
        vehicle(bike_id="v1", current_fuel_percent=0.9, last_reported=1796378400),
        vehicle(bike_id="v1", current_fuel_percent=0.1, last_reported=1796378500),
    ]
    df = t.transform_vehicles(raw, SNAP)
    assert len(df) == 1
    assert df.iloc[0]["battery_pct"] == 10.0
    assert df.iloc[0]["battery_level"] == "critique"


def test_transform_vehicles_handles_flags_and_missing_values():
    raw = [vehicle(is_disabled="true", is_reserved=0, current_fuel_percent=None,
                   current_range_meters=None, last_reported=None, vehicle_type_id=None)]
    row = t.transform_vehicles(raw, SNAP).iloc[0]
    assert bool(row["is_disabled"]) is True
    assert bool(row["is_available"]) is False
    assert row["battery_pct"] is None or pd.isna(row["battery_pct"])
    assert row["battery_level"] is None
    assert row["vehicle_type"] == "inconnu"
    assert row["last_reported"] is None or pd.isna(row["last_reported"])


def test_transform_vehicles_empty():
    assert t.transform_vehicles([], SNAP).empty
    assert t.transform_vehicles(None, SNAP).empty


def test_transform_vehicles_default_snapshot_is_utc():
    df = t.transform_vehicles([vehicle()])
    assert df.iloc[0]["snapshot_ts"].tzinfo is not None


def test_transform_weather():
    payload = {"current": {"time": "2026-12-04T11:00", "temperature_2m": 6.1,
                           "relative_humidity_2m": 93, "precipitation": 0.0,
                           "wind_speed_10m": "bad"}}
    weather = t.transform_weather(payload, SNAP)
    assert weather["temperature_c"] == 6.1
    assert weather["humidity_pct"] == 93.0
    assert weather["wind_speed_kmh"] is None
    assert weather["snapshot_ts"] == SNAP


def test_transform_weather_missing_current():
    weather = t.transform_weather({})
    assert weather["temperature_c"] is None
    assert weather["observed_at"] is None


def test_compute_kpis():
    raw = [
        vehicle(bike_id="a", current_fuel_percent=0.1, current_range_meters=4000),
        vehicle(bike_id="b", current_fuel_percent=0.5, current_range_meters=30000, is_reserved=True),
        vehicle(bike_id="c", current_fuel_percent=0.9, current_range_meters=60000, is_disabled=True),
    ]
    kpis = t.compute_kpis(t.transform_vehicles(raw, SNAP))
    assert kpis == {
        "total": 3, "available": 1, "avg_battery_pct": 50.0, "critical": 1,
        "disabled": 1, "reserved": 1, "avg_range_km": 31.3,
    }


def test_compute_kpis_empty():
    kpis = t.compute_kpis(t.transform_vehicles([], SNAP))
    assert kpis["total"] == 0
    assert kpis["avg_battery_pct"] is None
