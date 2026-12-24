#!/usr/bin/env bash
# The number of this version. RELEASE holds the first two numbers. The merge that changes it ends in .0, and every later one counts on.
set -euo pipefail
cd "$(dirname "$0")"
first=$(git log -1 --format=%H -- RELEASE)
if [[ -n "$first" ]]; then echo "$(cat RELEASE).$(git rev-list --count "$first..HEAD")"; else echo "0.0.$(git rev-list --count HEAD)"; fi
