#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
project="digital-textbook-tests-$(date +%s)-$$"
TEST_POSTGRES_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export TEST_POSTGRES_PASSWORD
compose=(docker compose --progress plain --project-name "$project" --project-directory "$repo_root" -f "$repo_root/compose.test.yaml")

cleanup() {
  "${compose[@]}" down --volumes --remove-orphans --rmi local >/dev/null 2>&1 || true
}
trap cleanup EXIT

"${compose[@]}" config --quiet
if ! docker image inspect digital-textbook:server >/dev/null 2>&1; then
  echo "Docker image digital-textbook:server is missing; deploy/build the server image first." >&2
  exit 1
fi

"${compose[@]}" run --rm tests
