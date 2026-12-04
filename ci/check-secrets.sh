#!/usr/bin/env bash
# Contrôle rapide : aucun secret ne doit être versionné. À lancer depuis la racine du dépôt.
set -u
fail=0

echo "== Fichiers sensibles suivis par git"
if git ls-files | grep -E '(^|/)\.env$|\.pem$|id_rsa|id_ed25519|deploy_key|\.key$'; then
  echo "ATTENTION : fichier sensible versionné"; fail=1
else
  echo "aucun"
fi

echo "== Motifs de secrets dans le code et la configuration"
PATTERNS='squ_[0-9a-f]{20,}|dckr_pat_[A-Za-z0-9_-]{10,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|BEGIN (OPENSSH|RSA|EC) PRIVATE KEY|password\s*[:=]\s*["'"'"'][^"'"'"'$ ]{6,}'
if git grep -nIE "$PATTERNS" -- . ':!tests' ':!ci/check-secrets.sh' ':!docs'; then
  echo "ATTENTION : motif de secret trouvé"; fail=1
else
  echo "aucun"
fi

echo "== .env ignoré par git"
git check-ignore -q .env && echo "oui" || { echo "NON : ajouter .env au .gitignore"; fail=1; }

exit $fail
