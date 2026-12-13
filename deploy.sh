#!/usr/bin/env bash

set -euo pipefail

cd /home/everleaf/Everleaf

echo "===== Checking configuration ====="
docker compose config --quiet

echo "===== Building Docker image ====="
docker compose build web

echo "===== Starting containers ====="
docker compose up -d --wait --wait-timeout 180

echo "===== Checking application ====="

for i in $(seq 1 30); do
    if curl --fail --silent --max-time 5 \
        -H "Host: everleaf.ir" \
        -H "X-Forwarded-Proto: https" \
        http://127.0.0.1:8000/login/ \
        -o /dev/null; then

        docker compose ps
        echo "===== Deployment successful ====="
        exit 0
    fi

    sleep 3
done

docker compose logs --tail=100 web
echo "===== Deployment failed ====="
exit 1
