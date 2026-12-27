#!/usr/bin/env bash
# Starts the installation file as it is delivered, on invented data, and tries what the application must not be able to do.
# ROOKSAGA_IMAGE names the image. Everything it starts is taken away again.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
export ROOKSAGA_IMAGE=${ROOKSAGA_IMAGE:?Name the image} ROOKSAGA_PORT=${ROOKSAGA_PORT:-8089} APP_STORE_TENANT=club APP_STORE_ADMIN=basic:guide
login=$(openssl rand -hex 16)
export ACCOUNTS="{\"guide\":{\"tenant\":\"club\",\"token\":\"$login\",\"role\":\"reviewer\"}}"
dc() { docker compose -p rooksaga-rights -f "$work/compose.release.yaml" "$@" </dev/null; }
trap 'dc down -v >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
fail() { echo "FAIL $1"; exit 1; }
cp "$here/compose.release.yaml" "$work/"
(umask 077; mkdir "$work/secrets")
for name in db_password app_password; do openssl rand -hex 32 | tr -d '\n' > "$work/secrets/$name"; chmod 444 "$work/secrets/$name"; done
dc up -d --quiet-pull >"$work/log" 2>&1 || { cat "$work/log"; dc logs --tail 30; fail "it does not start"; }
for i in $(seq 40); do curl --max-time 3 -fsS "http://127.0.0.1:$ROOKSAGA_PORT/ready" >/dev/null 2>&1 && break; sleep 1; done
curl --max-time 5 -fsS "http://127.0.0.1:$ROOKSAGA_PORT/ready" >/dev/null || { dc logs --tail 30 app; fail "it is not ready"; }
code=$(curl -s -o /dev/null -w '%{http_code}' -u "guide:$login" "http://127.0.0.1:$ROOKSAGA_PORT/inventory"); [ "$code" = 200 ] || fail "a page says $code"
dc exec -T app sh -ec 'grep -q "^[^ ]* / [^ ]* ro[, ]" /proc/mounts' || fail "the system of the container can be changed"
dc exec -T app sh -ec 'if touch /app/x 2>/dev/null || touch /usr/local/x 2>/dev/null || touch /x 2>/dev/null; then exit 1; fi' || fail "the program files can be changed"
dc exec -T app sh -ec 'for d in /tmp /var/lib/muninn-private /var/lib/rooksaga-key; do touch $d/x; rm $d/x; done' || fail "a folder that it needs cannot be written"
dc exec -T app sh -ec '[ "$(id -u)" != 0 ] && grep -q "^CapEff:.0*$" /proc/1/status && grep -q "^CapBnd:.0*$" /proc/1/status && grep -q "^NoNewPrivs:.1$" /proc/1/status' || fail "it has a special right"
for part in app db; do
  for name in db_password app_password; do
    if docker inspect "$(dc ps -q $part)" --format '{{json .Config.Env}}' | grep -F "$(cat "$work/secrets/$name")" >/dev/null; then fail "a password stands in the environment of $part"; fi
  done
done
if dc exec -T app sh -c 'ls /run/secrets' | grep db_password >/dev/null; then fail "the application holds the password of the database owner"; fi
# Later starts find their data, also with the smaller rights.
dc up -d --force-recreate >"$work/log" 2>&1 || { cat "$work/log"; fail "it does not start again"; }
for i in $(seq 40); do curl --max-time 3 -fsS "http://127.0.0.1:$ROOKSAGA_PORT/ready" >/dev/null 2>&1 && echo "Rights are small" && exit 0; sleep 1; done
fail "it is not ready after a new start"
