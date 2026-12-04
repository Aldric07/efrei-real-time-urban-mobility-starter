# Architecture et choix techniques

## 1. Vue d'ensemble

```mermaid
flowchart LR
  subgraph Sources
    Dott[Dott GBFS<br/>free_bike_status]
    Meteo[Open-Meteo]
  end
  subgraph Pipeline
    ETL[ETL Python / Pandas<br/>toutes les 5 min]
  end
  subgraph Stockage
    PG[(PostgreSQL<br/>état courant)]
    C1[(Cassandra 1)]
    C2[(Cassandra 2)]
    C3[(Cassandra 3)]
  end
  subgraph Application
    API[API FastAPI]
    DASH[Dashboard Streamlit]
  end
  subgraph Supervision
    PROM[Prometheus]
    GRAF[Grafana]
    CAD[cAdvisor + node-exporter]
  end
  Dott --> ETL
  Meteo --> ETL
  ETL --> PG
  ETL --> C1
  C1 --- C2 --- C3
  PG --> API
  C1 --> API
  API --> DASH
  API -- /metrics --> PROM
  CAD --> PROM
  PROM --> GRAF
```

Flux CI/CD : GitHub → Jenkins (ci-server) → SonarQube → Docker Hub → app-server (SSH + Docker Compose).

## 2. Règles métier

| Notion | Définition |
|---|---|
| Batterie (%) | `current_fuel_percent × 100` (la source donne une valeur entre 0 et 1) |
| Autonomie (km) | `current_range_meters / 1000` |
| Véhicule disponible | `not is_disabled and not is_reserved` (règle simplifiée, pas une garantie commerciale) |
| Niveau de batterie | `critique` < 20 % ; `faible` de 20 % à moins de 40 % ; `correct` ≥ 40 % |
| Contrôle qualité | coordonnées dans Paris (lat 48,70–49,00 ; lon 2,10–2,60), doublons supprimés (on garde la remontée la plus récente), valeurs hors bornes écartées |

## 3. Pourquoi deux bases de données

- **PostgreSQL : l'état courant** (`vehicles_current`, `weather_observations`, `ingestion_runs`). Les requêtes de l'API sont filtrées et agrégées (batterie, autonomie, type, disponibilité) : le SQL relationnel convient. Chaque collecte remplace l'état précédent dans une seule transaction.
- **Cassandra : l'historique** (`kpi_snapshots_by_day`, `vehicle_history`). Écritures très nombreuses, lectures par clé de partition (jour, véhicule) : le modèle de Cassandra est conçu pour cela. Les partitions sont bornées par jour, et `vehicle_history` expire après 3 jours (TTL).

## 4. Cassandra : 3 nœuds, RF = 3

Le keyspace `mobility` est créé avec `NetworkTopologyStrategy {'dc1': 3}` : chaque donnée est copiée sur les 3 nœuds.

Avec RF = 3, un **QUORUM** correspond à 2 réplicas sur 3. Le script `deploy/cassandra-consistency-test.sh` montre le comportement quand un nœud est arrêté :

| Niveau | 3 nœuds UP | 1 nœud en panne | Explication |
|---|---|---|---|
| ONE | OK | OK | 1 réplica suffit |
| QUORUM | OK | OK | 2 réplicas sur 3 disponibles |
| ALL | OK | **échec** | exige les 3 réplicas (`Cannot achieve consistency level ALL`) |

Quand le nœud revient, tout repasse en OK (hinted handoff et read repair).

## 5. API

| Endpoint | Rôle |
|---|---|
| `GET /api/health` | état de l'API, de PostgreSQL et de Cassandra (503 si dégradé) |
| `GET /api/kpis` | totaux, disponibles, batterie moyenne, critiques, température… |
| `GET /api/vehicles`, `/api/vehicles/{id}` | liste filtrable et détail |
| `GET /api/stats/battery`, `/range`, `/status` | distributions |
| `GET /api/history?start&end` | historique des KPI (Cassandra) |
| `GET /api/ingestion/latest`, `/api/weather/latest` | dernière collecte, météo |
| `GET /metrics` | métriques Prometheus |

Filtres communs : `battery_min`, `battery_max`, `range_min`, `range_max`, `available`, `vehicle_type`, `battery_level`. Les requêtes SQL sont paramétrées (pas de concaténation de texte).

## 6. Monitoring

Prometheus collecte l'API (requêtes HTTP, latence, erreurs 5xx, **état du pipeline** et **date de dernière collecte réussie**, via `backend/metrics.py`), cAdvisor (CPU et mémoire de chaque conteneur, état des services) et node-exporter (machine). Le dashboard Grafana « Urban Mobility – supervision » est provisionné automatiquement et affiche 13 panneaux (dont « Nœuds Cassandra actifs (sur 3) »).

**Dashboard métier et monitoring technique** : le dashboard Streamlit (port 8501) répond à la question « où sont les véhicules à batterie faible ? » (données métier, lues via l'API). Grafana (port 3000) répond à « le système fonctionne-t-il ? » (disponibilité, latence, erreurs, conteneurs, dernière collecte, nœuds Cassandra). Les deux sont indépendants.

## 7. Déploiement : Docker Compose et non Kubernetes

Le déploiement est fait avec **Docker Compose sur AWS EC2**. L'enseignant a demandé de laisser de côté la partie Kubernetes, trop coûteuse en ressources sur AWS (écart par rapport au cahier des charges, à confirmer par écrit). Les manifestes du dossier `k8s/` ne sont donc pas déployés.

Conséquences assumées : pas de réparation automatique multi-machines ni de mise à l'échelle horizontale. Les conteneurs redémarrent seuls (`restart: unless-stopped`) et le cluster Cassandra assure la tolérance de panne des données. Pour passer à Kubernetes, les images Docker et les variables d'environnement actuelles seraient réutilisées telles quelles.

## 8. Choix du dashboard

Option Python : Streamlit + Pandas + Plotly + PyDeck. Toutes les données viennent de l'API FastAPI (variable `API_URL`) : aucune valeur n'est codée en dur dans l'interface.

## 9. Limites connues

- Les IP publiques des instances EC2 changent à chaque arrêt/démarrage (pas d'IP élastique, pour limiter les coûts).
- Une seule instance applicative : pas de haute disponibilité de l'API.
- Jenkins interroge GitHub toutes les 5 minutes (*Poll SCM*) plutôt que par webhook, pour ne pas exposer Jenkins sur Internet.
- La disponibilité d'un véhicule est une règle simplifiée.
