#!/usr/bin/env bash
# Configure SonarQube par son API : Quality Gate du projet, projet, webhook Jenkins, token.
# À lancer sur le serveur CI après le premier démarrage :  bash ci/sonar-setup.sh
set -euo pipefail
SONAR=${SONAR_URL:-http://localhost:9000}
PROJECT=urban-mobility
GATE="Urban Mobility"

read -rsp "Nouveau mot de passe admin SonarQube (12 caractères min.) : " NEWPASS; echo
# Au premier lancement le mot de passe est admin/admin : on le change.
curl -fs -u admin:admin -X POST "$SONAR/api/users/change_password" \
  --data-urlencode login=admin --data-urlencode previousPassword=admin \
  --data-urlencode password="$NEWPASS" >/dev/null && echo "Mot de passe admin changé." || echo "(mot de passe déjà changé)"
api() { curl -fsS -u "admin:$NEWPASS" -X POST "$SONAR/api/$1" "${@:2}"; }

echo "== Quality Gate \"$GATE\" : couverture >= 80 %, duplication < 3 % (code global)"
api qualitygates/create --data-urlencode name="$GATE" >/dev/null 2>&1 || true
api qualitygates/create_condition --data-urlencode gateName="$GATE" -d metric=coverage -d op=LT -d error=80 >/dev/null 2>&1 || true
api qualitygates/create_condition --data-urlencode gateName="$GATE" -d metric=duplicated_lines_density -d op=GT -d error=3 >/dev/null 2>&1 || true
api qualitygates/create_condition --data-urlencode gateName="$GATE" -d metric=new_coverage -d op=LT -d error=80 >/dev/null 2>&1 || true
api qualitygates/create_condition --data-urlencode gateName="$GATE" -d metric=new_duplicated_lines_density -d op=GT -d error=3 >/dev/null 2>&1 || true

echo "== Projet $PROJECT"
api projects/create -d project=$PROJECT --data-urlencode name="Real-Time Urban Mobility Intelligence" >/dev/null 2>&1 || true
api qualitygates/select --data-urlencode gateName="$GATE" -d projectKey=$PROJECT >/dev/null

echo "== Webhook vers Jenkins (pour le stage Quality Gate)"
api webhooks/create -d name=jenkins -d url=http://jenkins:8080/sonarqube-webhook/ >/dev/null 2>&1 || true

echo "== Token pour Jenkins (copie-le maintenant, il ne sera plus affiché)"
api user_tokens/generate -d name="jenkins-$(date +%s)" | python3 -c "import json,sys; print(json.load(sys.stdin)['token'])"
