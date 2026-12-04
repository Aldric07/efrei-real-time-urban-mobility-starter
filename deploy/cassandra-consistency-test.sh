#!/usr/bin/env bash
# Démonstration des niveaux de cohérence Cassandra ONE / QUORUM / ALL sur le cluster de 3 nœuds (RF = 3).
# À lancer SUR le app-server :  bash deploy/cassandra-consistency-test.sh
# Le script arrête temporairement cassandra-3, puis le redémarre.
set -uo pipefail

CQL() { sudo docker exec cassandra-1 cqlsh -e "$1" 2>&1; }
ok()  { echo "   -> OK : $1"; }
ko()  { echo "   -> ÉCHEC (attendu ou non) : $1"; }
run() {  # run <niveau> <requête> <libellé>
  local out
  if out=$(CQL "CONSISTENCY $1; $2") && ! grep -qiE "unavailable|NoHostAvailable|Error" <<<"$out"; then
    ok "$3 au niveau $1"
  else
    ko "$3 au niveau $1 — $(grep -iE 'Cannot achieve|Unavailable|Error' <<<"$out" | head -1)"
  fi
}
wait_status() {  # wait_status <DN|UN>
  for _ in $(seq 40); do
    n=$(sudo docker exec cassandra-1 nodetool status 2>/dev/null | grep -c "^$1 ")
    [ "$1" = "DN" ] && [ "$n" -ge 1 ] && return 0
    [ "$1" = "UN" ] && [ "$n" -ge 3 ] && return 0
    sleep 3
  done
  return 1
}

echo "=== 0. État du cluster"
sudo docker exec cassandra-1 nodetool status | sed 's/^/   /'

echo "=== 1. Keyspace de démonstration (3 réplicas)"
CQL "CREATE KEYSPACE IF NOT EXISTS consistency_demo WITH replication = {'class':'NetworkTopologyStrategy','dc1':3};
     CREATE TABLE IF NOT EXISTS consistency_demo.kv (k text PRIMARY KEY, v text);" >/dev/null

echo "=== 2. Les 3 nœuds sont UP"
run ALL    "INSERT INTO consistency_demo.kv (k, v) VALUES ('test', 'tous_les_noeuds');" "écriture"
run ALL    "SELECT * FROM consistency_demo.kv WHERE k = 'test';" "lecture"

echo "=== 3. On arrête cassandra-3 (1 nœud sur 3 en panne)"
sudo docker stop cassandra-3 >/dev/null
wait_status DN && echo "   cassandra-3 détecté DOWN"
run ONE    "SELECT * FROM consistency_demo.kv WHERE k = 'test';" "lecture"
run QUORUM "INSERT INTO consistency_demo.kv (k, v) VALUES ('test', 'un_noeud_en_panne');" "écriture"
run QUORUM "SELECT * FROM consistency_demo.kv WHERE k = 'test';" "lecture"
echo "   ALL exige les 3 réplicas : il doit échouer."
run ALL    "SELECT * FROM consistency_demo.kv WHERE k = 'test';" "lecture"

echo "=== 4. On redémarre cassandra-3"
sudo docker start cassandra-3 >/dev/null
wait_status UN && echo "   les 3 nœuds sont de nouveau UP"
sleep 10
run ALL    "SELECT * FROM consistency_demo.kv WHERE k = 'test';" "lecture"

echo "=== 5. Nettoyage"
CQL "DROP KEYSPACE consistency_demo;" >/dev/null
echo "Terminé. Résumé attendu : ONE et QUORUM passent avec 1 nœud en panne, ALL échoue, puis tout repasse."
