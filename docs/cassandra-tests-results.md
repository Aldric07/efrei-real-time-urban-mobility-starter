# Résultats des tests Cassandra (RF = 3, 3 nœuds)

Exécuté le 05/12/2026 à 09:49:49 sur ip-172-31-11-166.

## 0. Topologie et réplication

Keyspace de l'application :
```
CREATE KEYSPACE mobility WITH replication = {'class': 'NetworkTopologyStrategy', 'dc1': '3'}  AND durable_writes = true;
```
Keyspace de test : `consistency_demo`, `NetworkTopologyStrategy`, `dc1: 3` (3 réplicas).

Commande : `nodetool status consistency_demo`
```
Datacenter: dc1
===============
Status=Up/Down
|/ State=Normal/Leaving/Joining/Moving
--  Address     Load       Tokens  Owns (effective)  Host ID                               Rack 
UN  172.18.0.8  26.42 MiB  16      100.0%            a2182d69-4966-4f9c-bb52-fe48cc85c72a  rack1
UN  172.18.0.9  26.44 MiB  16      100.0%            c1bde52c-9701-4235-b3bf-daad644963e6  rack1
UN  172.18.0.7  26.47 MiB  16      100.0%            9064fe07-3d05-4b68-a40f-ce89209846e3  rack1

```
Commande : `nodetool getendpoints consistency_demo kv conv` (nœuds qui détiennent une ligne)
```
172.18.0.8
172.18.0.7
172.18.0.9
```

**RF et niveau de cohérence.** Le facteur de réplication (RF = 3) dit sur combien de nœuds chaque donnée est copiée (choisi à la création du keyspace). Le niveau de cohérence (CL) dit combien de ces réplicas doivent répondre pour qu'une lecture ou une écriture soit validée (choisi à chaque requête). Avec RF = 3 : ONE = 1 réplica, QUORUM = 2, ALL = 3.

## Scénario 1 — cluster sain

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ONE; INSERT INTO consistency_demo.kv (k, v) VALUES ('s1_ONE', 'ecrit_en_ONE');"`
  - Niveau de cohérence : **ONE** — état des nœuds : UN=3 DN=0
  - Résultat obtenu : **OK**
  - Attendu : OK (conforme)
  - Interprétation : Les 3 nœuds répondent : tous les niveaux acceptent l'écriture.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ONE; SELECT v FROM consistency_demo.kv WHERE k = 's1_ONE';"`
  - Niveau de cohérence : **ONE** — état des nœuds : UN=3 DN=0
  - Résultat obtenu : **OK** — valeur lue : `ecrit_en_ONE`
  - Attendu : OK (conforme)
  - Interprétation : La valeur lue est celle écrite ; les niveaux se comportent de la même façon quand tout est disponible.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY QUORUM; INSERT INTO consistency_demo.kv (k, v) VALUES ('s1_QUORUM', 'ecrit_en_QUORUM');"`
  - Niveau de cohérence : **QUORUM** — état des nœuds : UN=3 DN=0
  - Résultat obtenu : **OK**
  - Attendu : OK (conforme)
  - Interprétation : Les 3 nœuds répondent : tous les niveaux acceptent l'écriture.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY QUORUM; SELECT v FROM consistency_demo.kv WHERE k = 's1_QUORUM';"`
  - Niveau de cohérence : **QUORUM** — état des nœuds : UN=3 DN=0
  - Résultat obtenu : **OK** — valeur lue : `ecrit_en_QUORUM`
  - Attendu : OK (conforme)
  - Interprétation : La valeur lue est celle écrite ; les niveaux se comportent de la même façon quand tout est disponible.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ALL; INSERT INTO consistency_demo.kv (k, v) VALUES ('s1_ALL', 'ecrit_en_ALL');"`
  - Niveau de cohérence : **ALL** — état des nœuds : UN=3 DN=0
  - Résultat obtenu : **OK**
  - Attendu : OK (conforme)
  - Interprétation : Les 3 nœuds répondent : tous les niveaux acceptent l'écriture.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ALL; SELECT v FROM consistency_demo.kv WHERE k = 's1_ALL';"`
  - Niveau de cohérence : **ALL** — état des nœuds : UN=3 DN=0
  - Résultat obtenu : **OK** — valeur lue : `ecrit_en_ALL`
  - Attendu : OK (conforme)
  - Interprétation : La valeur lue est celle écrite ; les niveaux se comportent de la même façon quand tout est disponible.

## Scénario 2 — un nœud indisponible (cassandra-3 arrêté)

Commande : `docker stop cassandra-3`
État du cluster : UN=2 DN=1

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ONE; INSERT INTO consistency_demo.kv (k, v) VALUES ('s2_ONE', 'noeud_en_panne');"`
  - Niveau de cohérence : **ONE** — état des nœuds : UN=2 DN=1
  - Résultat obtenu : **OK**
  - Attendu : OK (conforme)
  - Interprétation : ONE exige 1 réplica(s) : au moins 2 sont disponibles.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ONE; SELECT v FROM consistency_demo.kv WHERE k = 's2_ONE';"`
  - Niveau de cohérence : **ONE** — état des nœuds : UN=2 DN=1
  - Résultat obtenu : **OK** — valeur lue : `noeud_en_panne`
  - Attendu : OK (conforme)
  - Interprétation : Lecture possible avec 1 réplica(s) sur les 2 disponibles.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY QUORUM; INSERT INTO consistency_demo.kv (k, v) VALUES ('s2_QUORUM', 'noeud_en_panne');"`
  - Niveau de cohérence : **QUORUM** — état des nœuds : UN=2 DN=1
  - Résultat obtenu : **OK**
  - Attendu : OK (conforme)
  - Interprétation : QUORUM exige 2 réplica(s) : au moins 2 sont disponibles.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY QUORUM; SELECT v FROM consistency_demo.kv WHERE k = 's2_QUORUM';"`
  - Niveau de cohérence : **QUORUM** — état des nœuds : UN=2 DN=1
  - Résultat obtenu : **OK** — valeur lue : `noeud_en_panne`
  - Attendu : OK (conforme)
  - Interprétation : Lecture possible avec 2 réplica(s) sur les 2 disponibles.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ALL; INSERT INTO consistency_demo.kv (k, v) VALUES ('s2_ALL', 'noeud_en_panne');"`
  - Niveau de cohérence : **ALL** — état des nœuds : UN=2 DN=1
  - Résultat obtenu : **ÉCHEC** — Cannot achieve consistency level ALL
  - Attendu : ÉCHEC (conforme)
  - Interprétation : ALL exige les 3 réplicas : un seul manque et l'opération est refusée (niveau strict, peu tolérant aux pannes).

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ALL; SELECT v FROM consistency_demo.kv WHERE k = 's1_ALL';"`
  - Niveau de cohérence : **ALL** — état des nœuds : UN=2 DN=1
  - Résultat obtenu : **ÉCHEC** — Cannot achieve consistency level ALL
  - Attendu : ÉCHEC (conforme)
  - Interprétation : Même une lecture ALL échoue avec un réplica indisponible.

## Scénario 5 (préparation) — écriture pendant la panne

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY QUORUM; INSERT INTO consistency_demo.kv (k, v) VALUES ('conv', 'ecrit_pendant_la_panne');"`
  - Niveau de cohérence : **QUORUM** — état des nœuds : UN=2 DN=1
  - Résultat obtenu : **OK**
  - Attendu : OK (conforme)
  - Interprétation : L'écriture réussit sur 2 réplicas ; le 3e (cassandra-3) ne la reçoit pas.

## Scénario 3 — retour du nœud

Commande : `docker start cassandra-3`
cassandra-3 a rejoint le cluster. État : UN=3 DN=0

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ALL; SELECT v FROM consistency_demo.kv WHERE k = 's1_ALL';"`
  - Niveau de cohérence : **ALL** — état des nœuds : UN=3 DN=0
  - Résultat obtenu : **OK** — valeur lue : `ecrit_en_ALL`
  - Attendu : OK (conforme)
  - Interprétation : Le nœud est réintégré : ALL fonctionne de nouveau.

## Scénario 5 — cohérence après retour

- **Commande** : `docker exec cassandra-3 cqlsh -e "CONSISTENCY ONE; SELECT v FROM consistency_demo.kv WHERE k = 'conv';"`
  - Niveau de cohérence : **ONE** — état des nœuds : UN=3 DN=0
  - Résultat obtenu : **OK** — valeur lue : `ecrit_pendant_la_panne`
  - Attendu : OK (conforme)
  - Interprétation : Lecture par le nœud revenu (cassandra-3, 1 seul réplica interrogé) : peut rendre la valeur manquante tant que la réparation (hinted handoff) n'est pas terminée.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ALL; SELECT v FROM consistency_demo.kv WHERE k = 'conv';"`
  - Niveau de cohérence : **ALL** — état des nœuds : UN=3 DN=0
  - Résultat obtenu : **OK** — valeur lue : `ecrit_pendant_la_panne`
  - Attendu : OK (conforme)
  - Interprétation : ALL compare les 3 réplicas, renvoie la valeur la plus récente et répare le réplica en retard (read repair).

- **Commande** : `docker exec cassandra-3 cqlsh -e "CONSISTENCY ONE; SELECT v FROM consistency_demo.kv WHERE k = 'conv';"`
  - Niveau de cohérence : **ONE** — état des nœuds : UN=3 DN=0
  - Résultat obtenu : **OK** — valeur lue : `ecrit_pendant_la_panne`
  - Attendu : OK (conforme)
  - Interprétation : Après la lecture ALL, le nœud revenu a convergé : ONE renvoie aussi la dernière valeur.

Les niveaux de cohérence ne remplacent pas une stratégie applicative de gestion des conflits : Cassandra résout par « dernière écriture gagnante » (horodatage), ce qui est adapté à nos snapshots horodatés.

## Scénario 4 — deux nœuds indisponibles (cassandra-2 et cassandra-3 arrêtés)

Commande : `docker stop cassandra-2 cassandra-3`
État du cluster : UN=1 DN=2

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ONE; INSERT INTO consistency_demo.kv (k, v) VALUES ('s4_ONE', 'un_seul_replica');"`
  - Niveau de cohérence : **ONE** — état des nœuds : UN=1 DN=2
  - Résultat obtenu : **OK**
  - Attendu : OK (conforme)
  - Interprétation : Un seul réplica reste disponible : ONE suffit.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ONE; SELECT v FROM consistency_demo.kv WHERE k = 's4_ONE';"`
  - Niveau de cohérence : **ONE** — état des nœuds : UN=1 DN=2
  - Résultat obtenu : **OK** — valeur lue : `un_seul_replica`
  - Attendu : OK (conforme)
  - Interprétation : Lecture possible avec le dernier réplica.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY QUORUM; INSERT INTO consistency_demo.kv (k, v) VALUES ('s4_QUORUM', 'un_seul_replica');"`
  - Niveau de cohérence : **QUORUM** — état des nœuds : UN=1 DN=2
  - Résultat obtenu : **ÉCHEC** — Cannot achieve consistency level QUORUM
  - Attendu : ÉCHEC (conforme)
  - Interprétation : QUORUM exige 2 réplicas sur 3 : il n'en reste qu'un, la majorité est perdue.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY QUORUM; SELECT v FROM consistency_demo.kv WHERE k = 's4_ONE';"`
  - Niveau de cohérence : **QUORUM** — état des nœuds : UN=1 DN=2
  - Résultat obtenu : **ÉCHEC** — Cannot achieve consistency level QUORUM
  - Attendu : ÉCHEC (conforme)
  - Interprétation : La lecture QUORUM est refusée pour la même raison.

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ALL; SELECT v FROM consistency_demo.kv WHERE k = 's4_ONE';"`
  - Niveau de cohérence : **ALL** — état des nœuds : UN=1 DN=2
  - Résultat obtenu : **ÉCHEC** — Cannot achieve consistency level ALL
  - Attendu : ÉCHEC (conforme)
  - Interprétation : ALL exige les 3 réplicas : impossible.

## Retour à la normale

Commande : `docker start cassandra-2 cassandra-3`
Les 3 nœuds sont revenus. État : UN=3 DN=0

- **Commande** : `docker exec cassandra-1 cqlsh -e "CONSISTENCY ALL; SELECT v FROM consistency_demo.kv WHERE k = 's4_ONE';"`
  - Niveau de cohérence : **ALL** — état des nœuds : UN=3 DN=0
  - Résultat obtenu : **OK** — valeur lue : `un_seul_replica`
  - Attendu : OK (conforme)
  - Interprétation : Les données écrites avec un seul réplica sont revenues sur les 3 nœuds : ALL fonctionne.

Nettoyage : keyspace de test supprimé. Rapport enregistré dans docs/cassandra-tests-results.md.
