"""Tests du dashboard : client API, fonctions d'aide et rendu de la page Streamlit."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import requests

from frontend import api_client
from frontend import helpers as h

APP_PATH = str(Path(__file__).resolve().parents[1] / "frontend" / "app.py")

VEHICLES = [
    {"vehicle_id": "v1", "vehicle_type": "dott_scooter", "lat": 48.85, "lon": 2.35, "battery_pct": 12.0,
     "range_km": 3.5, "is_available": True, "is_disabled": False, "is_reserved": False,
     "battery_level": "critique", "last_reported": "2026-12-04T10:00:00Z"},
    {"vehicle_id": "v2", "vehicle_type": "dott_bicycle", "lat": 48.86, "lon": 2.36, "battery_pct": 75.0,
     "range_km": None, "is_available": False, "is_disabled": True, "is_reserved": False,
     "battery_level": "correct", "last_reported": "2026-12-04T10:00:00Z"},
]


# --- client API -------------------------------------------------------------

class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code, self._payload, self.text = status_code, payload, text

    def json(self):
        return self._payload


def test_clean_params_drops_empty_values_and_lowercases_booleans():
    assert api_client.clean_params({"a": None, "b": "", "c": True, "d": False, "e": 5}) == {
        "c": "true", "d": "false", "e": 5}
    assert api_client.clean_params(None) == {}


def test_get_returns_json(monkeypatch):
    calls = {}

    def fake_get(url, params, timeout):
        calls.update(url=url, params=params, timeout=timeout)
        return FakeResponse(payload={"ok": 1})

    monkeypatch.setattr(api_client.requests, "get", fake_get)
    assert api_client.get("/api/kpis", {"available": True, "x": None}) == {"ok": 1}
    assert calls["url"].endswith("/api/kpis")
    assert calls["params"] == {"available": "true"}


def test_get_returns_none_on_404(monkeypatch):
    monkeypatch.setattr(api_client.requests, "get", lambda *a, **k: FakeResponse(404))
    assert api_client.get("/api/vehicles/x") is None


def test_get_raises_on_http_error(monkeypatch):
    monkeypatch.setattr(api_client.requests, "get", lambda *a, **k: FakeResponse(503, text="degraded"))
    with pytest.raises(api_client.ApiError, match="503"):
        api_client.get("/api/health")


def test_get_raises_when_api_unreachable(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(api_client.requests, "get", boom)
    with pytest.raises(api_client.ApiError, match="injoignable"):
        api_client.get("/api/kpis")


# --- filtres ------------------------------------------------------------------

def test_default_filters_send_nothing():
    assert all(v is None for v in h.DashboardFilters().to_params().values())


def test_filters_translate_user_choices():
    params = h.DashboardFilters((10, 80), (5, 30), "Disponibles", "dott_scooter", "faible").to_params()
    assert params == {"battery_min": 10, "battery_max": 80, "range_min": 5, "range_max": 30,
                      "available": True, "vehicle_type": "dott_scooter", "battery_level": "faible"}
    assert h.DashboardFilters(availability="Indisponibles").to_params()["available"] is False


def test_critical_only_forces_battery_below_20():
    params = h.DashboardFilters(battery_range=(50, 90), critical_only=True).to_params()
    assert params["battery_max"] == 20 and params["battery_min"] is None


# --- mise en forme ------------------------------------------------------------

def test_colors_and_levels():
    assert h.battery_color("critique") == "#d62728"
    assert h.battery_color(None) == h.UNKNOWN_COLOR
    assert h.battery_rgb("correct") == [44, 160, 44]
    assert h.battery_rgb("inconnu") == h.UNKNOWN_RGB
    assert [h.level_for_bin(b) for b in (0, 10, 20, 30, 40, 90)] == [
        "critique", "critique", "faible", "faible", "correct", "correct"]


def test_format_timestamp_converts_to_paris_time():
    assert h.format_timestamp("2026-12-04T10:00:00Z") == "04/12/2026 11:00:00"
    assert h.format_timestamp("2026-07-01T10:00:00") == "01/07/2026 12:00:00"  # sans fuseau = UTC
    assert h.format_timestamp(None) == "aucune collecte"


def test_format_number():
    assert h.format_number(None) == "n/d"
    assert h.format_number(53.456, " %") == "53.5 %"
    assert h.format_number(12) == "12"
    assert h.format_number(float("nan"), " km") == "n/d"


def test_dataframes_and_counts():
    df = h.vehicles_dataframe(VEHICLES)
    assert list(df["vehicle_id"]) == ["v1", "v2"]
    assert h.vehicles_dataframe(None).empty
    assert h.level_counts(df).to_dict("records") == [
        {"niveau": "critique", "véhicules": 1}, {"niveau": "faible", "véhicules": 0},
        {"niveau": "correct", "véhicules": 1}]
    assert set(h.type_counts(df)["type"]) == {"dott_scooter", "dott_bicycle"}

    bins = h.battery_bins_dataframe([{"bin_start": 10, "count": 4}, {"bin_start": 50, "count": 7}])
    assert list(bins["niveau"]) == ["critique", "correct"]
    assert h.battery_bins_dataframe(None).empty


def test_history_dataframe():
    df = h.history_dataframe([{"snapshot_ts": "2026-12-04T10:00:00Z", "avg_battery_pct": 50.0,
                               "critical": 3, "total": 10}])
    assert str(df["snapshot_ts"].dt.tz) == "Europe/Paris"
    assert df["snapshot_ts"].iloc[0].hour == 11
    assert h.history_dataframe([]).empty


def test_map_dataframe_adds_colors_and_replaces_nan():
    df = h.map_dataframe(VEHICLES)
    assert df["color"].iloc[0] == [214, 39, 40]
    assert df["battery_label"].iloc[0] == "12.0 %"
    assert df["range_label"].iloc[1] == "n/d"
    assert df["range_km"].iloc[1] is None
    assert h.map_dataframe([]).empty


@pytest.mark.parametrize("flags, status", [
    ({"is_disabled": True}, "désactivé"),
    ({"is_reserved": True}, "réservé"),
    ({}, "disponible"),
])
def test_vehicle_details(flags, status):
    details = h.vehicle_details({**VEHICLES[0], "is_disabled": False, "is_reserved": False, **flags})
    assert details["Statut"] == status
    assert details["Batterie"] == "12.0 %"
    assert details["Dernière remontée"] == "04/12/2026 11:00:00"
    assert h.vehicle_details({})["Niveau"] == "inconnu"


# --- page Streamlit (AppTest exécute app.py sans navigateur) -----------------

def fake_api(fail_on: str | None = None):
    responses = {
        "/api/vehicle-types": ["dott_bicycle", "dott_scooter"],
        "/api/kpis": {"total": 2, "available": 1, "avg_battery_pct": 43.5, "critical": 1, "disabled": 1,
                      "reserved": 0, "avg_range_km": 3.5, "temperature_c": 7.2,
                      "last_ingestion": "2026-12-04T10:00:00Z"},
        "/api/vehicles": VEHICLES,
        "/api/stats/battery": [{"bin_start": 10, "count": 1}, {"bin_start": 70, "count": 1}],
        "/api/stats/range": [{"bin_start": 0, "count": 1}],
        "/api/stats/status": [{"status": "disponible", "count": 1}, {"status": "désactivé", "count": 1}],
        "/api/history": [{"snapshot_ts": "2026-12-04T10:00:00Z", "avg_battery_pct": 43.5, "critical": 1, "total": 2}],
    }

    def get(path, params=None):
        if fail_on and path == fail_on:
            raise api_client.ApiError("API en panne")
        return responses.get(path)

    return get


def run_app(monkeypatch, get):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(api_client, "get", get)
    return AppTest.from_file(APP_PATH, default_timeout=30).run()


def test_dashboard_renders_kpis_charts_and_table(monkeypatch):
    at = run_app(monkeypatch, fake_api())
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Véhicules"] == "2"
    assert metrics["Batterie moyenne"] == "43.5 %"
    assert metrics["Température à Paris"] == "7.2 °C"
    assert "11:00:00" in at.caption[0].value
    assert len(at.dataframe) == 1


def test_dashboard_critical_toggle_reruns(monkeypatch):
    seen = []
    base = fake_api()

    def spy(path, params=None):
        seen.append((path, params))
        return base(path, params)

    at = run_app(monkeypatch, spy)
    at.toggle(key="critical_only").set_value(True).run()
    assert not at.exception
    assert any(path == "/api/kpis" and params["battery_max"] == 20 for path, params in seen)


def test_dashboard_without_history(monkeypatch):
    base = fake_api()
    at = run_app(monkeypatch, lambda path, params=None: [] if path == "/api/history" else base(path, params))
    assert not at.exception
    assert any("historique" in info.value for info in at.info)


def test_dashboard_shows_error_when_api_is_down(monkeypatch):
    at = run_app(monkeypatch, fake_api(fail_on="/api/vehicle-types"))
    assert "Impossible de joindre l'API" in at.error[0].value


def test_dashboard_shows_error_when_kpis_fail(monkeypatch):
    at = run_app(monkeypatch, fake_api(fail_on="/api/kpis"))
    assert "Impossible de joindre l'API" in at.error[0].value


def test_dashboard_keeps_kpis_when_charts_fail(monkeypatch):
    at = run_app(monkeypatch, fake_api(fail_on="/api/stats/battery"))
    assert not at.exception
    assert "Graphiques indisponibles" in at.warning[0].value
    assert len(at.metric) == 8


def test_dataframe_type():
    assert isinstance(h.vehicles_dataframe(VEHICLES), pd.DataFrame)
