#!/usr/bin/env bash
# Installs Rooksaga from the one file as somebody new would: an empty folder, nothing filled in. Then once more with an access
# provider in .env, as a program would do it. ROOKSAGA_IMAGE names the image. Everything it starts is taken away again.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
export ROOKSAGA_IMAGE=${ROOKSAGA_IMAGE:?Name the image} ROOKSAGA_PORT=${ROOKSAGA_PORT:-8091}
unset ACCOUNTS APP_STORE_TENANT APP_STORE_ADMIN AUTH_PLUGIN
at=http://127.0.0.1:$ROOKSAGA_PORT
dc() { docker compose -p rooksaga-install -f "$work/compose.yaml" "$@" </dev/null; }
trap 'dc down -v >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
fail() { echo "FAIL $1"; exit 1; }
up() {
  dc up -d --quiet-pull "$@" >"$work/log" 2>&1 || { cat "$work/log"; dc logs --tail 30; fail "it does not start"; }
  for _ in $(seq 40); do curl --max-time 3 -fsS "$at/ready" >/dev/null 2>&1 && return; sleep 1; done
  dc logs --tail 30; fail "it is not ready"
}
status() { curl --max-time 8 -s -o "$work/page" -w '%{http_code}' "$@"; }
cp "$here/install/compose.yaml" "$work/"
up
[ "$(status -L "$at/")" = 200 ] && grep -q "Set up Rooksaga" "$work/page" || fail "the first page is not the setup"
code=$(dc logs --no-log-prefix app | sed -n 's/.*enter this code: //p' | tail -1); [ ${#code} = 14 ] || fail "the log shows no code"
word=$(openssl rand -hex 12)
setup() { status -c "$work/cookies" -d "code=$1&place=Garden+club&name=Sky" --data-urlencode "password=$word" --data-urlencode "again=$word" "$at/setup"; }
[ "$(setup AAAA-AAAA-AAAA)" = 403 ] || fail "a wrong code is not refused"
[ "$(setup "$code")" = 303 ] || fail "the right code does not work"
curl -fsS -b "$work/cookies" "$at/auth/me" | grep -q '"role":"administrator"' || fail "the first account is no administrator"
# Nothing secret in the logs, the settings of the containers or the folder.
password() { dc exec -T app cat /run/start/app_password; }
for s in "$word" "$(password)"; do if dc logs 2>&1 | grep -qF "$s"; then fail "a password stands in the log"; fi; done
for id in $(dc ps -aq); do if docker inspect "$id" | grep -qF "$(password)"; then fail "a password stands in the settings of a container"; fi; done
if dc exec -T app sh -c 'ls /run/start' | grep -q db_password; then fail "the application holds the password of the database owner"; fi
dc exec -T app sh -ec '[ "$(id -u)" != 0 ] && grep -q "^CapEff:.0*$" /proc/1/status && grep -q "^NoNewPrivs:.1$" /proc/1/status' || fail "it has a special right"
for part in app db; do [ "$(docker inspect "$(dc ps -q $part)" --format '{{.HostConfig.Privileged}} {{.HostConfig.NetworkMode}}')" = "false rooksaga-install_default" ] || fail "$part uses the network of the server"; done
# A new start and an update keep everything, and the setup stays closed.
was=$(password); dc down >/dev/null 2>&1; up; [ "$(password)" = "$was" ] || fail "the password changed"
curl -fsS -b "$work/cookies" "$at/auth/me" | grep -q '"name":"Sky"' || fail "the account is gone after a new start"
[ "$(status "$at/setup")" = 404 ] && [ "$(setup "$code")" = 404 ] || fail "the setup is open again"
dc logs --no-log-prefix --since 1m app | grep -q "enter this code" && fail "it shows a code although there is an account"
dc down -v >/dev/null 2>&1
# With an access provider in .env there is no setup page at all.
cat > "$work/.env" <<'S'
AUTH_PLUGIN=oidc
OIDC_ORIGIN=https://club.example.org
OIDC_ISSUER=https://login.example.org/application/o/club/
OIDC_CLIENT_ID=club
OIDC_CLIENT_SECRET=invented-and-never-used
OIDC_ADMIN_GROUP=board
S
up; [ "$(status "$at/setup")" = 404 ] && [ "$(status "$at/")" = 303 ] || fail "the setup page is there beside an access provider"
if dc logs app | grep -q "enter this code"; then fail "it shows a code beside an access provider"; fi
echo "One file is enough"
