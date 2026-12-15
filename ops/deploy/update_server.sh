#!/usr/bin/env bash
set -Eeuo pipefail

# The previous image is retained for code rollback. Keep migrations backward compatible.
deploy_release() {
  local have_previous=0 switched=0

  rollback_release() {
    local status=$?
    trap - ERR
    set +e
    echo "Обновление не завершено. Проверяем возможность отката." >&2
    if (( have_previous )); then
      docker tag digital-textbook:rollback digital-textbook:server
      if (( switched )); then
        "${compose[@]}" up --no-build --no-deps -d --wait --wait-timeout 180 web worker ||
          echo "Не удалось восстановить контейнеры. Проверьте их состояние." >&2
      fi
    elif (( switched )); then
      echo "Предыдущий образ отсутствует. Требуется ручное восстановление." >&2
    fi
    exit "$status"
  }

  trap rollback_release ERR
  if docker image inspect digital-textbook:server >/dev/null 2>&1; then
    docker tag digital-textbook:server digital-textbook:rollback
    have_previous=1
  fi

  "${compose[@]}" config --quiet
  docker buildx build --network host --load --tag digital-textbook:server \
    --build-arg "APP_UID=${APP_UID:-1000}" --build-arg "APP_GID=${APP_GID:-1000}" .
  systemctl start digital-textbook-backup.service
  if [[ $(systemctl show digital-textbook-backup.service -p Result --value) != success ]]; then
    echo "Резервная копия не подтверждена." >&2
    false
  fi

  switched=1
  "${compose[@]}" up --no-build -d --wait --wait-timeout 180 web worker
  "${compose[@]}" exec -T web python manage.py check_ai_worker --timeout 60
  "${compose[@]}" exec -T web python /app/ops/docker/healthcheck.py 8001
  "${compose[@]}" ps
  trap - ERR
}

main() {
  if [[ ${EUID} -ne 0 ]]; then
    echo "Запустите скрипт от root: sudo bash $0" >&2
    exit 1
  fi

  exec 9>/run/lock/digital-textbook-deploy.lock
  if ! flock -n 9; then
    echo "Другое обновление уже выполняется." >&2
    exit 1
  fi

  local repo_root
  repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
  cd "$repo_root"
  compose=(
    docker compose
    --env-file /etc/digital-textbook.env
    --env-file /etc/digital-textbook-db.env
    -f "$repo_root/compose.server.yaml"
  )
  deploy_release
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
  main "$@"
fi
