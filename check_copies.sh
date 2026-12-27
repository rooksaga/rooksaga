#!/usr/bin/env bash
# An update of the one-file installation: the last release is filled, updated and converted, and every way that can go wrong is tried.
# The steps that convert something are made up here. ROOKSAGA_IMAGE names this version.
set -Eeuo pipefail
# A pipe never ends in grep -q here: it stops reading early, and that looks like an error of the command before it.
trap 'echo "FAIL line $LINENO: $BASH_COMMAND"' ERR
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
new=${ROOKSAGA_IMAGE:?Name the image}
unset ACCOUNTS APP_STORE_TENANT APP_STORE_ADMIN AUTH_PLUGIN ${!OIDC_@}
export ROOKSAGA_PORT=${ROOKSAGA_PORT:-8093} COMPOSE_PROJECT_NAME=rooksaga-copies COMPOSE_FILE=compose.yaml:small.yaml
at=http://127.0.0.1:$ROOKSAGA_PORT
trap 'cd "$work" && docker compose down -v >/dev/null 2>&1 || true; docker image rm rooksaga-copies:{old,adds,breaks,changes} >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
dc() { docker compose "$@" </dev/null; }
fail() { echo "FAIL $1"; dc logs --tail 15 migrate app 2>/dev/null | grep -v "enter this code" || true; exit 1; }
cd "$work"
# The database lies on a small disk here, so that it can be full.
printf 'volumes: {records: {driver: local, driver_opts: {type: tmpfs, device: tmpfs, o: "size=400m"}}}\n' > small.yaml
old=$(git -C "$here" log --format=%H -1 HEAD~1 -- RELEASE); was=$(git -C "$here" show "$old:RELEASE").0
echo "Release $was, this version, and invented ones after it"
git -C "$here" archive "$old" | docker build -q --build-arg VERSION="$was" -t rooksaga-copies:old - >/dev/null
# Three later versions: one only adds, one stops in the middle, one changes what was there.
last=$(docker run --rm --entrypoint sh "$new" -c 'ls [0-9][0-9][0-9].sql | tail -1'); last=$((10#${last%.sql}))
one=$(printf %03d $((last+1))).sql two=$(printf %03d $((last+2))).sql
printf -- '-- development-additive\nCREATE TABLE invented (id INTEGER);\n' > "$one"
later() { printf 'FROM %s\nENV BUILD_VERSION=%s\nCOPY %s /app/\n' "$new" "$2" "$3" | docker build -q -t "rooksaga-copies:$1" -f - . >/dev/null; }
later adds 97.0.0 "$one"
printf -- '-- development-additive\nINSERT INTO invented VALUES (1);\nSELECT 1/0;\n' > "$two"; later breaks 98.0.0 "$one $two"
printf -- '-- It changes what was there\nALTER TABLE invented RENAME TO invented_anew;\n' > "$two"; later changes 99.0.0 "$one $two"
ready() { for _ in $(seq 40); do curl --max-time 3 -fsS "$at/ready" >/dev/null 2>&1 && return; sleep 1; done; fail "$1 is not ready"; }
run() { ROOKSAGA_IMAGE=$1 dc up -d >log 2>&1 || { cat log; fail "$1 does not start"; }; ready "$1"; }
stops() { if ROOKSAGA_IMAGE=$1 dc up -d >log 2>&1; then fail "$1 starts although it must not"; fi; dc logs --no-log-prefix migrate | grep "$2" >/dev/null || fail "$1 does not say: $2"; }
copies() { ROOKSAGA_IMAGE=$1 dc run --rm --no-deps -T migrate python copies.py "${@:2}" 2>/dev/null; }
count() { copies "$new" | grep -c '^  copy_' || true; }
newest() { copies "$new" | awk -v like="${1:-.}" '$1 ~ /^copy_/ && $0 ~ like && !n++ {print $1}'; }
sql() { dc exec -T db psql -v ON_ERROR_STOP=1 -U postgres -Atqc "$1"; }
data() { dc exec -T db pg_dump -U postgres postgres | grep -v 'restrict ' | sha256sum; }
ask() { path=$1; shift; curl --max-time 30 -fsS -b cookies -H 'X-Rooksaga: 1' -H 'Content-Type: application/json' "$@" "$at$path"; }
item() { revision=$(ask /inventory | python3 -c 'import json,sys; print(json.load(sys.stdin)["revision"])'); ask /inventory -d "{\"revision\":$revision,\"kind\":\"item\",\"name\":\"$1\",\"category\":\"Host\",\"reason\":\"Made up\"}" >/dev/null; }
holds() { [ "$(ask /inventory | python3 -c 'import json,sys; print(" ".join(sorted(i["name"] for i in json.load(sys.stdin)["item"].values())))')" = "$1" ] || fail "$2"; }
# The release, with an account and a record.
git -C "$here" show "$old:install/compose.yaml" > compose.yaml
run rooksaga-copies:old
code=$(dc logs --no-log-prefix app | sed -n 's/.*enter this code: //p' | tail -1); word=$(openssl rand -hex 12)
curl -fsS -c cookies -o /dev/null -d "code=$code&place=Garden+club&name=Sky" --data-urlencode "password=$word" --data-urlencode "again=$word" "$at/setup"
item dome
# This version, with the file as it is now. A copy only if there is something to convert.
cp "$here/install/compose.yaml" .
sql_was=$(sql "SELECT count(*) FROM schema_versions"); run "$new"; holds dome "the update lost something"
had=$(( $(sql "SELECT count(*) FROM schema_versions") > sql_was )); [ "$(count)" = "$had" ] || fail "a copy too many or too few"
run "$new"; [ "$(count)" = "$had" ] || fail "a new start makes a copy"
# It converts something: a copy comes first, and the application cannot open it.
run rooksaga-copies:adds; holds dome "the conversion lost something"; item gate
[ "$(count)" = $((had+1)) ] || fail "no copy before the conversion"
dc exec -T app python -c 'import os,psycopg; psycopg.connect(dbname="'"$(newest)"'",password=open(os.environ["PGPASSWORD_FILE"]).read())' >log 2>&1 && fail "the application opens a copy"
grep -q "permission denied" log || { cat log; fail "the copy is closed for another reason"; }
# Back to the version before without the copy, because the later one only added something. Nothing is lost.
run "$new"; holds "dome gate" "going back lost something"; item pond
run rooksaga-copies:adds; holds "dome gate pond" "going forward lost something"; [ "$(count)" = $((had+1)) ] || fail "a copy without a conversion"
# A step that does not work.
before=$(data); stops rooksaga-copies:breaks "stopped at the step $two. Nothing was changed"
[ "$(data)" = "$before" ] && [ "$(count)" = $((had+1)) ] || fail "an update that stopped left something behind"
run rooksaga-copies:adds; holds "dome gate pond" "the version before does not come back"
# No space for the copy. What fills the disk goes again.
dc exec -T db sh -c 'cd /var/lib/postgresql/data; dd if=/dev/zero of=full bs=1M count=$(( $(df -m . | tail -1 | awk "{print \$4}") - 4 )) 2>/dev/null'
before=$(data); stops rooksaga-copies:changes "There is no space for a copy"
[ "$(data)" = "$before" ] && [ "$(count)" = $((had+1)) ] || fail "an update without space left something behind"
dc exec -T db rm /var/lib/postgresql/data/full
# A step that changes what was there. The version before cannot read it, says so, and the copy leads back.
run rooksaga-copies:changes; item well; holds "dome gate pond well" "the change lost something"
stops rooksaga-copies:adds "Version 99.0.0 converted this database"
[ "$(sql "SELECT to_regclass('invented_anew') IS NOT NULL")" = t ] || fail "a version that refuses changed something"
if copies "$new" "postgres" >log || copies "$new" "copy_20000101_000000" >log; then fail "it takes a name that is no copy"; fi
copy=$(newest); copies "$new" | grep "$copy  version 97.0.0, from" >/dev/null || fail "the list does not say the version"
dc stop app >/dev/null 2>&1; copies "$new" "$copy" >log || fail "it does not go back"
grep -q "image of version 97.0.0" log || { cat log; fail "it does not say what comes next"; }
aside=$(sed -n 's/.*is kept as \(copy_[0-9_]*\)\./\1/p' log)
run rooksaga-copies:adds; holds "dome gate pond" "the copy is not what was there before"
# Nothing was deleted: what was written afterwards lies in a copy too, and comes back the same way.
dc stop app >/dev/null 2>&1; copies "$new" "$aside" >log || fail "what was put aside does not come back"
run rooksaga-copies:changes; holds "dome gate pond well" "what was put aside is not there"
# The last three stay.
for _ in 1 2 3; do sleep 1; copies "$new" "$(newest "version 97")" >log; ROOKSAGA_IMAGE=rooksaga-copies:changes dc up -d >log 2>&1 || fail "it does not convert again"; done
[ "$(count)" = 3 ] || { copies "$new"; fail "not three copies"; }
ready "the last one"; holds "dome gate pond" "the last conversion lost something"
if dc logs 2>&1 | grep -F "$(dc exec -T app cat /run/start/app_password)" >/dev/null; then fail "a password stands in the log"; fi
echo "An update makes a copy first, and there is a way back"
