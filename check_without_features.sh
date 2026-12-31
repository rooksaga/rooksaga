#!/usr/bin/env bash
# The proof that the core needs no feature: starts the installation with the folder of each feature that no other one needs
# hidden behind an empty one. ROOKSAGA_IMAGE names the image. Everything it starts is taken away again.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
export ROOKSAGA_IMAGE=${ROOKSAGA_IMAGE:?Name the image} ROOKSAGA_PORT=${ROOKSAGA_PORT:-8092} APP_STORE_TENANT=club APP_STORE_ADMIN=basic:guide
login=$(openssl rand -hex 16)
export ACCOUNTS="{\"guide\":{\"tenant\":\"club\",\"token\":\"$login\",\"role\":\"reviewer\"}}"
dc() { docker compose -p rooksaga-without -f "$work/compose.release.yaml" -f "$work/hidden.yaml" "$@" </dev/null; }
trap 'dc down -v >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
fail() { echo "FAIL $1"; exit 1; }
cp "$here/compose.release.yaml" "$work/"
(umask 077; mkdir "$work/secrets")
for name in db_password app_password; do openssl rand -hex 32 | tr -d '\n' > "$work/secrets/$name"; chmod 444 "$work/secrets/$name"; done
# One line for each feature that nobody needs: its folder, and the address of its script if it has one.
python3 - "$here" > "$work/free" <<'PY'
import json,pathlib,sys
said = {p.parent.name:json.loads(p.read_text()) for p in pathlib.Path(sys.argv[1],"features").glob("*/manifest.json")}
needed = {n for m in said.values() for n in m.get("needs",())}
for key,manifest in sorted(said.items()):
    if key not in needed:
        print(key,manifest.get("script",""))
PY
[ -s "$work/free" ] || fail "no feature was found"
mkdir -m 755 "$work/empty"
printf 'services:\n  app:\n    volumes:\n' > "$work/hidden.yaml"
while read -r key _; do printf '      - %s:/app/features/%s:ro\n' "$work/empty" "$key" >> "$work/hidden.yaml"; done < "$work/free"
at=http://127.0.0.1:$ROOKSAGA_PORT
dc up -d --quiet-pull >"$work/log" 2>&1 || { cat "$work/log"; dc logs --tail 30; fail "it does not start"; }
for i in $(seq 40); do curl --max-time 3 -fsS "$at/ready" >/dev/null 2>&1 && break; sleep 1; done
curl --max-time 5 -fsS "$at/ready" >/dev/null || { dc logs --tail 30 app; fail "it is not ready"; }
status() { curl --max-time 8 -s -o "$work/page" -w '%{http_code}' -u "guide:$login" "$@"; }
[ "$(status "$at/")" = 200 ] && grep -q 'const AREAS=' "$work/page" || fail "the application is not shown"
while read -r key script; do
  dc exec -T app sh -c "[ -z \"\$(ls -A /app/features/$key)\" ]" || fail "the folder of $key is not hidden"
  [ -z "$script" ] && continue
  if grep -qF "src=\"$script\"" "$work/page"; then fail "the page still loads the script of $key"; fi
done < "$work/free"
[ "$(status "$at/inventory")" = 200 ] || fail "the inventory does not answer"
echo "Without its features it works"
