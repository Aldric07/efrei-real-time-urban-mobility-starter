#!/usr/bin/env bash
# Prépare l'instance EC2 « app-server » (Ubuntu 24.04) : Docker, dossier de déploiement, secrets.
# À lancer SUR le serveur, depuis la racine du dépôt cloné :
#   bash deploy/setup-app-server.sh <ton_utilisateur_dockerhub>
set -euo pipefail

DOCKERHUB_USER="${1:?Usage : bash deploy/setup-app-server.sh <utilisateur_dockerhub>}"
TARGET=/opt/urban-mobility

echo "== 1. Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
fi
sudo usermod -aG docker "$USER"

echo "== 2. Réglage système recommandé pour Cassandra"
echo 'vm.max_map_count=1048575' | sudo tee /etc/sysctl.d/99-cassandra.conf >/dev/null
sudo sysctl --system >/dev/null

echo "== 3. Dossier de déploiement $TARGET"
sudo mkdir -p "$TARGET"
sudo chown "$USER":"$USER" "$TARGET"
cp deploy/docker-compose.prod.yml "$TARGET"/
cp -r monitoring "$TARGET"/

echo "== 4. Secrets ($TARGET/.env, lisible par toi seul, jamais commité)"
if [ ! -f "$TARGET/.env" ]; then
  {
    echo "DOCKERHUB_USER=$DOCKERHUB_USER"
    echo "IMAGE_TAG=latest"
    echo "POSTGRES_USER=mobility"
    echo "POSTGRES_DB=mobility"
    echo "POSTGRES_PASSWORD=$(openssl rand -hex 16)"
    echo "GRAFANA_ADMIN_PASSWORD=$(openssl rand -hex 10)"
  } > "$TARGET/.env"
  chmod 600 "$TARGET/.env"
  echo "Fichier .env créé."
else
  echo "Le fichier .env existe déjà : conservé."
fi

echo
echo "Terminé. IP privée de ce serveur (à donner à Jenkins) :"
hostname -I | awk '{print $1}'
echo "Mot de passe Grafana (utilisateur admin) :  grep GRAFANA_ADMIN_PASSWORD $TARGET/.env"
echo "IMPORTANT : déconnecte-toi puis reconnecte-toi en SSH pour que le groupe docker soit pris en compte."
