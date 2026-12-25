#!/usr/bin/env bash
# Which version mac-sync.sh installs where. GitHub and the two servers are pretended, no address is asked.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
D=$(mktemp -d)
trap 'rm -rf "$D"' EXIT
export D HOME="$D/home" PATH="$D/bin:$PATH"
base="$HOME/Library/Application Support/Rooksaga"
mkdir -p "$D/bin" "$D/servers" "$base/servers/club"
fail() { echo "FAIL $*"; exit 1; }
sha() { printf '%040d' "$1"; }
# History: one line for each merge, "number version", the newest last. built: the merges whose build GitHub still has.
cat > "$D/bin/gh" <<'MOCK'
#!/bin/bash
line() { printf '%040d\n' "$1"; }
case "$*" in
*"commits?sha=develop&path=RELEASE"*) line "$(grep '\.0$' "$D/history" | tail -n 1 | cut -d' ' -f1)";;
*"commits/develop"*) line "$(tail -n 1 "$D/history" | cut -d' ' -f1)";;
*"contents/RELEASE?ref="*) n=$(sed 's/.*ref=0*\([0-9]*\).*/\1/' <<<"$*"); sed -n "s/^$n \(.*\)\.0$/\1/p" "$D/history";;
*"/runs?"*) sed 's/.*head_sha=0*\([0-9]*\)&.*/\1/' <<<"$*";;
"run download "*) echo "$3" >> "$D/fetched"; grep -qx "$3" "$D/built" || exit 1; echo "$3 $(sed -n "s/^$3 //p" "$D/history")" > "${@: -1}/preview.tar";;
*) echo "gh $*" >&2; exit 1;;
esac
MOCK
# A server keeps the version it runs in a file, and what was sent to it in another one.
cat > "$D/bin/ssh" <<'MOCK'
#!/bin/bash
while [[ "$1" == -o ]]; do shift 2; done
at="$D/servers/$1"; order=$2
case "$order" in
"docker load") gzip -dc > "$at.sent" || exit 1;;
*"ps -q app"*) cat "$at";;
"test "*) read -r n version < "$at.sent"; [[ "$order" == *"= '$(printf '%040d' "$n")'"* ]] || exit 1; [[ "$order" == *image.version*"= '$version'"* || "$order" != *image.version* ]];;
*"bash update-dev.sh"*) [[ ! -e "$at.broken" ]] || exit 1; cut -d' ' -f2 "$at.sent" > "$at"; cat "$at" >> "$at.installed";;
*"image.version"*) cut -d' ' -f2 "$at.sent";;
*) echo "ssh $order" >&2; exit 1;;
esac
MOCK
chmod +x "$D/bin/gh" "$D/bin/ssh"
merge() { echo "$1 $2" >> "$D/history"; echo "$1" >> "$D/built"; }
sync() { bash "$here/mac-sync.sh" "$@" > "$D/said" 2>&1; }
runs() { [[ "$(cat "$D/servers/$1")" == "$2" ]] || fail "$1 runs $(cat "$D/servers/$1") and not $2: $(cat "$D/said")"; }
echo "ROOKSAGA_HOST=bench" > "$base/settings"
printf 'ROOKSAGA_HOST=club\nROOKSAGA_FOLLOW=releases\n' > "$base/servers/club/settings"
echo 0.0.9 > "$D/servers/bench"; echo 0.0.9 > "$D/servers/club"

merge 10 0.1.0; sync; sync club; runs bench 0.1.0; runs club 0.1.0
for n in 11 12 13; do merge $n "0.1.$((n-10))"; sync; sync club; done
runs bench 0.1.3; runs club 0.1.0; [[ "$(wc -l < "$D/servers/club.installed")" -eq 1 ]] || fail "a version between two releases was installed"
[[ "$(cat "$base/last")" == "$(sha 13)" && "$(cat "$base/servers/club/last")" == "$(sha 10)" ]] || fail "the servers share their memory"
echo "PASS every version on one server, releases on the other"

# The next release came, more merges followed, and GitHub has deleted its build. The copy that the other server left is enough.
merge 14 0.2.0; sync; merge 15 0.2.1; sync; : > "$D/built"; rm "$D/fetched"; sync club; runs club 0.2.0; runs bench 0.2.1
[[ ! -e "$D/fetched" ]] || fail "it was fetched although it is stored here"
merge 16 0.3.0; : > "$D/built"; if sync club; then fail "a missing build counts as done"; fi
grep -q "Run its build again: gh run rerun 16" "$D/said" && runs club 0.2.0 || fail "it does not say what to do: $(cat "$D/said")"
echo 16 > "$D/built"; sync club; runs club 0.3.0; [[ -s "$base/releases/rooksaga-0.3.0.tar.gz" ]] || fail "the release is not stored"
echo "PASS a release is stored, and installed after GitHub has deleted it"

# Never back. A server that followed every version stays on what it runs until a newer release exists.
merge 17 0.3.1; sync; echo "ROOKSAGA_FOLLOW=releases" >> "$base/settings"; rm "$base/last"; sync || fail "waiting counts as an error"
runs bench 0.3.1; grep -q "runs 0.3.1, which is newer than the release 0.3.0" "$D/said" || fail "it does not say why it waits"
merge 18 0.4.0; merge 19 0.4.1; sync; runs bench 0.4.0
for n in 20 21; do merge $n "0.$((n-11)).0"; sync club; runs club "0.$((n-11)).0"; done
echo "PASS never back to an older version, and 0.10 is newer than 0.9"

# What does not fit is refused, and tried again the next time.
merge 22 0.11.0
for wrong in "7 0.11.0" "22 0.7.0"; do echo "$wrong" | gzip > "$base/releases/rooksaga-0.11.0.tar.gz"; if sync club; then fail "the build $wrong was installed"; fi; done
runs club 0.10.0; grep -q "not the version that was asked for" "$D/said" || fail "it does not say what is wrong"; rm "$base/releases/rooksaga-0.11.0.tar.gz"
touch "$D/servers/club.broken"; if sync club; then fail "a failed update counts as done"; fi; runs club 0.10.0; rm "$D/servers/club.broken"; sync club; runs club 0.11.0
echo "no version" > "$D/servers/club"; merge 23 0.12.0; if sync club; then fail "it installs without knowing what runs"; fi; echo 0.11.0 > "$D/servers/club"
echo "ROOKSAGA_FOLLOW=release" >> "$base/servers/club/settings"; if sync club; then fail "a wrong word is accepted"; fi; grep -q "Nothing was installed" "$D/said" && runs club 0.11.0 || fail "a wrong word installs something"
if sync nobody; then fail "a server without settings is accepted"; fi; if sync "../club"; then fail "a path is accepted as a name"; fi
echo "PASS a wrong file, a wrong word and an unknown server install nothing"
