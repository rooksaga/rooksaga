#!/bin/bash
# Mac-side, private Actions artifact channel. Uses an existing GitHub CLI login.
set -euo pipefail
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
repo=rooksaga/rooksaga
state="$HOME/Library/Application Support/Rooksaga"
# An existing installation can keep its own server name and folder. They belong here, not in Git.
[[ ! -f "$state/settings" ]] || . "$state/settings"
host=${ROOKSAGA_HOST:-rooksaga-dev}
folder=${ROOKSAGA_FOLDER:-/opt/rooksaga}
[[ "$folder" =~ ^/[A-Za-z0-9/_-]+$ ]] || exit 1
sshcmd=(ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 "$host")
head_sha() { gh api "repos/$repo/commits/develop" --jq .sha; }
sha=$(head_sha)
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || exit 1
run=$(gh api "repos/$repo/actions/workflows/test.yml/runs?branch=develop&event=push&head_sha=$sha&status=success" --jq '.workflow_runs[0].id // empty')
[[ "$run" =~ ^[0-9]+$ ]] || { echo "Waiting for a successful development build"; exit 0; }
mkdir -p "$state"
if [[ -f "$state/last" && "$(cat "$state/last")" == "$sha" ]]; then exit 0; fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
gh run download "$run" --repo "$repo" --name preview --dir "$tmp"
test -s "$tmp/preview.tar"
[[ "$(head_sha)" == "$sha" ]] || exit 1
gzip -c "$tmp/preview.tar" | "${sshcmd[@]}" "docker load"
image="ghcr.io/$repo:sha-$sha"
"${sshcmd[@]}" "cd $folder && test \"\$(docker image inspect --format '{{index .Config.Labels \"org.opencontainers.image.revision\"}}' '$image')\" = '$sha' && bash update-dev.sh \"\$(docker image inspect --format '{{.Id}}' '$image')\""
version=$("${sshcmd[@]}" "docker image inspect --format '{{index .Config.Labels \"org.opencontainers.image.version\"}}' '$image'")
# A release is kept here too, in case that the server is lost.
if [[ "$version" =~ ^[0-9]+\.[0-9]+\.0$ ]]; then mkdir -p "$state/releases"; gzip -c "$tmp/preview.tar" > "$state/releases/rooksaga-$version.tar.gz"; fi
printf '%s\n' "$sha" > "$state/last"
