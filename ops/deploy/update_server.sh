#!/usr/bin/env bash
set -Eeuo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "Запустите скрипт от root: sudo bash $0" >&2
  exit 1
fi

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

compose=(
  docker compose
  --env-file /etc/digital-textbook.env
  --env-file /etc/digital-textbook-db.env
  -f "$repo_root/compose.server.yaml"
)

"${compose[@]}" config --quiet
env PRIVATE_CACHE_ROOT=/tmp docker buildx bake \
  --allow network.host \
  --file "$repo_root/compose.server.yaml" \
  --progress plain \
  --load web

systemctl start digital-textbook-backup.service
"${compose[@]}" up --no-build -d --wait --wait-timeout 180 web worker
"${compose[@]}" exec -T web python manage.py check_ai_worker --timeout 60
"${compose[@]}" exec -T web python /app/ops/docker/healthcheck.py 8001
"${compose[@]}" ps
