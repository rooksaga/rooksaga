#!/usr/bin/env bash
# The last release is installed and filled, updated to this version, and taken back with step-back.sh. ROOKSAGA_IMAGE names this version.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
new=${ROOKSAGA_IMAGE:?Name the image}
unset ACCOUNTS APP_STORE_TENANT APP_STORE_ADMIN AUTH_PLUGIN ROOKSAGA_PORT ${!OIDC_@}
export COMPOSE_FILE=compose.release.yaml COMPOSE_PROJECT_NAME=rooksaga-step ROOKSAGA_IMAGE
repo=ghcr.io/rooksaga/rooksaga
login=$(openssl rand -hex 16) was=""
trap 'cd "$work" && docker compose down -v >/dev/null 2>&1 || true; docker image rm $repo:release-0.0.1 $repo:release-9.9.9 rooksaga-step:major $repo:release-$was >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
fail() { echo "FAIL $1"; exit 1; }
# The release before this merge. Before the first one it is the version that the oldest sample backup comes from.
old=$(git -C "$here" log --format=%H -1 HEAD~1 -- RELEASE)
if [[ -n "$old" ]]; then was=$(git -C "$here" show "$old:RELEASE").0; else was=0.0.102; old=$(git -C "$here" rev-list --reverse HEAD | sed -n 102p); fi
echo "Release $was, and back to it from this version"
git -C "$here" archive "$old" | docker build -q --build-arg VERSION="$was" --build-arg REVISION="$old" -t "$repo:release-$was" - >/dev/null
cp "$here/compose.release.yaml" "$here/step-back.sh" "$work/"; cd "$work"
(umask 077; mkdir secrets)
for name in db_password app_password; do openssl rand -hex 32 | tr -d '\n' > "secrets/$name"; chmod 444 "secrets/$name"; done
printf "ROOKSAGA_PORT=8088\nAPP_STORE_TENANT=club\nAPP_STORE_ADMIN=basic:guide\nACCOUNTS='%s'\n" "{\"guide\":{\"tenant\":\"club\",\"token\":\"$login\",\"role\":\"administrator\"}}" > .env
dc() { docker compose "$@" </dev/null; }
ready() { for _ in $(seq 40); do curl --max-time 3 -fsS http://127.0.0.1:8088/ready >/dev/null 2>&1 && return; sleep 1; done; dc logs --tail 20 app; fail "$1"; }
ask() { path=$1; shift; curl --max-time 30 -fsS -u "guide:$login" -H 'X-Rooksaga: 1' -H 'Content-Type: application/json' "$@" "http://127.0.0.1:8088$path"; }
item() { revision=$(ask /inventory | python3 -c 'import json,sys; print(json.load(sys.stdin)["revision"])'); ask /inventory -d "{\"revision\":$revision,\"kind\":\"item\",\"name\":\"$1\",\"category\":\"Host\",\"reason\":\"Made up\"}" >/dev/null; }
names() { ask /inventory | python3 -c 'import json,sys; print(", ".join(sorted(i["name"] for i in json.load(sys.stdin)["item"].values())))'; }
runs() { ask /about | python3 -c 'import json,sys; print(json.load(sys.stdin)["revision"])'; }
image() { docker inspect --format '{{.Image}}' "$(dc ps -q app)"; }
ROOKSAGA_IMAGE=$repo:release-$was; dc up -d >log 2>&1 || { tail -20 log; fail "the release does not start"; }
ready "the release is not ready"; item "Dome before"
# The update, as the updater does it.
ROOKSAGA_IMAGE=$new; dc run --rm --no-deps -T migrate >log 2>&1 || { tail -20 log; fail "the update stops"; }
dc up -d --no-deps app >log 2>&1; ready "the new version is not ready"; item "Dome after"; newer=$(image)
[ "$(names)" = "Dome after, Dome before" ] || fail "the update lost something"
# Looking changes nothing.
bash step-back.sh | grep -qx "  $was" || fail "the release is not listed"
[ "$(image)" = "$newer" ] || fail "looking changed the version"
if bash step-back.sh 7.7.7 >log; then fail "it goes to a release that is not kept"; fi
if bash step-back.sh "latest; id" >log; then fail "it takes something that is no version"; fi
# A step that did more than add.
printf -- '-- not only adding\nSELECT 1;\n' > 999.sql
printf 'FROM %s\nCOPY 999.sql /app/\n' "$new" > Dockerfile && docker build -q -t rooksaga-step:major . >/dev/null
ROOKSAGA_IMAGE=rooksaga-step:major; dc up -d --no-deps app >log 2>&1; ready "the invented version is not ready"
sql() { dc exec -T db psql -v ON_ERROR_STOP=1 -U postgres -Atqc "$1"; }
sql "INSERT INTO schema_versions(version,digest) VALUES (999,'made up')"; major=$(image)
if bash step-back.sh "$was" >log; then fail "it goes back behind a major step"; fi
grep -q "RESTORE.md" log && [ "$(image)" = "$major" ] || { cat log; fail "a major step is not explained, or something changed"; }
sql "DELETE FROM schema_versions WHERE version=999"
ROOKSAGA_IMAGE=$new; dc up -d --no-deps app >log 2>&1; ready "the new version does not come back"
# A kept version that does not start: the one from before runs again. One that knows more than the database is no way back.
printf 'FROM %s\nCMD ["false"]\n' "$new" | docker build -q -t "$repo:release-0.0.1" - >/dev/null
if bash step-back.sh 0.0.1 >log; then fail "a version that does not start counts as done"; fi
grep -q "from before runs again" log && [ "$(image)" = "$newer" ] || { cat log; fail "the version from before does not run again"; }
docker tag rooksaga-step:major "$repo:release-9.9.9"
if bash step-back.sh 9.9.9 >log; then fail "it goes forward"; fi
grep -q "newer than what runs here" log || { cat log; fail "it does not say why"; }
# And back. What was written before and after is there, and work goes on.
bash step-back.sh "$was" >log || { cat log; fail "it does not go back"; }
[ "$(runs)" = "$old" ] || fail "another version runs"
[ "$(names)" = "Dome after, Dome before" ] || fail "going back lost something"
item "Dome later"; [ "$(names)" = "Dome after, Dome before, Dome later" ] || fail "nothing can be saved after going back"
# Forward again, nothing is lost.
ROOKSAGA_IMAGE=$new; dc up -d --no-deps app >log 2>&1; ready "the new version does not start again"
[ "$(names)" = "Dome after, Dome before, Dome later" ] || fail "going forward again lost something"
echo "Going back to a release works"
