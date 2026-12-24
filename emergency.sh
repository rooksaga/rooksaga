#!/usr/bin/env bash
# bash emergency.sh: a code for one use, when nobody can sign in. bash emergency.sh end: closes it again.
set -euo pipefail
cd "$(dirname "$0")"
export COMPOSE_FILE=${COMPOSE_FILE:-compose.release.yaml}
# The image is needed to read the file only. Nothing is started.
export ROOKSAGA_IMAGE=${ROOKSAGA_IMAGE:-unused}
docker compose exec -T app python emergency.py "${1:-}" </dev/null
