#!/usr/bin/env bash
# Goes back to a release that was kept on this server. Every record stays, also what was written after the update.
#   bash step-back.sh          lists the kept releases and changes nothing
#   bash step-back.sh 0.1.0    runs that one
set -euo pipefail
umask 077
cd "$(dirname "$0")"
repo=ghcr.io/rooksaga/rooksaga
if (( $# == 0 )); then
  echo "Kept releases:"
  docker images --filter "reference=$repo:release-*" --format '{{.Tag}}' | sed 's/^release-/  /' | sort -V
  exit 0
fi
[[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Name a release, such as 0.1.0"; exit 1; }
exec 9>.update-lock
flock -n 9 || { echo "An update runs at the moment. Try again later."; exit 75; }
export ROOKSAGA_IMAGE="$repo:release-$1"
docker image inspect "$ROOKSAGA_IMAGE" >/dev/null 2>&1 || { echo "Release $1 is not kept here."; exit 1; }
dc() { docker compose -f compose.release.yaml "$@" </dev/null; }
db=$(dc ps -q db)
app=$(dc ps -q app)
[[ -n "$db" && -n "$app" ]] || { echo "Rooksaga does not run here."; exit 1; }
now=$(docker inspect --format '{{.Image}}' "$app")
version() { docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.version"}}' "$1"; }
[[ "$now" != "$(docker image inspect --format '{{.Id}}' "$ROOKSAGA_IMAGE")" ]] || { echo "Release $1 runs already."; exit 0; }
# Which steps the database has, and which ones the older version knows.
done_=$(docker exec "$db" psql -U postgres -Atc "SELECT lpad(version::text,3,'0')||'.sql' FROM schema_versions ORDER BY version")
known=$(docker run --rm --network none --entrypoint sh "$ROOKSAGA_IMAGE" -c 'ls [0-9][0-9][0-9].sql')
[[ -n "$done_" && -n "$known" ]] || { echo "The steps of the database cannot be read."; exit 1; }
[[ -z "$(comm -13 <(sort <<< "$done_") <(sort <<< "$known"))" ]] || { echo "Release $1 is newer than what runs here. This is no way back."; exit 1; }
for step in $(comm -23 <(sort <<< "$done_") <(sort <<< "$known")); do
  first=$(docker run --rm --network none --entrypoint head "$now" -n 1 "$step" 2>/dev/null || true)
  [[ "$first" == '-- development-additive' ]] || {
    echo "Not possible like this: step $step changed what was there before, and release $1 cannot read it."
    echo "Restore a backup that release $1 made. RESTORE.md says how. Nothing was changed."
    exit 1
  }
done
echo "From $(version "$now") back to $1. Every record stays. What only the newer version knows is kept, and shown again when a newer version runs."
docker tag "$now" "$repo:previous-local"
start() { dc up --no-deps --no-build --pull never -d app >/dev/null 2>&1; }
ready() {
  for _ in {1..20}; do
    if curl --max-time 3 -fsS "http://$(dc port app 8080 2>/dev/null)/ready" >/dev/null 2>&1; then return 0; fi
    sleep 2
  done
  return 1
}
if start && ready; then
  echo "Release $1 runs. An updater that follows every version brings the newest one again. Stop it first if you want to stay."
else
  ROOKSAGA_IMAGE="$repo:previous-local"
  start && ready && echo "Release $1 does not start here. The version from before runs again." || echo "Neither version starts. Look at the log of the app." >&2
  exit 1
fi
