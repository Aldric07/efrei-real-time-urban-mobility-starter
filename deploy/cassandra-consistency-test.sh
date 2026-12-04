#!/usr/bin/env bash
# Scénarios de tests obligatoires Cassandra : réplication RF = 3 et niveaux de cohérence ONE / QUORUM / ALL.
# À lancer SUR le app-server, depuis la racine du dépôt :
#   bash deploy/cassandra-consistency-test.sh
# Le script arrête puis redémarre des nœuds. Il écrit un rapport (commandes, niveaux, état des nœuds,
# résultats, interprétation) dans docs/cassandra-tests-results.md.
set -uo pipefail

REPORT="docs/cassandra-tests-results.md"
mkdir -p docs
exec > >(tee "$REPORT") 2>&1

COORD=cassandra-1                     # nœud toujours actif : sert de coordinateur
CQL()  { sudo docker exec "${2:-$COORD}" cqlsh -e "$1" 2>&1; }
state() {
  sudo docker exec "$COORD" nodetool status 2>/dev/null | awk '/^(UN|DN|UJ|UL)/ {c[$1]++} END {printf "UN=%d DN=%d", c["UN"], c["DN"]}'
}
wait_nodes() {  # wait_nodes <nb_UN_attendus>
  for _ in $(seq 60); do
    n=$(sudo docker exec "$COORD" nodetool status 2>/dev/null | grep -c '^UN ')
    [ "$n" -eq "$1" ] && return 0
    sleep 3
  done
  return 1
}
cass_ready() {  # attend que cqlsh réponde sur un conteneur
  for _ in $(seq 40); do sudo docker exec "$1" cqlsh -e "describe keyspaces" >/dev/null 2>&1 && return 0; sleep 3; done
  return 1
}
step() {  # step <CL> <requête> <attendu: OK|ÉCHEC> <interprétation> [conteneur]
  local cl=$1 stmt=$2 expect=$3 why=$4 node=${5:-$COORD} out res val
  echo "- **Commande** : \`docker exec $node cqlsh -e \"CONSISTENCY $cl; $stmt\"\`"
  echo "  - Niveau de cohérence : **$cl** — état des nœuds : $(state)"
  out=$(CQL "CONSISTENCY $cl; $stmt" "$node")
  if grep -qiE "unavailable|NoHostAvailable|OperationTimedOut|Error" <<<"$out"; then res="ÉCHEC"; else res="OK"; fi
  val=$(awk '/^-+$/ {getline; gsub(/^ +| +$/, ""); print; exit}' <<<"$out")
  if [ "$res" = "OK" ]; then
    echo "  - Résultat obtenu : **OK**${val:+ — valeur lue : \`$val\`}"
  else
    echo "  - Résultat obtenu : **ÉCHEC** — $(grep -oE 'Cannot achieve consistency level [A-Z_]+|required_replicas[^}]*' <<<"$out" | head -1)"
  fi
  [ "$res" = "$expect" ] && echo "  - Attendu : $expect (conforme)" || echo "  - Attendu : $expect (**NON conforme**)"
  echo "  - Interprétation : $why"
  echo
}

echo "# Résultats des tests Cassandra (RF = 3, 3 nœuds)"
echo
echo "Exécuté le $(date '+%d/%m/%Y à %H:%M:%S') sur $(hostname)."
echo

echo "## 0. Topologie et réplication"
echo
echo "Keyspace de l'application :"
echo '```'
CQL "DESCRIBE KEYSPACE mobility;" | grep -m1 "CREATE KEYSPACE"
echo '```'
CQL "CREATE KEYSPACE IF NOT EXISTS consistency_demo WITH replication = {'class':'NetworkTopologyStrategy','dc1':3};
     CREATE TABLE IF NOT EXISTS consistency_demo.kv (k text PRIMARY KEY, v text);" >/dev/null
echo "Keyspace de test : \`consistency_demo\`, \`NetworkTopologyStrategy\`, \`dc1: 3\` (3 réplicas)."
echo
echo "Commande : \`nodetool status consistency_demo\`"
echo '```'
sudo docker exec "$COORD" nodetool status consistency_demo | sed -n '1,10p'
echo '```'
echo "Commande : \`nodetool getendpoints consistency_demo kv conv\` (nœuds qui détiennent une ligne)"
echo '```'
sudo docker exec "$COORD" nodetool getendpoints consistency_demo kv conv
echo '```'
echo
echo "**RF et niveau de cohérence.** Le facteur de réplication (RF = 3) dit sur combien de nœuds chaque donnée est copiée (choisi à la création du keyspace). Le niveau de cohérence (CL) dit combien de ces réplicas doivent répondre pour qu'une lecture ou une écriture soit validée (choisi à chaque requête). Avec RF = 3 : ONE = 1 réplica, QUORUM = 2, ALL = 3."
echo

echo "## Scénario 1 — cluster sain"
echo
for cl in ONE QUORUM ALL; do
  step "$cl" "INSERT INTO consistency_demo.kv (k, v) VALUES ('s1_$cl', 'ecrit_en_$cl');" OK "Les 3 nœuds répondent : tous les niveaux acceptent l'écriture."
  step "$cl" "SELECT v FROM consistency_demo.kv WHERE k = 's1_$cl';" OK "La valeur lue est celle écrite ; les niveaux se comportent de la même façon quand tout est disponible."
done

echo "## Scénario 2 — un nœud indisponible (cassandra-3 arrêté)"
echo
echo "Commande : \`docker stop cassandra-3\`"
sudo docker stop cassandra-3 >/dev/null
for _ in $(seq 40); do [ "$(sudo docker exec $COORD nodetool status 2>/dev/null | grep -c '^DN ')" -ge 1 ] && break; sleep 3; done
echo "État du cluster : $(state)"
echo
for cl in ONE QUORUM; do
  step "$cl" "INSERT INTO consistency_demo.kv (k, v) VALUES ('s2_$cl', 'noeud_en_panne');" OK "$cl exige $([ $cl = ONE ] && echo 1 || echo 2) réplica(s) : au moins 2 sont disponibles."
  step "$cl" "SELECT v FROM consistency_demo.kv WHERE k = 's2_$cl';" OK "Lecture possible avec $([ $cl = ONE ] && echo 1 || echo 2) réplica(s) sur les 2 disponibles."
done
step ALL "INSERT INTO consistency_demo.kv (k, v) VALUES ('s2_ALL', 'noeud_en_panne');" ÉCHEC "ALL exige les 3 réplicas : un seul manque et l'opération est refusée (niveau strict, peu tolérant aux pannes)."
step ALL "SELECT v FROM consistency_demo.kv WHERE k = 's1_ALL';" ÉCHEC "Même une lecture ALL échoue avec un réplica indisponible."

echo "## Scénario 5 (préparation) — écriture pendant la panne"
echo
step QUORUM "INSERT INTO consistency_demo.kv (k, v) VALUES ('conv', 'ecrit_pendant_la_panne');" OK "L'écriture réussit sur 2 réplicas ; le 3e (cassandra-3) ne la reçoit pas."

echo "## Scénario 3 — retour du nœud"
echo
echo "Commande : \`docker start cassandra-3\`"
sudo docker start cassandra-3 >/dev/null
wait_nodes 3 && echo "cassandra-3 a rejoint le cluster. État : $(state)" || echo "cassandra-3 n'est pas revenu à temps."
cass_ready cassandra-3 >/dev/null
echo
step ALL "SELECT v FROM consistency_demo.kv WHERE k = 's1_ALL';" OK "Le nœud est réintégré : ALL fonctionne de nouveau."

echo "## Scénario 5 — cohérence après retour"
echo
step ONE "SELECT v FROM consistency_demo.kv WHERE k = 'conv';" OK "Lecture par le nœud revenu (cassandra-3, 1 seul réplica interrogé) : peut rendre la valeur manquante tant que la réparation (hinted handoff) n'est pas terminée." cassandra-3
step ALL "SELECT v FROM consistency_demo.kv WHERE k = 'conv';" OK "ALL compare les 3 réplicas, renvoie la valeur la plus récente et répare le réplica en retard (read repair)."
step ONE "SELECT v FROM consistency_demo.kv WHERE k = 'conv';" OK "Après la lecture ALL, le nœud revenu a convergé : ONE renvoie aussi la dernière valeur." cassandra-3
echo "Les niveaux de cohérence ne remplacent pas une stratégie applicative de gestion des conflits : Cassandra résout par « dernière écriture gagnante » (horodatage), ce qui est adapté à nos snapshots horodatés."
echo

echo "## Scénario 4 — deux nœuds indisponibles (cassandra-2 et cassandra-3 arrêtés)"
echo
echo "Commande : \`docker stop cassandra-2 cassandra-3\`"
sudo docker stop cassandra-2 cassandra-3 >/dev/null
for _ in $(seq 40); do [ "$(sudo docker exec $COORD nodetool status 2>/dev/null | grep -c '^DN ')" -ge 2 ] && break; sleep 3; done
echo "État du cluster : $(state)"
echo
step ONE "INSERT INTO consistency_demo.kv (k, v) VALUES ('s4_ONE', 'un_seul_replica');" OK "Un seul réplica reste disponible : ONE suffit."
step ONE "SELECT v FROM consistency_demo.kv WHERE k = 's4_ONE';" OK "Lecture possible avec le dernier réplica."
step QUORUM "INSERT INTO consistency_demo.kv (k, v) VALUES ('s4_QUORUM', 'un_seul_replica');" ÉCHEC "QUORUM exige 2 réplicas sur 3 : il n'en reste qu'un, la majorité est perdue."
step QUORUM "SELECT v FROM consistency_demo.kv WHERE k = 's4_ONE';" ÉCHEC "La lecture QUORUM est refusée pour la même raison."
step ALL "SELECT v FROM consistency_demo.kv WHERE k = 's4_ONE';" ÉCHEC "ALL exige les 3 réplicas : impossible."

echo "## Retour à la normale"
echo
echo "Commande : \`docker start cassandra-2 cassandra-3\`"
sudo docker start cassandra-2 cassandra-3 >/dev/null
wait_nodes 3 && echo "Les 3 nœuds sont revenus. État : $(state)"
cass_ready cassandra-2 >/dev/null; cass_ready cassandra-3 >/dev/null
echo
step ALL "SELECT v FROM consistency_demo.kv WHERE k = 's4_ONE';" OK "Les données écrites avec un seul réplica sont revenues sur les 3 nœuds : ALL fonctionne."
CQL "DROP KEYSPACE consistency_demo;" >/dev/null
echo "Nettoyage : keyspace de test supprimé. Rapport enregistré dans $REPORT."
