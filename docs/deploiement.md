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

## Coûts

Les instances sont arrêtées (*Arrêter*, pas *Résilier*) quand elles ne servent pas. Les données restent sur les volumes Docker et les conteneurs redémarrent seuls.
