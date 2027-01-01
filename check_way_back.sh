#!/usr/bin/env bash
# One installation makes a backup, and restore.sh brings it into a second, empty one. With compose.release.yaml, as RESTORE.md says.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
# What is set around this check would win over the .env of each installation.
unset ACCOUNTS APP_STORE_TENANT APP_STORE_ADMIN AUTH_PLUGIN ROOKSAGA_PORT COMPOSE_PROJECT_NAME ${!OIDC_@}
export ROOKSAGA_IMAGE=${ROOKSAGA_IMAGE:?Name the image} COMPOSE_FILE=compose.release.yaml
login=$(openssl rand -hex 16)
from() { (cd "$work/from" && COMPOSE_PROJECT_NAME=rooksaga-from docker compose "$@" </dev/null); }
to() { (cd "$work/to" && COMPOSE_PROJECT_NAME=rooksaga-to docker compose "$@" </dev/null); }
trap 'from down -v >/dev/null 2>&1 || true; to down -v >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
fail() { echo "FAIL $1"; exit 1; }
for place in from to; do
  mkdir -p "$work/$place"; (umask 077; mkdir "$work/$place/secrets")
  cp "$here/compose.release.yaml" "$here/restore.sh" "$here/emergency.sh" "$work/$place/"
  for name in db_password app_password; do openssl rand -hex 32 | tr -d '\n' > "$work/$place/secrets/$name"; chmod 444 "$work/$place/secrets/$name"; done
done
ACCOUNT="{\"guide\":{\"tenant\":\"club\",\"token\":\"$login\",\"role\":\"administrator\"}}"
printf "ROOKSAGA_IMAGE=%s\nROOKSAGA_PORT=8086\nAPP_STORE_TENANT=club\nAPP_STORE_ADMIN=basic:guide\nACCOUNTS='%s'\n" "$ROOKSAGA_IMAGE" "$ACCOUNT" > "$work/from/.env"
printf "ROOKSAGA_IMAGE=%s\nROOKSAGA_PORT=8087\n" "$ROOKSAGA_IMAGE" > "$work/to/.env"
ready() { for _ in $(seq 40); do curl --max-time 3 -fsS "http://127.0.0.1:$1/ready" >/dev/null 2>&1 && return; sleep 1; done; fail "port $1 is not ready"; }
ask() { port=$1; shift; curl --max-time 30 -fsS -u "guide:$login" -H 'X-Rooksaga: 1' -H 'Content-Type: application/json' "$@" "http://127.0.0.1:$port$path"; }
from up -d >"$work/log" 2>&1 || { tail -20 "$work/log"; fail "it does not start"; }
ready 8086
# The key of a connected app makes the main key too.
from exec -T app python -c 'from core import vault; vault.write(vault.folder()/"telescope.json","made up for the observatory")' || fail "a private file cannot be saved"
path=/settings/backup/key ask 8086 -d '{}' > "$work/answer"
sed -E 's/.*(AGE-SECRET-KEY-1[A-Z0-9]+).*/\1/' "$work/answer" > "$work/key"
path=/settings/backup/check ask 8086 -d "{\"key\":\"$(cat "$work/key")\"}" >/dev/null
path=/settings/history ask 8086 -d '{"logs":90,"versions":null,"revision":0}' >/dev/null
path=/settings/backup/file ask 8086 > "$work/rooksaga.tar.age"
path=/settings/backup/way ask 8086 -d '{"way":"open"}' >/dev/null
path=/settings/backup/file ask 8086 > "$work/open.tar.gz"
# Both go to a real server and back, one over SMB and one over NFS. What came back is restored.
mkdir -m 777 "$work/carry"; cp "$work/rooksaga.tar.age" "$work/carry/to-smb"; cp "$work/open.tar.gz" "$work/carry/to-nfs"; chmod 644 "$work"/carry/*
(cd "$here" && CARRY="$work/carry" bash check_targets.sh) || fail "a target does not work"
cp "$work/carry/from-smb" "$work/rooksaga.tar.age"; cp "$work/carry/from-nfs" "$work/open.tar.gz"
if from logs app 2>&1 | grep "AGE-SECRET" >/dev/null; then fail "the recovery key stands in the log"; fi
(cd "$work/to" && COMPOSE_PROJECT_NAME=rooksaga-to bash restore.sh "$work/rooksaga.tar.age" "$work/key" </dev/null) >"$work/log" 2>&1 || { tail -20 "$work/log"; fail "the restore stops"; }
count=$(sed -n 's/^Restored: .*, \([0-9]*\) rows in .*/\1/p' "$work/log")
[ "${count:-0}" -gt 0 ] || fail "it does not say what came back"
if grep -q "$login\|AGE-SECRET" "$work/log"; then fail "a secret stands in the output"; fi
to up -d >"$work/log" 2>&1 || { tail -20 "$work/log"; fail "the new one does not start"; }
ready 8087
path=/settings/history ask 8087 | grep -q '"logs":90' || fail "what was saved is not there"
# The new installation has the old main key, so it opens what the old one saved.
said=$(to exec -T app python -c 'from core import vault; print(vault.text(vault.folder()/"telescope.json"))') || fail "the key of a connected app does not open"
[ "$said" = "made up for the observatory" ] || fail "the key of a connected app came back changed"
main() { "$1" exec -T app sha256sum /var/lib/rooksaga-key/main; }
old=$(main from) && new=$(main to) || fail "a main key is missing"
[ "$old" = "$new" ] || fail "the main key is another one"
if (cd "$work/to" && COMPOSE_PROJECT_NAME=rooksaga-to bash restore.sh "$work/rooksaga.tar.age" "$work/key" </dev/null) >"$work/log" 2>&1; then fail "an installation in use was overwritten"; fi
grep -q "not empty" "$work/log" || { tail -5 "$work/log"; fail "it does not say why"; }
# The same without encryption: no key is asked for, and it says what is missing.
to down -v >/dev/null 2>&1
printf "ROOKSAGA_IMAGE=%s\nROOKSAGA_PORT=8087\n" "$ROOKSAGA_IMAGE" > "$work/to/.env"
(cd "$work/to" && COMPOSE_PROJECT_NAME=rooksaga-to bash restore.sh "$work/open.tar.gz" </dev/null) >"$work/log" 2>&1 || { tail -20 "$work/log"; fail "the restore without a key stops"; }
grep -q "connect the apps again" "$work/log" || fail "it does not say what is missing"
# No account came along. It starts, lets nobody in, and the code from the server opens it.
to up -d >"$work/log" 2>&1 || { tail -20 "$work/log"; fail "it does not start without a sign-in"; }
ready 8087
at() { curl -s --max-time 10 -o /dev/null -w '%{http_code}' "$@"; }
[ "$(at -u "guide:$login" http://127.0.0.1:8087/inventory)" = 503 ] || fail "somebody gets in without a sign-in"
code=$(cd "$work/to" && COMPOSE_PROJECT_NAME=rooksaga-to bash emergency.sh | sed -n 's/^    //p')
key=$(curl -s --max-time 10 -D - -o /dev/null --data-urlencode "code=$code" http://127.0.0.1:8087/emergency | sed -n 's/^set-cookie: \(__Host-rooksaga-emergency=[^;]*\).*/\1/Ip')
[ -n "$key" ] && [ "$(at -H "Cookie: $key" http://127.0.0.1:8087/settings/backup)" = 200 ] || fail "emergency access does not open"
(cd "$work/to" && COMPOSE_PROJECT_NAME=rooksaga-to bash emergency.sh end >/dev/null)
[ "$(at -H "Cookie: $key" http://127.0.0.1:8087/settings/backup)" = 503 ] || fail "emergency access does not end"
if to logs app 2>&1 | grep "$code" >/dev/null; then fail "the code stands in the log"; fi
# An invented major change: two later versions, of which the first is kept as a bridge. The old backup goes through it.
last=$(ls "$here"/[0-9][0-9][0-9].sql | tail -1); last=$(basename "$last" .sql); one=$(printf %03d $((10#$last+1))); two=$(printf %03d $((10#$last+2)))
mkdir "$work/one" "$work/two"
printf -- '-- development-additive\nCREATE TABLE invented_star (id bigint PRIMARY KEY, name text NOT NULL);\nINSERT INTO invented_star VALUES (1,%s);\n' "'Vega'" > "$work/one/$one.sql"
printf 'ALTER TABLE invented_star RENAME COLUMN name TO called;\n' > "$work/two/$two.sql"
printf '[{"step":"%s.sql","version":"0.0.2","image":"rooksaga-check:one"}]\n' "$two" > "$work/two/bridges.json"
trap 'from down -v >/dev/null 2>&1 || true; to down -v >/dev/null 2>&1 || true; docker image rm rooksaga-check:now rooksaga-check:one rooksaga-check:two >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
docker tag "$ROOKSAGA_IMAGE" rooksaga-check:now
printf 'FROM rooksaga-check:now\nENV BUILD_VERSION=0.0.2\nCOPY *.sql /app/\n' | docker build -q -t rooksaga-check:one -f - "$work/one" >/dev/null
printf 'FROM rooksaga-check:one\nENV BUILD_VERSION=0.0.3\nCOPY *.sql bridges.json /app/\n' | docker build -q -t rooksaga-check:two -f - "$work/two" >/dev/null
to down -v >/dev/null 2>&1; export ROOKSAGA_IMAGE=rooksaga-check:two
printf "ROOKSAGA_PORT=8087\n" > "$work/to/.env"
(cd "$work/to" && COMPOSE_PROJECT_NAME=rooksaga-to bash restore.sh "$work/rooksaga.tar.age" "$work/key" </dev/null) >"$work/log" 2>&1 || { tail -20 "$work/log"; fail "the way over the bridge stops"; }
grep -q "goes through version 0.0.2 first" "$work/log" && grep -q "^Restored: version 0.0.2 " "$work/log" || { tail -20 "$work/log"; fail "it did not go over the bridge"; }
if grep -q "$login\|AGE-SECRET" "$work/log"; then fail "a secret stands in the output"; fi
rows() { sed -n "s/$1/\1/p" "$work/log"; }
# As many rows as the direct way brought, and the one that the later version added.
[ "$(rows '^Version 0.0.2 converted \([0-9]*\) rows.*')" = "$count" ] && [ "$(rows '^Restored: .*, \([0-9]*\) rows in .*')" = $((count+1)) ] || { tail -20 "$work/log"; fail "the counts are not the same"; }
to up -d >"$work/log" 2>&1 || { tail -20 "$work/log"; fail "it does not start after the bridge"; }
ready 8087
path=/settings/history ask 8087 | grep -q '"logs":90' || fail "what was saved is not there after the bridge"
said=$(to exec -T app python -c 'from core import vault; print(vault.text(vault.folder()/"telescope.json"))') && [ "$said" = "made up for the observatory" ] || fail "the key of a connected app is lost on the bridge"
[ "$(to exec -T db psql -U postgres -Atc 'SELECT called FROM invented_star')" = Vega ] || fail "the major change did not arrive"
[ -z "$(docker ps -aq --filter name=rooksaga-bridge)" ] || fail "the kept build still runs"
echo "The way back works"
