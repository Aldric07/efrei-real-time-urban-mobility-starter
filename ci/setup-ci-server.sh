#!/usr/bin/env bash
# Prépare une instance EC2 Ubuntu 24.04 pour Jenkins + SonarQube.
# À lancer SUR le serveur CI, depuis la racine du dépôt cloné :  bash ci/setup-ci-server.sh
set -euo pipefail

echo "== 1. Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
fi
sudo usermod -aG docker "$USER"

echo "== 2. Réglages système demandés par SonarQube (Elasticsearch)"
sudo tee /etc/sysctl.d/99-sonarqube.conf >/dev/null <<'SYS'
vm.max_map_count=524288
fs.file-max=131072
SYS
sudo sysctl --system >/dev/null

echo "== 3. Fichier ci/.env (secrets locaux, jamais commités)"
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  printf 'DOCKER_GID=%s\nSONAR_DB_PASSWORD=%s\n' \
    "$(getent group docker | cut -d: -f3)" "$(openssl rand -hex 16)" > .env
  chmod 600 .env
fi

echo "== 4. Lancement de Jenkins et SonarQube"
sudo docker compose up -d --build
echo
echo "Jenkins   : http://<IP_PUBLIQUE>:8080"
echo "SonarQube : http://<IP_PUBLIQUE>:9000  (1re connexion admin/admin)"
echo "Mot de passe initial Jenkins :"
sleep 20
sudo docker exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword || echo "(relance dans 1 minute : sudo docker exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword)"
