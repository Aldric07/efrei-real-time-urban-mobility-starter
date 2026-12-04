"""Configuration du pipeline, lue dans les variables d'environnement (.env en local)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _split_hosts(value: str) -> list[str]:
    return [host.strip() for host in value.split(",") if host.strip()]


@dataclass(frozen=True)
class Settings:
    postgres_host: str = field(default_factory=lambda: os.getenv("POSTGRES_HOST", "localhost"))
    postgres_port: int = field(default_factory=lambda: int(os.getenv("POSTGRES_PORT", "5432")))
    postgres_user: str = field(default_factory=lambda: os.getenv("POSTGRES_USER", "mobility"))
    postgres_password: str = field(default_factory=lambda: os.getenv("POSTGRES_PASSWORD", ""))
    postgres_db: str = field(default_factory=lambda: os.getenv("POSTGRES_DB", "mobility"))
    cassandra_hosts: list[str] = field(
        default_factory=lambda: _split_hosts(os.getenv("CASSANDRA_HOSTS", "localhost"))
    )
    cassandra_port: int = field(default_factory=lambda: int(os.getenv("CASSANDRA_PORT", "9042")))
    cassandra_keyspace: str = field(default_factory=lambda: os.getenv("CASSANDRA_KEYSPACE", "mobility"))
    cassandra_replication_factor: int = field(
        default_factory=lambda: int(os.getenv("CASSANDRA_REPLICATION_FACTOR", "1"))
    )
    weather_latitude: float = field(default_factory=lambda: float(os.getenv("WEATHER_LATITUDE", "48.8566")))
    weather_longitude: float = field(default_factory=lambda: float(os.getenv("WEATHER_LONGITUDE", "2.3522")))
    run_every_seconds: int = field(default_factory=lambda: int(os.getenv("RUN_EVERY_SECONDS", "0")))

    @property
    def postgres_dsn(self) -> str:
        return (
            f"host={self.postgres_host} port={self.postgres_port} dbname={self.postgres_db} "
            f"user={self.postgres_user} password={self.postgres_password}"
        )
