#!/bin/bash
# Mac-side, private Actions artifact channel. Uses an existing GitHub CLI login.
# Without a name it looks after the first server. "bash mac-sync.sh club" looks after another one, with its own settings and memory.
set -euo pipefail
umask 077
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
repo=rooksaga/rooksaga
base="$HOME/Library/Application Support/Rooksaga"
name=${1:-}
[[ "$name" =~ ^([a-z0-9][a-z0-9-]{0,30})?$ ]] || { echo "A server has a short name of small letters, digits and hyphens." >&2; exit 1; }
state="$base${name:+/servers/$name}"
[[ -z "$name" || -f "$state/settings" ]] || { echo "There are no settings for this server. Write them into $state/settings" >&2; exit 1; }
# An existing installation can keep its own server name and folder. They belong here, not in Git.
[[ ! -f "$state/settings" ]] || . "$state/settings"
host=${ROOKSAGA_HOST:-rooksaga-dev}
folder=${ROOKSAGA_FOLDER:-/opt/rooksaga}
follow=${ROOKSAGA_FOLLOW:-everything}
[[ "$folder" =~ ^/[A-Za-z0-9/_-]+$ ]] || exit 1
[[ "$follow" == everything || "$follow" == releases ]] || { echo "ROOKSAGA_FOLLOW is \"everything\" or \"releases\". Nothing was installed." >&2; exit 1; }
sshcmd=(ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 "$host")
# Every version is the newest merge. A release is the newest merge that changed the number in RELEASE.
wanted() {
  if [[ "$follow" == releases ]]; then gh api "repos/$repo/commits?sha=develop&path=RELEASE&per_page=1" --jq '.[0].sha'
  else gh api "repos/$repo/commits/develop" --jq .sha; fi
}
sha=$(wanted)
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || exit 1
mkdir -p "$state" "$base/releases"
if [[ -f "$state/last" && "$(cat "$state/last")" == "$sha" ]]; then exit 0; fi
release=
if [[ "$follow" == releases ]]; then
  release=$(gh api "repos/$repo/contents/RELEASE?ref=$sha" -H "Accept: application/vnd.github.raw").0
  [[ "$release" =~ ^[0-9]+\.[0-9]+\.0$ ]] || exit 1
  # Never back to an older version. What runs there is newer, for example because the server followed every version until now.
  running=$("${sshcmd[@]}" "cd $folder && docker inspect --format '{{index .Config.Labels \"org.opencontainers.image.version\"}}' \"\$(ROOKSAGA_IMAGE=none docker compose -f compose.release.yaml ps -q app)\"" || true)
  [[ "$running" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "The server does not say which version it runs. Nothing was installed." >&2; exit 1; }
  if [[ "$running" != "$release" && "$(printf '%s\n' "$running" "$release" | sort -V | tail -n 1)" == "$running" ]]; then
    echo "The server runs $running, which is newer than the release $release. It waits for the next release."; exit 0
  fi
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
file="$base/releases/rooksaga-$release.tar.gz"
if [[ -z "$release" || ! -s "$file" ]]; then
  run=$(gh api "repos/$repo/actions/workflows/test.yml/runs?branch=develop&event=push&head_sha=$sha&status=success" --jq '.workflow_runs[0].id // empty')
  [[ "$run" =~ ^[0-9]+$ ]] || { echo "Waiting for a successful development build"; exit 0; }
  gh run download "$run" --repo "$repo" --name preview --dir "$tmp" ||
    { [[ -z "$release" ]] || echo "GitHub keeps a build for seven days, and release $release is not stored here. Run its build again: gh run rerun $run --repo $repo" >&2; exit 1; }
  test -s "$tmp/preview.tar"
  gzip -c "$tmp/preview.tar" > "$tmp/preview.tar.gz"
  # A release is stored as soon as it is here, because the build is deleted at GitHub.
  if [[ -n "$release" ]]; then mv "$tmp/preview.tar.gz" "$file"; else file="$tmp/preview.tar.gz"; fi
fi
[[ "$(wanted)" == "$sha" ]] || exit 1
"${sshcmd[@]}" "docker load" < "$file"
image="ghcr.io/$repo:sha-$sha"
label() { echo "\$(docker image inspect --format '{{index .Config.Labels \"org.opencontainers.image.$1\"}}' '$image')"; }
check="test \"$(label revision)\" = '$sha'"
[[ -z "$release" ]] || check="$check && test \"$(label version)\" = '$release'"
"${sshcmd[@]}" "$check" || { echo "This is not the version that was asked for: $file. Delete it, and the next run fetches it again." >&2; exit 1; }
"${sshcmd[@]}" "cd $folder && bash update-dev.sh \"\$(docker image inspect --format '{{.Id}}' '$image')\"" ||
  { echo "Not installed. The server keeps what it runs." >&2; exit 1; }
if [[ -z "$release" ]]; then
  version=$("${sshcmd[@]}" "docker image inspect --format '{{index .Config.Labels \"org.opencontainers.image.version\"}}' '$image'")
  # A release is kept here too, in case that the server is lost.
  if [[ "$version" =~ ^[0-9]+\.[0-9]+\.0$ ]]; then mv "$file" "$base/releases/rooksaga-$version.tar.gz"; fi
fi
printf '%s\n' "$sha" > "$state/last"
