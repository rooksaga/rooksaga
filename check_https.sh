#!/usr/bin/env bash
# The installation with the second file: Caddy in front, one name, https, and no way around it. ROOKSAGA_IMAGE names the image.
# For a name that ends in .localhost Caddy makes the certificate itself, so nobody outside is asked. All of it is taken away again.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
export ROOKSAGA_IMAGE=${ROOKSAGA_IMAGE:?Name the image}
unset ACCOUNTS APP_STORE_TENANT APP_STORE_ADMIN AUTH_PLUGIN ROOKSAGA_PORT ROOKSAGA_DOMAIN
port=8443
dc() { (cd "$work" && docker compose -p rooksaga-https "$@" </dev/null); }
trap 'dc down -v >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
fail() { echo "FAIL $1"; exit 1; }
cp "$here/install/compose.yaml" "$here/install/compose.https.yaml" "$work/"
# Only this test takes other ports, so that it can run beside something else.
printf 'services:\n  web:\n    ports: !override ["127.0.0.1:%s:443", "127.0.0.1:8081:80"]\n' $port > "$work/ports.yaml"
name() { printf 'COMPOSE_FILE=compose.yaml:compose.https.yaml:ports.yaml\nROOKSAGA_DOMAIN=%s\n' "$1" > "$work/.env"; }
page() { local host=$1; shift; curl --max-time 8 -sk --resolve "$host:$port:127.0.0.1" --resolve "$host:8081:127.0.0.1" "$@"; }
up() {
  dc up -d --quiet-pull >"$work/log" 2>&1 || { cat "$work/log"; dc logs --tail 30; fail "it does not start"; }
  for _ in $(seq 40); do page "$1" -f "https://$1:$port/ready" >/dev/null 2>&1 && return; sleep 1; done
  dc logs --tail 30; fail "https://$1 does not answer"
}
printf 'COMPOSE_FILE=compose.yaml:compose.https.yaml\n' > "$work/.env"
if dc config >"$work/log" 2>&1; then fail "it starts without a name"; fi
grep "ROOKSAGA_DOMAIN" "$work/log" >/dev/null || fail "it does not say that the name is missing"

a=rooksaga.localhost; name $a; up $a
[ -z "$(docker port "$(dc ps -q app)")" ] || fail "somebody can go around Caddy"
page $a -L "https://$a:$port/" | grep "Start fresh" >/dev/null || fail "the first page does not come by https"
[ "$(page $a -o /dev/null -w '%{http_code}' "http://$a:8081/")" = 308 ] || fail "http does not lead to https"
code=$(dc logs --no-log-prefix app | sed -n 's/.*enter this code: //p' | tail -1); word=$(openssl rand -hex 12)
[ "$(page $a -c "$work/cookies" -o /dev/null -w '%{http_code}' -H "Origin: https://$a:$port" -d "code=$code&place=Garden+club&name=Sky" --data-urlencode "password=$word" --data-urlencode "again=$word" "https://$a:$port/setup")" = 303 ] || fail "the setup does not work"
[ "$(awk '/__Host-/ {print $4}' "$work/cookies" | head -1)" = TRUE ] || fail "the sign-in would also travel without https"
page $a -f -b "$work/cookies" "https://$a:$port/auth/me" | grep '"name":"Sky"' >/dev/null || fail "nobody is signed in"

# Another name later: everything is still there.
b=stars.localhost; name $b; up $b
page $b "https://$b:$port/" -L | grep "Start fresh" >/dev/null && fail "after another name it begins from the start" || true
[ "$(dc exec -T db psql -U postgres -Atc "SELECT count(*) FROM schema_versions" | tr -d '\r')" -gt 70 ] || fail "the records are gone"
echo "Https: one name is enough, Caddy is the only way in, and another name keeps everything."
