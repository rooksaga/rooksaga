#!/usr/bin/env bash
# Installs Rooksaga twice with the Ansible role on this machine. The second time nothing may change, and no secret may be in what it says.
# ROOKSAGA_IMAGE names the image. Everything it starts is taken away again.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d); at=127.0.0.1:${ROOKSAGA_PORT:-8094}
image=${ROOKSAGA_IMAGE:?Name the image}; unset ROOKSAGA_IMAGE ROOKSAGA_PORT AUTH_PLUGIN
export COMPOSE_PROJECT_NAME=rooksaga-ansible ANSIBLE_NOCOLOR=1 ANSIBLE_LOCALHOST_WARNING=0 ANSIBLE_ROLES_PATH="$here/install/ansible/roles"
dc() { (cd "$work/rooksaga" && docker compose "$@" </dev/null); }
trap 'dc down -v >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
fail() { echo "FAIL $1"; exit 1; }
printf -- '- hosts: localhost\n  connection: local\n  gather_facts: false\n  roles: [rooksaga]\n' > "$work/play.yml"; mkdir "$work/blueprints"
cat > "$work/values.yml" <<V
rooksaga_address: https://club.example.org
rooksaga_folder: $work/rooksaga
rooksaga_image: $image
rooksaga_compose: file://$here/install/compose.yaml
rooksaga_port: $at
rooksaga_authentik_folder: $work/blueprints
rooksaga_authentik_owner: "$(id -u)"
V
runs() { ansible-playbook -vvv -i localhost, "$work/play.yml" -e "@$work/values.yml" "$@" >"$work/log" 2>&1 </dev/null; }
runs || { tail -30 "$work/log"; fail "the role does not work"; }
curl -fsS "http://$at/setup" | grep -q "Use your access provider" || fail "nobody can choose the sign-in"
grep -q 'address: https://club.example.org' "$work/blueprints/rooksaga.yaml" && ! grep -q 'address: https://rooksaga.example.org' "$work/blueprints/rooksaga.yaml" || fail "the ready file does not hold the address"
if grep -q "client_secret:" "$work/blueprints/rooksaga.yaml"; then fail "the ready file names a secret that nobody gave"; fi
runs || { tail -30 "$work/log"; fail "the role does not work twice"; }
grep -q 'changed=0 ' "$work/log" || { grep "changed\|PLAY RECAP" "$work/log" | tail -20; fail "the second time something changed"; }
# With a secret that has signs of its own. One value alone is refused, before anything is written.
secret='inv$ented-and-never"used'
runs -e rooksaga_oidc_issuer=https://login.example.org/o/club/ && fail "an issuer alone is taken"; grep -q "Give all of them or none" "$work/log" || fail "it does not say what is missing"
cat >> "$work/values.yml" <<V
rooksaga_oidc_issuer: https://login.example.org/o/club/
rooksaga_oidc_admin_group: board
rooksaga_oidc_client_secret: '$secret'
V
for turn in first second; do
  runs || { tail -30 "$work/log" | grep -v -F "$secret"; fail "the role does not work with an access provider"; }
  if grep -F -e "$secret" -e 'ented-and-never' "$work/log" >/dev/null; then fail "the secret stands in what it says"; fi
done
grep -q 'changed=0 ' "$work/log" || fail "the second time something changed with an access provider"
[ "$(dc exec -T app printenv OIDC_CLIENT_SECRET)" = "$secret" ] || fail "the secret arrives in another form"
grep -q -F 'client_secret: "inv$ented-and-never\"used"' "$work/blueprints/rooksaga.yaml" && [ "$(stat -c %a "$work/blueprints/rooksaga.yaml")" = 600 ] || fail "the provider does not get the same secret, or others can read it"
[ "$(curl -s -o /dev/null -w '%{http_code}' "http://$at/setup")" = 401 ] || fail "the setup is open beside an access provider"
echo "The Ansible role installs it, and a second time changes nothing"
