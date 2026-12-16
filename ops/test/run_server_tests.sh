#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
project="digital-textbook-tests-$(date +%s)-$$"
TEST_POSTGRES_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export TEST_POSTGRES_PASSWORD
DIGITAL_TEXTBOOK_TEST_IMAGE="${DIGITAL_TEXTBOOK_TEST_IMAGE:-digital-textbook:server}"
export DIGITAL_TEXTBOOK_TEST_IMAGE
compose=(docker compose --progress plain --project-name "$project" --project-directory "$repo_root" -f "$repo_root/compose.test.yaml")

cleanup() {
  "${compose[@]}" down --volumes --remove-orphans --rmi local >/dev/null 2>&1 || true
}
trap cleanup EXIT

"${compose[@]}" config --quiet
if ! docker image inspect "$DIGITAL_TEXTBOOK_TEST_IMAGE" >/dev/null 2>&1; then
  echo "Docker test image $DIGITAL_TEXTBOOK_TEST_IMAGE is missing; build it before running tests." >&2
  exit 1
fi

pull_test_service() {
  local service="$1"
  local attempt=1
  local max_attempts=3
  local delay_seconds=5

  while ! "${compose[@]}" pull "$service"; do
    if (( attempt >= max_attempts )); then
      echo "Unable to pull test image for ${service} after ${max_attempts} attempts." >&2
      return 1
    fi
    echo "Pull for ${service} failed; retrying in ${delay_seconds}s (${attempt}/${max_attempts})." >&2
    sleep "$delay_seconds"
    attempt=$((attempt + 1))
    delay_seconds=$((delay_seconds * 2))
  done
}

# Pull sequentially to avoid competing Docker Hub token requests in CI.
pull_test_service postgres
pull_test_service redis

"${compose[@]}" run --rm tests python manage.py makemigrations --check --dry-run
"${compose[@]}" run --rm tests
