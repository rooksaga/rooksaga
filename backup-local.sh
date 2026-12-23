#!/usr/bin/env bash
# Run as the Compose operator on the VM. Never mount .env in the web app.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
base="$HOME/.local/share/rooksaga/backups"
mkdir -p "$base"
export GPG_TTY="${GPG_TTY:-$(tty || true)}"
case "${1:-}" in
  create)
    test -s .env && test ! -L .env || { echo "Private .env required" >&2; exit 1; }
    temp=$(mktemp -d "$base/.pending-XXXXXXXX")
    trap 'rm -rf -- "$temp" "$temp.gpg"' EXIT
    cp .env "$temp/.env"
    if test -f DEPLOYED_COMMIT; then cp DEPLOYED_COMMIT "$temp/"; else echo unknown > "$temp/DEPLOYED_COMMIT"; fi
    docker compose exec -T db pg_dump -U postgres -Fc postgres > "$temp/postgres.dump"
    docker compose exec -T db pg_restore -l < "$temp/postgres.dump" > /dev/null
    cmp -s .env "$temp/.env" || { echo "Configuration changed. Retry." >&2; exit 1; }
    (cd "$temp"; sha256sum .env postgres.dump DEPLOYED_COMMIT > SHA256SUMS)
    file="$base/backup-$(date -u +%Y%m%dT%H%M%SZ)-${temp##*-}.tar.gpg"
    tar -C "$temp" -cf - . | gpg --no-symkey-cache --symmetric --cipher-algo AES256 -o "$temp.gpg"
    mv "$temp.gpg" "$file"
    echo "$file"
    ;;
  unpack)
    file=${2:?Supply the absolute path to a trusted backup}
    temp=$(mktemp -d "$base/recovery-XXXXXXXX")
    trap 'rm -rf -- "$temp"' EXIT
    gpg --no-symkey-cache --decrypt "$file" | tar -C "$temp" -xf - ./.env ./postgres.dump ./DEPLOYED_COMMIT ./SHA256SUMS
    (cd "$temp"; sha256sum -c SHA256SUMS)
    trap - EXIT
    echo "Verified private recovery directory: $temp"
    ;;
  *) echo "Usage: bash backup-local.sh create | unpack /absolute/path.tar.gpg" >&2; exit 2;;
esac
