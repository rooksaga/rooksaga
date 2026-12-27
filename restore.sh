#!/usr/bin/env bash
# bash restore.sh BACKUP [KEYFILE]: a backup of Rooksaga into a new, empty installation. RESTORE.md has the steps before and after.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
file=${1:?Name the backup, rooksaga-….tar.age or .tar.gz}
test -s "$file" || { echo "There is no such file: $file" >&2; exit 1; }
# compose.yaml is the one file from install/. compose.release.yaml belongs to an installation that update-dev.sh looks after.
if [ -z "${COMPOSE_FILE:-}" ]; then COMPOSE_FILE=compose.release.yaml; [ -e "$COMPOSE_FILE" ] || COMPOSE_FILE=compose.yaml; fi
export COMPOSE_FILE
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
# The program in the container has a user of its own. The folder around it can be opened by you only.
mkdir -m 777 "$work/in"; chmod 777 "$work/in"
cp "$file" "$work/in/backup.age"; chmod 644 "$work/in/backup.age"
if [ "$(head -c 21 "$file")" != age-encryption.org/v1 ]; then key=none; elif [ -n "${2:-}" ]; then key=$(cat "$2"); else read -rsp "Recovery key: " key; echo; fi
export ROOKSAGA_RESTORE="$work/in"
docker compose up -d --wait db
# A build that is kept for old backups runs beside it, with a database of its own that is gone afterwards, and without a network.
bridge() { (export ROOKSAGA_IMAGE=$1 COMPOSE_FILE="$COMPOSE_FILE:$work/alone.yaml" COMPOSE_PROJECT_NAME="rooksaga-bridge-$$"; shift; docker compose "$@"); }
printf 'networks: {default: {internal: true}}\n' > "$work/alone.yaml"
while true; do
  said=0; printf '%s\n' "$key" | docker compose run --rm --no-deps -T restore || said=$?
  [ "$said" = 3 ] || break
  image=$(cat "$work/in/bridge")
  trap 'bridge "$image" down -v >/dev/null 2>&1 || true; rm -rf -- "$work"' EXIT
  bridge "$image" up -d --wait db
  printf '%s\n' "$key" | bridge "$image" run --rm --no-deps -T restore python rescue.py bridge
  bridge "$image" down -v
  mv -f "$work/in/next" "$work/in/backup.age"; rm -f "$work/in/bridge"; key=none
done
unset key
[ "$said" = 0 ] || exit "$said"
if [ -e .env ] && grep -q '^APP_STORE_TENANT=.' .env; then
  cp "$work/in/settings.env" restored.env
  echo "The settings of the backup are in restored.env. Compare them with .env."
else
  cat "$work/in/settings.env" >> .env
  echo "The settings of the backup are in .env now."
fi
echo "Start Rooksaga: docker compose -f $COMPOSE_FILE up -d --no-build"
