# Déploiement sur AWS

Deux instances EC2 en région Europe (Paris, `eu-west-3`), Ubuntu 24.04, type `m7i-flex.large` (2 vCPU, 8 Go), disque gp3 de 30 Go.

| Instance | Contenu | Ports ouverts (source) |
|---|---|---|
| `ci-server` | Jenkins (8080) et SonarQube (9000) en conteneurs | 22, 8080, 9000 (IP de l'auteur) |
| `app-server` | PostgreSQL, 3 × Cassandra, ETL, API, dashboard, Prometheus, Grafana, cAdvisor, node-exporter | 22 (IP de l'auteur et IP privée de `ci-server`), 8000, 8501, 3000 (IP de l'auteur) |

## Installer le serveur CI

```bash
git clone -b dev https://github.com/Aldric07/efrei-real-time-urban-mobility-starter.git
cd efrei-real-time-urban-mobility-starter
bash ci/setup-ci-server.sh      # Docker, Jenkins, SonarQube
bash ci/sonar-setup.sh          # Quality Gate, projet, webhook, token
```

Dans Jenkins : plugins suggérés, puis identifiants `sonar-token` (Secret text), `dockerhub` (utilisateur + token) et `app-server-ssh` (clé privée de déploiement, **passphrase vide**) ; serveur SonarQube `sonarqube` (`http://sonarqube:9000`) ; outil `sonar-scanner` ; job Pipeline « urban-mobility » (Pipeline script from SCM, branche `*/dev`, Poll SCM `H/5 * * * *`).

## Installer le serveur d'application

```bash
git clone -b dev https://github.com/Aldric07/efrei-real-time-urban-mobility-starter.git
cd efrei-real-time-urban-mobility-starter
bash deploy/setup-app-server.sh <utilisateur_dockerhub>
```

Le script installe Docker, crée `/opt/urban-mobility` et génère `.env` avec des mots de passe aléatoires (PostgreSQL, Grafana). Ce fichier n'est jamais commité.

Ensuite, chaque build Jenkins réussi copie `deploy/docker-compose.prod.yml` et `monitoring/`, télécharge les images du tag construit et lance `docker compose up -d`.

## Vérifier

```bash
curl http://<IP_PUBLIQUE>:8000/api/health         # {"status":"ok","postgres":"ok","cassandra":"ok"}
bash deploy/cassandra-consistency-test.sh         # ONE / QUORUM / ALL
```

Dashboard : `http://<IP_PUBLIQUE>:8501` — Grafana : `http://<IP_PUBLIQUE>:3000` (utilisateur `admin`).

## Variables d'environnement

| Variable | Rôle | Où elle est définie |
|---|---|---|
| `DOCKERHUB_USER` | compte Docker Hub des images (`dyyam`) | `.env` du serveur |
| `IMAGE_TAG` | version déployée (`<n° build>-<commit>` ou `latest`) | passée par Jenkins |
| `POSTGRES_PASSWORD` | mot de passe PostgreSQL | `.env` du serveur (jamais commité) |
| `GRAFANA_ADMIN_PASSWORD` | mot de passe admin Grafana | `.env` du serveur |
| `CASSANDRA_HOSTS` | nœuds Cassandra joints par l'API/ETL | compose |
| `RUN_EVERY_SECONDS` | période de l'ETL (300 s) | compose |
| `API_URL` | URL de l'API lue par le dashboard | compose |

## Revenir à une version précédente (rollback)

Chaque build publie une image `dyyam/urban-mobility-{api,etl,dashboard}:<n° build>-<commit>` sur Docker Hub (https://hub.docker.com/u/dyyam). Sur `app-server` :

```bash
cd /opt/urban-mobility
IMAGE_TAG=12-abc1234 sudo -E docker compose -f docker-compose.prod.yml up -d   # exemple de tag précédent
curl http://localhost:8000/api/health
```

Un build Jenkins plus ancien peut aussi être relancé (*Rebuild*).

## Tests Cassandra (RF = 3, ONE / QUORUM / ALL)

Protocole : `bash deploy/cassandra-consistency-test.sh` (depuis la racine du dépôt, sur app-server). Scénarios : 1 cluster sain, 2 un nœud arrêté, 3 retour du nœud, 4 deux nœuds arrêtés, 5 convergence après retour. Le rapport (commandes, niveau de cohérence, état des nœuds, résultat, interprétation) est écrit dans `docs/cassandra-tests-results.md`.

## Coûts

Les instances sont arrêtées (*Arrêter*, pas *Résilier*) quand elles ne servent pas. Les données restent sur les volumes Docker et les conteneurs redémarrent seuls.
