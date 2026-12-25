#!/usr/bin/env bash
# Run as the rootless development user, after the initial schema upgrade.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
exec 9>.update-lock
flock -n 9 || exit 75
repo=ghcr.io/rooksaga/rooksaga
export ROOKSAGA_IMAGE="$repo:develop"
dc() { docker compose -f compose.release.yaml "$@"; }
dc config --quiet
db=$(dc ps -q db)
app=$(dc ps -q app)
[[ -n "$db" && -n "$app" ]] || { echo "Existing running stack required"; exit 1; }
docker info --format '{{json .SecurityOptions}}' | grep -q rootless
incoming_id=${1:-}
if [[ -n "$incoming_id" ]]; then
  [[ "$incoming_id" =~ ^sha256:[a-f0-9]{64}$ ]] || exit 1
  docker tag "$incoming_id" "$repo:staged-local"
  ROOKSAGA_IMAGE=$repo:staged-local
else
  docker pull "$ROOKSAGA_IMAGE"
  ROOKSAGA_IMAGE=$(docker image inspect --format '{{index .RepoDigests 0}}' "$ROOKSAGA_IMAGE")
  [[ "$ROOKSAGA_IMAGE" == "$repo"@sha256:* ]] || exit 1
fi
new=$(docker image inspect --format '{{.Id}}' "$ROOKSAGA_IMAGE")
old=$(docker inspect --format '{{.Image}}' "$app")
# Compare the entire immutable history before any backup or schema change.
query() { docker exec "$1" psql -U postgres -Atc "SELECT lpad(version::text,3,'0')||'.sql '||digest FROM schema_versions ORDER BY version"; }
incoming=$(docker run --rm --network none --entrypoint sh "$ROOKSAGA_IMAGE" -ec 'for f in *.sql; do echo "$f $(sha256sum "$f" | cut -d" " -f1)"; done')
applied=$(query "$db")
[[ -n "$applied" && -n "$incoming" ]] || exit 1
if [[ "$incoming" != "$applied" ]]; then
  [[ "$incoming" == "$applied"$'\n'* && -n "$incoming_id" ]] || { echo "Schema mismatch"; exit 1; }
  pending=$(printf '%s\n' "$incoming" | tail -n "+$(( $(printf '%s\n' "$applied" | wc -l) + 1 ))")
  while read -r file checksum; do
    [[ "$file" =~ ^[0-9]{3}\.sql$ ]] || exit 1
    [[ "$(docker run --rm --network none --entrypoint head "$ROOKSAGA_IMAGE" -n 1 "$file")" == '-- development-additive' ]] || { echo "Manual migration required"; exit 1; }
  done <<< "$pending"
  mkdir -p .migration-backups
  backup=$(mktemp -d .migration-backups/upgrade.XXXXXXXX)
  docker exec "$db" pg_dump -U postgres -Fc postgres > "$backup/postgres.dump"
  (cd "$backup" && sha256sum postgres.dump > SHA256SUMS && sha256sum -c SHA256SUMS)
  printf '%s\n' "$old" > "$backup/previous-image"
  testdb=$(docker run --network none --rm -d --tmpfs /var/lib/postgresql/data -e POSTGRES_HOST_AUTH_METHOD=trust "$(docker inspect -f '{{.Image}}' "$db")")
  trap 'docker stop "$testdb" >/dev/null 2>&1 || true' EXIT
  for i in {1..40}; do
    if docker exec "$testdb" pg_isready -h 127.0.0.1 -U postgres >/dev/null; then break; fi
    sleep 1
  done
  docker exec -i "$testdb" pg_restore --no-acl --no-owner --exit-on-error -U postgres -d postgres < "$backup/postgres.dump"
  [[ "$(query "$testdb")" == "$applied" ]] || exit 1
  # Sorted: a restore may put a short row into a gap further up. The order on the disk says nothing about the data.
  fingerprint() { docker exec "$1" pg_dump -U postgres --data-only --no-owner --no-acl postgres | sed '/^\\restrict /d;/^\\unrestrict /d' | LC_ALL=C sort | sha256sum; }
  fingerprint "$db" > "$backup/data.sha"
  fingerprint "$testdb" | cmp -s - "$backup/data.sha" || { echo "The restored copy differs from the database. Nothing was changed." >&2; exit 1; }
  docker run --rm --network "container:$testdb" -e PGHOST=127.0.0.1 -e PGUSER=postgres -e PGPASSWORD=unused \
    -e APP_DB_PASSWORD="$(openssl rand -hex 32)" "$ROOKSAGA_IMAGE" python migrate.py >"$backup/rehearsal.log" 2>&1
  [[ "$(query "$testdb")" == "$incoming" ]] || exit 1
  docker stop "$testdb" >/dev/null
  trap - EXIT
  [[ "$(query "$db")" == "$applied" ]] || exit 1
  dc run --rm --no-deps -T migrate </dev/null >"$backup/migration.log" 2>&1
  [[ "$(query "$db")" == "$incoming" ]] || exit 1
fi
if [[ "$old" == "$new" ]]; then
  curl -fsS http://127.0.0.1:8080/ready
  exit 0
fi
rollback="$repo:previous-local"
docker tag "$old" "$rollback"
healthy() {
  for i in {1..20}; do
    if curl --max-time 3 -fsS http://127.0.0.1:8080/ready >/dev/null 2>&1; then return 0; fi
    sleep 2
  done
  return 1
}
# The newest three versions stay, the running and the previous one among them. No force: what is in use is left alone.
tidy() {
  docker images --filter "reference=$repo:sha-*" --format '{{.CreatedAt}}|{{.Repository}}:{{.Tag}}' | sort -r | tail -n +4 | cut -d'|' -f2 |
    while read -r image; do docker rmi "$image" >/dev/null 2>&1 || true; done
}
start() { dc up --no-deps --no-build --pull never -d app; }
# A release is kept under a name of its own, which tidy does not touch. step-back.sh goes back to it.
keep() {
  local version
  version=$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.version"}}' "$ROOKSAGA_IMAGE")
  if [[ "$version" =~ ^[0-9]+\.[0-9]+\.0$ ]]; then docker tag "$new" "$repo:release-$version"; echo "Kept: release $version"; fi
}
if start && healthy && [[ "$(docker inspect --format '{{.Image}}' "$(dc ps -q app)")" == "$new" ]]; then
  echo "Ready: $ROOKSAGA_IMAGE"
  keep || true
  tidy || true
else
  echo "Update failed. Restoring previous application image." >&2
  ROOKSAGA_IMAGE=$rollback
  start && healthy || echo "Rollback needs attention" >&2
  exit 1
fi
