// Pipeline CI : tests -> SonarQube -> Quality Gate -> images Docker -> Docker Hub.
// Prérequis Jenkins (voir le guide, étape 7) :
//   - serveur SonarQube nommé "sonarqube" (Manage Jenkins > System)
//   - outil "sonar-scanner" (Manage Jenkins > Tools, installation automatique)
//   - credential "dockerhub" (Username with password : ton identifiant + un token Docker Hub)
//   - credential "app-server-ssh" (SSH Username with private key : utilisateur ubuntu + clé de déploiement)
pipeline {
    agent any

    options {
        timestamps()
        timeout(time: 30, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '15'))
        disableConcurrentBuilds()
    }

    environment {
        DOCKERHUB      = credentials('dockerhub')   // fournit DOCKERHUB_USR et DOCKERHUB_PSW (masqués)
        IMAGE_TAG      = "${env.BUILD_NUMBER}-${env.GIT_COMMIT?.take(7) ?: 'local'}"
        APP_IMAGES     = 'api:backend etl:data_pipeline dashboard:frontend'
        APP_HOST       = 'APP_SERVER_PRIVATE_IP'   // IP privée de l'instance app-server
        APP_DIR        = '/opt/urban-mobility'
    }

    stages {
        stage('Installation') {
            steps {
                sh '''
                    python3 -m venv .venv
                    . .venv/bin/activate
                    pip install --quiet --upgrade pip
                    pip install --quiet -r requirements.txt \
                        -r backend/requirements.txt \
                        -r data_pipeline/requirements.txt \
                        -r frontend/requirements-python.txt \
                        httpx pytest-cov
                '''
            }
        }

        stage('Tests et couverture') {
            steps {
                sh '''
                    . .venv/bin/activate
                    # périmètre de couverture défini dans .coveragerc
                    pytest --cov --cov-report=xml:coverage.xml --cov-report=term \
                           --junitxml=test-results.xml
                '''
            }
            post {
                always { junit 'test-results.xml' }
            }
        }

        stage('Analyse SonarQube') {
            steps {
                script {
                    def scanner = tool 'sonar-scanner'
                    withSonarQubeEnv('sonarqube') {
                        sh "${scanner}/bin/sonar-scanner -Dsonar.projectVersion=${IMAGE_TAG}"
                    }
                }
            }
        }

        stage('Quality Gate') {
            steps {
                timeout(time: 10, unit: 'MINUTES') {
                    waitForQualityGate abortPipeline: true
                }
            }
        }

        stage('Build des images') {
            steps {
                sh '''
                    for pair in $APP_IMAGES; do
                        name=${pair%%:*}; dir=${pair##*:}
                        docker build -f "$dir/Dockerfile" \
                            -t "$DOCKERHUB_USR/urban-mobility-$name:$IMAGE_TAG" \
                            -t "$DOCKERHUB_USR/urban-mobility-$name:latest" .
                    done
                '''
            }
        }

        stage('Push Docker Hub') {
            steps {
                sh '''
                    echo "$DOCKERHUB_PSW" | docker login -u "$DOCKERHUB_USR" --password-stdin
                    for pair in $APP_IMAGES; do
                        name=${pair%%:*}
                        docker push "$DOCKERHUB_USR/urban-mobility-$name:$IMAGE_TAG"
                        docker push "$DOCKERHUB_USR/urban-mobility-$name:latest"
                    done
                '''
            }
            post {
                always { sh 'docker logout || true' }
            }
        }

        stage('Déploiement app-server') {
            steps {
                sshagent(credentials: ['app-server-ssh']) {
                    sh '''
                        OPTS="-o StrictHostKeyChecking=accept-new -o ConnectTimeout=20"
                        scp $OPTS -r deploy/docker-compose.prod.yml monitoring ubuntu@$APP_HOST:$APP_DIR/
                        ssh $OPTS ubuntu@$APP_HOST "cd $APP_DIR && \\
                            DOCKERHUB_USER=$DOCKERHUB_USR IMAGE_TAG=$IMAGE_TAG docker compose -f docker-compose.prod.yml pull api etl dashboard && \\
                            DOCKERHUB_USER=$DOCKERHUB_USR IMAGE_TAG=$IMAGE_TAG docker compose -f docker-compose.prod.yml up -d --remove-orphans"
                    '''
                }
            }
        }

        stage('Vérification du déploiement') {
            steps {
                sshagent(credentials: ['app-server-ssh']) {
                    sh '''
                        OPTS="-o StrictHostKeyChecking=accept-new -o ConnectTimeout=20"
                        ssh $OPTS ubuntu@$APP_HOST \\
                            "curl -fsS --retry 30 --retry-delay 10 --retry-connrefused --retry-all-errors http://localhost:8000/api/health"
                    '''
                }
            }
        }
    }

    post {
        always {
            archiveArtifacts artifacts: 'coverage.xml,test-results.xml', allowEmptyArchive: true
        }
        cleanup {
            sh 'docker image prune -f || true'
        }
    }
}
