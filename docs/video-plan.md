# Plan de la vidéo (10 minutes)

Format conseillé : enregistrement d'écran avec ta voix (OBS, ou Xbox Game Bar : touches Windows + G), 1080p, navigateur en plein écran. Entraîne-toi une fois avant d'enregistrer.

## Avant d'enregistrer (checklist)

- [ ] Les 2 instances EC2 sont démarrées, les services répondent (`/api/health` = ok).
- [ ] Le dashboard affiche des données récentes (ETL passé depuis moins de 5 minutes).
- [ ] Un build Jenkins vert est déjà dans l'historique, et SonarQube affiche le Quality Gate *Passed*.
- [ ] Onglets ouverts dans cet ordre : GitHub, dashboard, API `/docs`, SonarQube, Jenkins, Docker Hub, Grafana, 2 terminaux SSH (`app-server`).
- [ ] Rien de secret à l'écran : mots de passe, tokens, fichier `.env`, console AWS avec la clé.
- [ ] Notifications désactivées, fond d'écran neutre.

## Déroulé

| Durée | Partie | À montrer | À dire |
|---|---|---|---|
| 0:00–0:45 | Introduction | README + schéma d'architecture (`docs/architecture.md`) | Le besoin (superviser la flotte Dott à Paris), les briques et le flux de données |
| 0:45–2:15 | Données et pipeline | `data_pipeline/transform.py`, une exécution de l'ETL, les tables PostgreSQL | Sources Dott et Open-Meteo, contrôles qualité (bornes, doublons), règles « disponible » et niveaux de batterie |
| 2:15–3:15 | Stockage | `database/`, le cluster Cassandra | Pourquoi PostgreSQL (état courant) et Cassandra (historique), partitions par jour |
| 3:15–4:15 | API | `http://…:8000/docs`, appel de `/api/kpis` et `/api/vehicles?battery_max=20` | Endpoints, filtres, `/api/health`, `/metrics` |
| 4:15–5:30 | Dashboard | KPI, filtres (batterie < 20 %), graphiques, carte, clic sur un véhicule, historique | Les données viennent de l'API ; actualisation |
| 5:30–6:30 | Tests et SonarQube | `pytest --cov`, tableau SonarQube (couverture, duplication, Quality Gate) | 117 tests, seuils 80 % / 3 %, exclusion justifiée de `starter/main.py` |
| 6:30–8:00 | CI/CD | **Un `git push` en direct** (petit changement), puis les étapes Jenkins en vert, l'image sur Docker Hub | Tests → Sonar → Quality Gate → images → Docker Hub → déploiement SSH → vérification |
| 8:00–9:00 | Cassandra : cohérence | `bash deploy/cassandra-consistency-test.sh` (ou la capture déjà prête) | RF = 3 ; avec 1 nœud arrêté ONE et QUORUM passent, ALL échoue ; avec 2 nœuds arrêtés seul ONE passe ; convergence au retour du nœud |
| 9:00–9:40 | Monitoring | Grafana : disponibilité, requêtes, latence, erreurs, dernière collecte, conteneurs, nœuds Cassandra actifs | Les indicateurs demandés et ce qu'ils disent de l'état du système |
| 9:40–10:00 | Conclusion | Schéma d'architecture | Ce qui marche, la décision Docker Compose à la place de Kubernetes (accord de l'enseignant), limites et pistes |

## Conseils

- Garde le rythme : 10 minutes passent vite. Si une démo est longue (le push en direct), lance-la, puis montre autre chose pendant qu'elle tourne.
- Prépare une capture de secours pour chaque démo en direct.
- Parle de **ce que tu as décidé et pourquoi** : c'est ce qui est évalué, pas seulement ce qui s'affiche.
