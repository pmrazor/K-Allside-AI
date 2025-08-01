pipeline {
    agent any

    environment {
        APP_NAME = 'fastapi-app'
        CONTAINER_NAME = 'fastapi-app'
        HOST_PORT = '8000'
        CONTAINER_PORT = '8000'
        DATA_VOLUME = '/volume2/SSDDocker/KA-FAST/data'
    }

    stages {
        stage('Checkout') {
            steps {
                echo "코드 체크아웃 완료: ${env.GIT_COMMIT}"
            }
        }

        stage('Build') {
            steps {
                script {
                    echo "Docker 이미지 빌드 시작..."

                    // 기존 Dockerfile 제거 및 새로 생성
                    sh '''
                        rm -f Dockerfile
                        cat > Dockerfile << 'EOF'
FROM python:3.10-slim

WORKDIR /app

# 시스템 의존성 설치
RUN apt-get update && apt-get install -y \\
    curl \\
    && rm -rf /var/lib/apt/lists/*

# requirements.txt 복사 및 의존성 설치
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 애플리케이션 코드 복사
COPY . .

# 데이터 디렉토리 생성
RUN mkdir -p /app/data

# 포트 노출
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \\
    CMD curl -f http://localhost:8000/health || exit 1

# 애플리케이션 실행
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
EOF
                    '''

                    // Docker 이미지 빌드
                    sh """
                        docker build --no-cache -t ${APP_NAME}:${BUILD_NUMBER} .
                        docker tag ${APP_NAME}:${BUILD_NUMBER} ${APP_NAME}:latest
                    """

                    // 빌드 확인
                    sh "docker images | grep ${APP_NAME}"
                }
            }
        }

        stage('Deploy') {
            steps {
                script {
                    echo "배포 시작..."

                    // 기존 컨테이너 중지 및 제거
                    sh """
                        docker stop ${CONTAINER_NAME} || true
                        docker rm ${CONTAINER_NAME} || true
                    """

                    // 데이터 디렉토리 생성
                    sh "mkdir -p ${DATA_VOLUME}"

                    // 새 컨테이너 실행
                    sh """
                        docker run -d --name ${CONTAINER_NAME} \\
                            -p ${HOST_PORT}:${CONTAINER_PORT} \\
                            -v ${DATA_VOLUME}:/app/data \\
                            --restart unless-stopped \\
                            ${APP_NAME}:${BUILD_NUMBER}
                    """

                    // 컨테이너 시작 확인
                    sh "sleep 10 && docker ps | grep ${CONTAINER_NAME}"
                }
            }
        }

        stage('Health Check') {
            steps {
                script {
                    echo "헬스 체크 시작..."

                    // 애플리케이션 헬스 체크
                    sh """
                        for i in {1..30}; do
                            if curl -f http://localhost:${HOST_PORT}/health; then
                                echo "✅ Health check passed!"
                                break
                            fi
                            echo "Waiting for application to start... (\$i/30)"
                            sleep 2
                        done
                    """
                }
            }
        }

        stage('Cleanup') {
            steps {
                script {
                    echo "이미지 정리 중..."

                    // 오래된 이미지 정리 (최신 3개 버전만 유지)
                    sh """
                        docker images | grep ${APP_NAME} | grep -v latest | grep -v ${BUILD_NUMBER} | awk '{print \$3}' | xargs -r docker rmi || true
                    """
                }
            }
        }
    }

    post {
        always {
            echo "빌드 완료. Build #${BUILD_NUMBER}"
        }

        success {
            echo "🎉 배포 성공! 애플리케이션이 http://localhost:${HOST_PORT} 에서 실행 중입니다."
        }

        failure {
            echo "❌ 배포 실패!"
            script {
                sh "docker logs ${CONTAINER_NAME} || true"
            }
        }
    }
}