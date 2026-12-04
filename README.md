# Real-Time Urban Mobility Intelligence

Projet individuel EFREI – M2 DE2 – Intégration et déploiement continu.

Plateforme de supervision de la flotte de trottinettes et vélos électriques **Dott à Paris** : collecte des données publiques (GBFS + météo Open-Meteo), contrôle qualité, stockage PostgreSQL et Cassandra, API FastAPI, dashboard Streamlit, chaîne CI/CD Jenkins + SonarQube + Docker Hub, déploiement sur AWS et monitoring Prometheus + Grafana.

> Le sujet d'origine (starter kit) est conservé dans `starter/`. Le détail des choix techniques est dans [`docs/architecture.md`](docs/architecture.md), le déploiement dans [`docs/deploiement.md`](docs/deploiement.md).

## Architecture en bref
  
```mermaid
flowchart LR
  Dott[Dott GBFS] --> ETL
  Meteo[Open-Meteo] --> ETL
  ETL[ETL Python / Pandas] --> PG[(PostgreSQL<br/>état courant)]
  ETL --> CASS[(Cassandra x3, RF=3<br/>historique)]
  PG --> API[API FastAPI]
  CASS --> API
  API --> DASH[Dashboard Streamlit]
  API -- /metrics --> PROM[Prometheus]
  PROM --> GRAF[Grafana]
  GH[GitHub] --> JK[Jenkins] --> SQ[SonarQube]
  JK --> DH[Docker Hub] --> APP[app-server AWS<br/>Docker Compose]
```

| Dossier | Rôle |
|---|---|
| `data_pipeline/` | Extraction, transformation (Pandas), chargement PostgreSQL et Cassandra |
| `backend/` | API FastAPI (`/api/health`, `/api/kpis`, `/api/vehicles`, `/api/history`…) et métriques Prometheus |
| `frontend/` | Dashboard Streamlit (KPI, 7 graphiques, carte PyDeck, filtres) |
| `database/` | Schémas PostgreSQL et Cassandra |
| `tests/` | 117 tests (pytest), couverture ≈ 97 % |
| `deploy/` | Compose de production, installation du serveur, test des niveaux de cohérence Cassandra |
| `ci/` | Installation de Jenkins et SonarQube |
| `monitoring/` | Prometheus et dashboard Grafana |
| `Jenkinsfile`, `sonar-project.properties` | Pipeline CI/CD et analyse qualité |

## Démarrer en local (développement)

Prérequis : Python 3.10+, Docker.

```bash
git clone https://github.com/Aldric07/efrei-real-time-urban-mobility-starter.git
cd efrei-real-time-urban-mobility-starter
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r backend/requirements.txt -r data_pipeline/requirements.txt -r frontend/requirements-python.txt

cp .env.example .env            # puis remplacer les mots de passe par les vôtres
docker compose up -d            # PostgreSQL + Cassandra de développement
python -m data_pipeline.run     # une collecte
uvicorn backend.main:app --port 8000      # API : http://localhost:8000/docs
streamlit run frontend/app.py             # dashboard : http://localhost:8501
```

Toute l'application en conteneurs : `docker compose -f docker-compose.yml -f docker-compose.app.yml up -d --build`.

## Tests et qualité

```bash
pytest --cov --cov-report=term-missing
```

SonarQube contrôle un Quality Gate (couverture ≥ 80 %, duplication < 3 %) ; le périmètre et l'exclusion de `starter/main.py` sont expliqués dans `sonar-project.properties`.

## CI/CD

À chaque `git push` sur `dev`, Jenkins : installe les dépendances → lance les tests et la couverture → analyse avec SonarQube → attend le Quality Gate → construit les 3 images → les pousse sur Docker Hub → déploie sur l'instance `app-server` en SSH → vérifie `/api/health`.

## Sécurité

Aucun secret n'est versionné : `.env` est ignoré, les mots de passe du serveur sont générés à l'installation (`/opt/urban-mobility/.env`), et les jetons (Docker Hub, SonarQube, clé SSH de déploiement) sont stockés dans les *Credentials* de Jenkins. Les ports d'administration (SSH, Jenkins, SonarQube) ne sont ouverts qu'à l'adresse IP de l'auteur. Un script de contrôle est fourni : `bash ci/check-secrets.sh`.

## Sources de données

- Dott – GBFS : https://gbfs.api.ridedott.com/public/v2/paris/gbfs.json (flux `free_bike_status`)
- Open-Meteo : https://open-meteo.com/en/docs (licence et attribution respectées)
