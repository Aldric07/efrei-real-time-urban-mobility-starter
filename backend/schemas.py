"""Modèles de réponse de l'API (ils apparaissent dans la documentation /docs)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class Health(BaseModel):
    status: str
    postgres: str
    cassandra: str


class Vehicle(BaseModel):
    vehicle_id: str
    vehicle_type: str
    lat: float
    lon: float
    battery_pct: float | None
    range_km: float | None
    is_disabled: bool
    is_reserved: bool
    is_available: bool
    battery_level: str | None
    last_reported: datetime | None
    snapshot_ts: datetime


class Kpis(BaseModel):
    total: int
    available: int
    avg_battery_pct: float | None
    critical: int
    disabled: int
    reserved: int
    avg_range_km: float | None
    last_ingestion: datetime | None
    temperature_c: float | None


class Bin(BaseModel):
    bin_start: int
    count: int


class StatusCount(BaseModel):
    status: str
    count: int


class HistoryPoint(BaseModel):
    snapshot_ts: datetime
    total: int | None
    available: int | None
    avg_battery_pct: float | None
    critical: int | None
    disabled: int | None
    reserved: int | None
    avg_range_km: float | None
    temperature_c: float | None


class Ingestion(BaseModel):
    snapshot_ts: datetime
    finished_at: datetime
    vehicles_count: int


class Weather(BaseModel):
    snapshot_ts: datetime
    observed_at: str | None
    temperature_c: float | None
    humidity_pct: float | None
    precipitation_mm: float | None
    wind_speed_kmh: float | None
