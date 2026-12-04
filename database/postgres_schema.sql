-- PostgreSQL : état courant de la flotte (une ligne par véhicule) et référentiels.

CREATE TABLE IF NOT EXISTS vehicles_current (
    vehicle_id     TEXT PRIMARY KEY,
    vehicle_type   TEXT NOT NULL,
    lat            DOUBLE PRECISION NOT NULL,
    lon            DOUBLE PRECISION NOT NULL,
    battery_pct    REAL CHECK (battery_pct BETWEEN 0 AND 100),
    range_km       REAL CHECK (range_km >= 0),
    is_disabled    BOOLEAN NOT NULL,
    is_reserved    BOOLEAN NOT NULL,
    is_available   BOOLEAN NOT NULL,
    battery_level  TEXT,
    last_reported  TIMESTAMPTZ,
    snapshot_ts    TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vehicles_battery ON vehicles_current (battery_pct);

CREATE TABLE IF NOT EXISTS weather_observations (
    snapshot_ts       TIMESTAMPTZ PRIMARY KEY,
    observed_at       TEXT,
    temperature_c     REAL,
    humidity_pct      REAL,
    precipitation_mm  REAL,
    wind_speed_kmh    REAL
);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    id              SERIAL PRIMARY KEY,
    snapshot_ts     TIMESTAMPTZ NOT NULL,
    finished_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    status          TEXT NOT NULL,
    vehicles_count  INTEGER NOT NULL DEFAULT 0,
    error           TEXT
);
