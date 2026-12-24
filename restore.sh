#!/usr/bin/env bash
# bash restore.sh BACKUP [KEYFILE]: a backup of Rooksaga into a new, empty installation. RESTORE.md has the steps before and after.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
file=${1:?Name the backup, rooksaga-….tar.age or .tar.gz}
test -s "$file" || { echo "There is no such file: $file" >&2; exit 1; }
export COMPOSE_FILE=${COMPOSE_FILE:-compose.release.yaml}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
# The program in the container has a user of its own. The folder around it can be opened by you only.
mkdir -m 777 "$work/in"; chmod 777 "$work/in"
cp "$file" "$work/in/backup.age"; chmod 644 "$work/in/backup.age"
if [ "$(head -c 21 "$file")" != age-encryption.org/v1 ]; then key=none; elif [ -n "${2:-}" ]; then key=$(cat "$2"); else read -rsp "Recovery key: " key; echo; fi
docker compose up -d --wait db
printf '%s\n' "$key" | ROOKSAGA_RESTORE="$work/in" docker compose run --rm --no-deps -T restore
unset key
if [ -e .env ] && grep -q '^APP_STORE_TENANT=.' .env; then
  cp "$work/in/settings.env" restored.env
  echo "The settings of the backup are in restored.env. Compare them with .env."
else
  cat "$work/in/settings.env" >> .env
  echo "The settings of the backup are in .env now."
fi
echo "Start Rooksaga: docker compose -f $COMPOSE_FILE up -d --no-build"
