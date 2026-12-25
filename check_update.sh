#!/usr/bin/env bash
set -eu
D=$(mktemp -d)
trap 'rm -rf "$D"' EXIT
cp update-dev.sh "$D"
cd "$D"
cat > docker <<'MOCK'
#!/bin/bash
case "$*" in
"compose "*"ps -q db") echo db;;
"compose "*"ps -q app") echo app;;
"info "*) echo rootless;;
"pull "*|"tag old "*|"tag sha256:"*|"compose "*"config --quiet") :;;
"image inspect "*image.version*) echo "${VERSION:-0.1.3}";;
"tag new "*release-*) echo "$3" >> kept;;
"image inspect "*RepoDigests*) echo ghcr.io/rooksaga/rooksaga@sha256:example;;
"image inspect "*) echo new;;
"inspect "*) cat image;;
"run "*sha256sum*) echo "001.sql same"; if [[ "$ADD" == yes ]]; then echo "002.sql new"; fi;;
"run "*head*) echo "-- development-additive";;
"exec db pg_dump "*-Fc*) [[ -n "$HERE" ]] && echo dump;;
"exec db pg_dump "*) printf "$HERE";;
"run --network none "*) echo copy;;
"exec copy pg_isready "*|"stop copy") :;;
"exec -i copy pg_restore "*) cat >/dev/null;;
"exec copy pg_dump "*) printf "$THERE";;
"run "*"container:copy "*migrate.py) touch copied;;
"compose "*"run "*" migrate") touch moved;;
"exec copy psql "*) echo "001.sql same"; [[ ! -e copied ]] || echo "002.sql new";;
"run "*"ls *.sql") printf '001.sql\n002.sql\n003.sql\n';;
"exec db psql "*) echo "${SCHEMA:-001.sql same}"; [[ ! -e moved ]] || echo "002.sql new";;
"compose "*"up "*) if [[ "$ROOKSAGA_IMAGE" == *previous-local ]]; then echo old > image; else echo new > image; fi;;
*) echo "$*" >&2; exit 1;;
esac
MOCK
printf '#!/bin/bash\n[[ "$FAIL" != yes || "$(cat image)" == old ]]\n' >curl
printf '#!/bin/bash\nexit 0\n' >sleep
printf '#!/bin/bash\n[[ "$BUSY" != yes ]]\n' >flock
chmod +x docker curl sleep flock
export PATH="$D:$PATH"
echo old >image
if BUSY=yes bash update-dev.sh; then exit 1; else test "$?" = 75; fi
if ADD=yes bash update-dev.sh "sha256:$(printf '%064d' 1)"; then exit 1; fi
test -d .migration-backups
test "$(cat image)" = old
# A copy with other rows stops the update. The same rows in another order do not.
add() { ADD=yes HERE='COPY a\none\ntwo\n' THERE="$1" bash update-dev.sh "sha256:$(printf '%064d' 1)"; }
if add 'COPY a\none\nthree\n'; then exit 1; fi
test ! -e moved && test "$(cat image)" = old
add 'COPY a\ntwo\none\n'
test -e moved && test "$(cat image)" = new
rm moved copied; echo old >image
for schema in changed newer; do
  if SCHEMA="$schema" bash update-dev.sh; then exit 1; fi
  test "$(cat image)" = old
done
test "$(cat image)" = old
if FAIL=yes bash update-dev.sh; then exit 1; fi
test "$(cat image)" = old
bash update-dev.sh
test "$(cat image)" = new
bash update-dev.sh
# Only a release is kept under a name of its own.
test ! -e kept
echo old >image; VERSION=0.2.0 bash update-dev.sh
test "$(cat kept)" = ghcr.io/rooksaga/rooksaga:release-0.2.0
