#!/bin/sh
# Tells Rooksaga what this computer is: maker, model, serial number, processor, memory, system, and the MAC
# addresses of its network cards. Nothing about files, users, programs or what somebody does.
# It only reads, shows everything first, and sends nothing without your yes.
#
#   sh computer.sh                     shows the report, so that you can paste it
#   sh computer.sh https://…           shows it, asks, and sends it. The token is asked for once and kept for you only.
#   sh computer.sh https://… --yes     sends without asking, for a regular report
set -eu
LC_ALL=C; export LC_ALL
clean() { tr -d '\000-\037\\"' | cut -c1-200; }
out=""
say() { [ -z "$2" ] || out="$out${out:+,
}  \"$1\": \"$(printf %s "$2" | clean)\""; }
number() { case "$2" in ''|*[!0-9]*) ;; *) out="$out${out:+,
}  \"$1\": $2";; esac; }

if [ "$(uname)" = Darwin ]; then
  hardware=$(system_profiler SPHardwareDataType 2>/dev/null)
  part() { printf '%s\n' "$hardware" | sed -n "s/^ *$1: //p" | head -1; }
  product=$(ioreg -c IOPlatformDevice -r -d1 -n product 2>/dev/null | sed -n 's/.*"product-name" = <"\(.*\)">.*/\1/p' | head -1)
  say maker Apple
  say model "${product:-$(part 'Model Name') $(part 'Model Identifier')}"
  say serial "$(part 'Serial Number (system)')"
  say processor "$(sysctl -n machdep.cpu.brand_string 2>/dev/null)"
  number cpu_count "$(sysctl -n hw.ncpu 2>/dev/null)"
  number memory_bytes "$(sysctl -n hw.memsize 2>/dev/null)"
  say software macOS
  say version "$(sw_vers -productVersion 2>/dev/null)"
  say mac "$(networksetup -listallhardwareports 2>/dev/null | sed -n 's/^Ethernet Address: \([0-9a-fA-F:]\{17\}\)$/\1/p' | sort -u | paste -sd, - | sed 's/,/, /g')"
else
  board=/sys/class/dmi/id
  about() { cat "$board/$1" 2>/dev/null || true; }
  if [ -r /sys/firmware/devicetree/base/model ]; then model=$(tr -d '\000' < /sys/firmware/devicetree/base/model); else model=$(about product_name); fi
  say maker "$(about sys_vendor)"
  say model "$model"
  # Only an administrator of the computer can read it. Without it, everything else still works.
  say serial "$(about product_serial)"
  say processor "$(sed -n 's/^model name[^:]*: //p' /proc/cpuinfo | head -1)"
  number cpu_count "$(getconf _NPROCESSORS_ONLN 2>/dev/null)"
  number memory_bytes "$(awk '/^MemTotal:/{printf "%.0f",$2*1024}' /proc/meminfo)"
  say software "$(. /etc/os-release 2>/dev/null; printf %s "${NAME:-Linux}")"
  say version "$(. /etc/os-release 2>/dev/null; printf %s "${VERSION_ID:-}")"
  # Real network cards only. Bridges and virtual cards belong to no device.
  say mac "$(for card in /sys/class/net/*; do [ -e "$card/device" ] && cat "$card/address"; done 2>/dev/null | sort -u | paste -sd, - | sed 's/,/, /g')"
fi
report="{
$out
}"
printf '%s\n' "$report"
[ $# -gt 0 ] || exit 0

case "$1" in https://*|http://localhost*|http://127.0.0.1*) ;; *) echo "Use an address that begins with https://" >&2; exit 2;; esac
if [ "${2:-}" != --yes ]; then
  printf 'Send this to %s? [y/N] ' "$1" >&2; read -r answer </dev/tty; case "$answer" in y|Y|yes) ;; *) echo "Nothing was sent." >&2; exit 0;; esac
fi
keep="${XDG_CONFIG_HOME:-$HOME/.config}/rooksaga"; umask 077
if [ ! -s "$keep/report-token" ]; then
  printf 'Token from the page of this computer: ' >&2; stty -echo </dev/tty; read -r token </dev/tty; stty echo </dev/tty; echo >&2
  mkdir -p "$keep"; printf '%s\n' "$token" > "$keep/report-token"
fi
# The token goes in through a file, so that no other program sees it in the list of processes.
answer=$(printf 'header = "Authorization: Bearer %s"\n' "$(cat "$keep/report-token")" |
  curl -sS --config - --max-time 20 -H 'X-Rooksaga: 1' -H 'Content-Type: application/json' --data-binary "$report" -w '\n%{http_code}' "${1%/}/report")
code=$(printf '%s\n' "$answer" | tail -1)
case "$code" in
  200) echo "Saved. $(printf '%s\n' "$answer" | sed '$d')" >&2;;
  401) rm -f "$keep/report-token"; echo "The token is not valid any more. Create a new one on the page of this computer." >&2; exit 1;;
  30?|404|405) echo "Rooksaga was not reached (answer $code). A sign-in gate may stand in front of it. It has to let /report through. You can paste the report on the page instead." >&2; exit 1;;
  *) echo "Not saved (answer $code). $(printf '%s\n' "$answer" | sed '$d' | cut -c1-300)" >&2; exit 1;;
esac
