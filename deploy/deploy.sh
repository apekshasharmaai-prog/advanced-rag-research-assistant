#!/usr/bin/env bash
# Runs ON the EC2 instance (invoked via SSM). Usage: deploy.sh <image:tag>
set -euo pipefail
IMAGE="$1"; REGION="${AWS_REGION:-ap-south-1}"
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${IMAGE%%/*}"
docker pull "$IMAGE"
# secrets come from SSM Parameter Store, never baked into the image
get() { aws ssm get-parameter --region "$REGION" --with-decryption --name "/paperlens/$1" --query Parameter.Value --output text; }
docker rm -f paperlens 2>/dev/null || true
docker run -d --name paperlens --restart unless-stopped -p 80:8501 \
  -e OPENAI_API_KEY="$(get OPENAI_API_KEY)" -e TAVILY_API_KEY="$(get TAVILY_API_KEY)" \
  -e COHERE_API_KEY="$(get COHERE_API_KEY)" \
  -e QDRANT_URL="$(get QDRANT_URL)" -e QDRANT_API_KEY="$(get QDRANT_API_KEY)" \
  -e LANGSMITH_TRACING=true -e LANGSMITH_API_KEY="$(get LANGSMITH_API_KEY)" -e LANGSMITH_PROJECT=paperlens \
  "$IMAGE"
for i in $(seq 1 20); do curl -fsS http://localhost/_stcore/health && echo " healthy" && exit 0; sleep 3; done
echo "health check failed"; docker logs paperlens | tail -50; exit 1
