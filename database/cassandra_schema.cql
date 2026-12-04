-- Cassandra : historique des snapshots.
-- Le keyspace est créé par le pipeline avec CASSANDRA_REPLICATION_FACTOR (1 en local).
-- En production (3 nœuds), crée-le à la main AVANT le premier lancement :
-- CREATE KEYSPACE IF NOT EXISTS mobility
--   WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': 3};

-- Série temporelle des KPI : une partition par jour, lignes triées du plus récent au plus ancien.
-- Sert aux graphiques "évolution de la batterie moyenne" et "évolution des véhicules critiques".
CREATE TABLE IF NOT EXISTS mobility.kpi_snapshots_by_day (
    snapshot_day     date,
    snapshot_ts      timestamp,
    total            int,
    available        int,
    avg_battery_pct  double,
    critical         int,
    disabled         int,
    reserved         int,
    avg_range_km     double,
    temperature_c    double,
    PRIMARY KEY ((snapshot_day), snapshot_ts)
) WITH CLUSTERING ORDER BY (snapshot_ts DESC);

-- Historique de chaque véhicule : une partition par véhicule et par jour (taille bornée).
-- Les lignes expirent après 3 jours (TTL) pour limiter le disque.
CREATE TABLE IF NOT EXISTS mobility.vehicle_history (
    vehicle_id     text,
    snapshot_day   date,
    snapshot_ts    timestamp,
    lat            double,
    lon            double,
    battery_pct    double,
    range_km       double,
    is_available   boolean,
    battery_level  text,
    PRIMARY KEY ((vehicle_id, snapshot_day), snapshot_ts)
) WITH CLUSTERING ORDER BY (snapshot_ts DESC)
  AND default_time_to_live = 259200;
