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
cp "$here/install/compose.yaml" "$here/restore.sh" "$work/"
up
[ "$(status -L "$at/")" = 200 ] && grep -q "Start fresh" "$work/page" && grep -q "Restore a backup" "$work/page" || fail "the first page does not offer both ways"
helper() { dc ps -a --format '{{.State}} {{.ExitCode}}' helper; }
[ "$(helper)" = "running 0" ] || fail "the helper does not wait in an empty installation"
code=$(dc logs --no-log-prefix app | sed -n 's/.*enter this code: //p' | tail -1); [ ${#code} = 14 ] || fail "the log shows no code"
word=$(openssl rand -hex 12)
setup() { status -c "$work/cookies" -d "code=$1&place=Garden+club&name=Sky" --data-urlencode "password=$word" --data-urlencode "again=$word" "$at/setup"; }
[ "$(setup AAAA-AAAA-AAAA)" = 403 ] || fail "a wrong code is not refused"
[ "$(setup "$code")" = 303 ] || fail "the right code does not work"
curl -fsS -b "$work/cookies" "$at/auth/me" | grep -q '"role":"administrator"' || fail "the first account is no administrator"
for _ in $(seq 20); do [ "$(helper)" = "exited 0" ] && break; sleep 1; done; [ "$(helper)" = "exited 0" ] || fail "the helper is still there although somebody uses the installation"
# Nothing secret in the logs, the settings of the containers or the folder.
password() { dc exec -T app cat /run/start/app_password; }
for s in "$word" "$(password)"; do if dc logs 2>&1 | grep -F "$s" >/dev/null; then fail "a password stands in the log"; fi; done
for id in $(dc ps -aq); do if docker inspect "$id" | grep -F "$(password)" >/dev/null; then fail "a password stands in the settings of a container"; fi; done
if dc exec -T app sh -c 'ls /run/start' | grep db_password >/dev/null; then fail "the application holds the password of the database owner"; fi
dc exec -T app sh -ec '[ "$(id -u)" != 0 ] && grep -q "^CapEff:.0*$" /proc/1/status && grep -q "^NoNewPrivs:.1$" /proc/1/status' || fail "it has a special right"
for part in app db; do [ "$(docker inspect "$(dc ps -q $part)" --format '{{.HostConfig.Privileged}} {{.HostConfig.NetworkMode}}')" = "false rooksaga-install_default" ] || fail "$part uses the network of the server"; done
# A new start and an update keep everything, and the setup stays closed.
was=$(password); dc down >/dev/null 2>&1; up; [ "$(password)" = "$was" ] || fail "the password changed"
curl -fsS -b "$work/cookies" "$at/auth/me" | grep -q '"name":"Sky"' || fail "the account is gone after a new start"
cp "$work/cookies" "$work/kept"
[ "$(status "$at/setup")" = 404 ] && [ "$(setup "$code")" = 404 ] || fail "the setup is open again"
dc logs --no-log-prefix --since 1m app | grep "enter this code" >/dev/null && fail "it shows a code although there is an account"
# A backup comes back into an empty installation, with restore.sh and the same file. The account with a password is in no backup.
ask() { curl --max-time 30 -fsS -b "$work/kept" -H 'X-Rooksaga: 1' -H 'Content-Type: application/json' "$@"; }
ask -d '{"way":"open"}' "$at/settings/backup/way" >/dev/null && ask "$at/settings/backup/file" > "$work/open.tar.gz" || fail "it makes no backup"
places() { dc exec -T db psql -U postgres -Atc "SELECT count(*) FROM schema_versions" -c "SELECT string_agg(DISTINCT action,',') FROM rescue_event WHERE action='way'"; dc exec -T db pg_dump -U postgres --data-only -t inventory_revision postgres | grep -c "Garden club"; }
had=$(places); dc down -v >/dev/null 2>&1
(cd "$work" && COMPOSE_PROJECT_NAME=rooksaga-install bash restore.sh "$work/open.tar.gz" </dev/null) >"$work/log" 2>&1 || { tail -20 "$work/log"; fail "the backup does not come back"; }
up; [ "$(places)" = "$had" ] || fail "something is missing after the restore"
[ "$(status -L "$at/setup")" = 200 ] && grep -q "Create my account" "$work/page" || fail "nobody can make a new account after the restore"
ended() { for _ in $(seq 20); do [ "$(helper)" = "exited 0" ] && return; sleep 1; done; fail "the helper is still there although $1"; }
ended "a backup came back"
# The same in the browser, with an encrypted backup of an installation that has other settings. Nothing is filled in here.
rm -f "$work/.env"; dc down -v >/dev/null 2>&1; up
# What the first page sends: the code, then one line and the file.
json() { python3 -c 'import json,sys; print(json.dumps(dict(zip(sys.argv[1::2],sys.argv[2::2]))))' "$@"; }
sends() { status -H 'X-Rooksaga: 1' "$@"; }
opens() { sends -H 'Content-Type: application/json' -d "$(json code "$1")" "$at/setup/backup/open"; }
says() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2],""))' "$work/page" "$1"; }
brings() { # FILE KEY
  [ "$(opens "$code")" = 200 ] || fail "the right code does not open the restore"
  ticket=$(says ticket); { json ticket "$ticket" key "$2"; cat "$1"; } > "$work/body"
  [ "$(sends --data-binary "@$work/body" "$at/setup/backup")" = 200 ] || fail "the file is not taken"
  for _ in $(seq 60); do sends -H 'Content-Type: application/json' -d "$(json ticket "$ticket")" "$at/setup/backup/state" >/dev/null; [ "$(says state)" = works ] || return 0; sleep 1; done
  fail "the restore does not end"
}
code=$(dc logs --no-log-prefix app | sed -n 's/.*enter this code: //p' | tail -1)
[ "$(status "$at/setup/backup")" = 200 ] && grep -q "Recovery key" "$work/page" || fail "there is no page to restore a backup"
[ "$(status -H "Host: rooksaga.example.org" "$at/setup/backup")" = 200 ] && ! grep -q "<form" "$work/page" || fail "it asks for the key on an address that is not encrypted"
[ "$(opens AAAA-AAAA-AAAA)" = 403 ] || fail "a wrong code opens the restore"
[ "$(sends --data-binary '{"ticket":"no","key":""}' "$at/setup/backup")" = 422 ] || fail "it takes something that is no backup"
dc run --rm --no-deps -T app python -c 'from core import rescue; print(*rescue.new_key())' > "$work/keys"
read -r key public < "$work/keys"; wrong=$(dc run --rm --no-deps -T app python -c 'from core import rescue; print(rescue.new_key()[0])')
# The backup from before, with the settings of an access provider, encrypted for this key.
python3 - "$work/open.tar.gz" "$work/with.tar" <<'P'
import io, json, sys, tarfile
was = tarfile.open(sys.argv[1])
with tarfile.open(sys.argv[2],"w") as out:
    for m in was:
        raw = was.extractfile(m).read()
        if m.name == "settings.json":
            raw = json.dumps(json.loads(raw)|dict(AUTH_PLUGIN="oidc",APP_STORE_ADMIN="oidc:nobody",OIDC_ORIGIN="https://club.example.org",OIDC_ISSUER="https://login.example.org/application/o/club/",OIDC_CLIENT_ID="club",OIDC_CLIENT_SECRET="invented-and-never-used",OIDC_ADMIN_GROUP="board")).encode()
            m.size = len(raw)
        out.addfile(m,io.BytesIO(raw))
P
docker run --rm -i --entrypoint age "$ROOKSAGA_IMAGE" -r "$public" < "$work/with.tar" > "$work/new.tar.age"
head -c 3000 "$work/new.tar.age" > "$work/half.tar.age"
key_files() { dc exec -T app sh -c 'cat /var/lib/rooksaga-key/* 2>/dev/null | sha256sum; ls -A /var/lib/muninn-private /var/lib/rooksaga-handover'; }
before=$(key_files)
brings "$work/new.tar.age" "$wrong"; [ "$(says state)" = failed ] && says text | grep "does not open" >/dev/null || fail "a wrong key has no message of its own"
brings "$work/half.tar.age" "$key"; [ "$(says state)" = failed ] || fail "half a file came back"
[ "$(key_files)" = "$before" ] && [ "$(status "$at/setup/new")" = 200 ] && [ "$(helper)" = "running 0" ] || fail "a restore that failed left something behind"
brings "$work/new.tar.age" "$key"; [ "$(says state)" = done ] || { cat "$work/page"; fail "the backup does not come back in the browser"; }
for _ in $(seq 60); do sleep 1; [ "$(status "$at/setup")" = 401 ] && break; done
[ "$(places)" = "$had" ] || fail "something is missing after the restore in the browser"
signs() { [ "$(status "$at/setup")" = 401 ] && [ "$(status "$at/setup/backup")" = 401 ] && [ "$(status "$at/")" = 303 ] || fail "the sign-in of the backup does not count $1"; }
signs "after the restore"; ended "a backup came back"
for s in "$key" invented-and-never-used; do
  if dc logs 2>&1 | grep -F "$s" >/dev/null; then fail "a secret of the restore stands in the log"; fi
  if dc exec -T app sh -c 'cat /var/lib/rooksaga-key/* /var/lib/muninn-private/* /tmp/* 2>/dev/null' | grep -aF "$s" >/dev/null; then fail "a secret of the restore lies on the disk"; fi
done
[ -z "$(dc exec -T app ls -A /var/lib/rooksaga-handover)" ] || fail "the file of the restore is still there"
dc down >/dev/null 2>&1; up; signs "after a new start"; ended "it is in use"
# Somebody chose an access provider on the first page (check_first_provider.py does that). The way to a backup is still open then,
# and the chosen sign-in stays, although the backup brings another one and a main key of its own.
dc down -v >/dev/null 2>&1; up
runs() { docker compose -p rooksaga-install -f "$work/compose.yaml" exec -T app "$@"; }
runs python -c 'from core import settings; settings.fill(); settings.choose(dict(ISSUER="https://login.example.org/o/new/",ORIGIN="https://club.example.org",CLIENT_ID="chosen",CLIENT_SECRET="chosen-and-never-used",ADMIN_GROUP="board"))' </dev/null
again() { dc restart app >/dev/null 2>&1; for _ in $(seq 40); do curl --max-time 3 -fsS "$at/ready" >/dev/null 2>&1 && return; sleep 1; done; fail "it does not come back"; }
again; signs "after it was chosen"; [ "$(helper)" = "running 0" ] || fail "the chosen sign-in counts as use"
runs sh -c 'cat > /var/lib/rooksaga-handover/backup' < "$work/new.tar.age"
printf '%s' "$key" | runs python -c 'import sys; from core import settings,bring_back; settings.fill(); print(bring_back.ask(dict(restore=True,key=sys.stdin.read(),own=bool(settings.chosen())),None))' > "$work/log"
grep -q "'done'" "$work/log" || { cat "$work/log"; fail "the backup does not come back beside a chosen sign-in"; }
again; signs "that was chosen"; [ "$(places)" = "$had" ] || fail "something is missing after the restore beside a chosen sign-in"
[ "$(runs python -c 'from core import settings; c=settings.chosen(); print(c["OIDC_CLIENT_ID"],c["OIDC_CLIENT_SECRET"])' </dev/null)" = "chosen chosen-and-never-used" ] || fail "the backup replaced the chosen sign-in"
ended "a backup came back"
# As a program such as Ansible installs it: the sign-in stands in .env, and an administrator chooses the backup in the browser.
# The sign-in of the new installation stays, although the backup brings another one.
dc down -v >/dev/null 2>&1
printf "AUTH_PLUGIN=basic\nACCOUNTS='%s'\n" '{"sky":{"tenant":"home","token":"skyskyskyskyskyskyskyskysky","role":"administrator"},"rain":{"tenant":"home","token":"rainrainrainrainrainrainrain","role":"reader"}}' > "$work/.env"
up; sky=(-u sky:skyskyskyskyskyskyskyskysky); rain=(-u rain:rainrainrainrainrainrainrain)
[ "$(status "${rain[@]}" "$at/")" = 200 ] && grep -q "not set up yet" "$work/page" || fail "a reader does not hear that nothing is set up"
[ "$(status "${rain[@]}" "$at/setup/backup")" = 403 ] && [ "$(status "$at/setup/backup")" = 401 ] || fail "somebody else than an administrator may restore"
[ "$(status "${sky[@]}" "$at/")" = 200 ] && grep -q "Restore a backup" "$work/page" || fail "the administrator does not get the choice"
status "${sky[@]}" "$at/auth/me" >/dev/null; [ "$(helper)" = "running 0" ] || fail "a sign-in alone counts as use"
sends() { status "${sky[@]}" -H 'X-Rooksaga: 1' "$@"; }; code=
brings "$work/new.tar.age" "$key"; [ "$(says state)" = done ] || { cat "$work/page"; fail "the backup does not come back beside a sign-in of its own"; }
for _ in $(seq 60); do sleep 1; [ "$(status "${sky[@]}" "$at/setup")" = 404 ] && break; done
[ "$(places)" = "$had" ] && [ "$(status "${sky[@]}" "$at/inventory")" = 200 ] && grep -q "Garden club" "$work/page" || fail "the administrator does not see what came back"
[ "$(status "${rain[@]}" "$at/inventory")" = 200 ] || fail "the sign-in of the new installation does not count any more"
ended "a backup came back"
rm -f "$work/.env"; dc down -v >/dev/null 2>&1
# With an access provider in .env nobody gets to the setup without signing in there.
cat > "$work/.env" <<'S'
AUTH_PLUGIN=oidc
OIDC_ORIGIN=https://club.example.org
OIDC_ISSUER=https://login.example.org/application/o/club/
OIDC_CLIENT_ID=club
OIDC_CLIENT_SECRET=invented-and-never-used
OIDC_ADMIN_GROUP=board
S
up; [ "$(status "$at/setup")" = 401 ] && [ "$(status "$at/setup/new")" = 401 ] && [ "$(status "$at/")" = 303 ] || fail "the setup is open beside an access provider"
if dc logs app | grep "enter this code" >/dev/null; then fail "it shows a code beside an access provider"; fi
echo "One file is enough"
