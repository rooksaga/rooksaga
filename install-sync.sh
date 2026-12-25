#!/bin/bash
# Runs mac-sync.sh every five minutes. With a name for another server than the first one.
set -eu
umask 077
cd "$(dirname "$0")"
name=${1:-}
[[ "$name" =~ ^([a-z0-9][a-z0-9-]{0,30})?$ ]] || { echo "A server has a short name of small letters, digits and hyphens."; exit 1; }
dir="$HOME/Library/Application Support/Rooksaga"
state="$dir${name:+/servers/$name}"
test -z "$name" || test -f "$state/settings" || { echo "Write the settings of this server into $state/settings first"; exit 1; }
label="com.rooksaga.sync${name:+.$name}"
file="$HOME/Library/LaunchAgents/$label.plist"
test ! -e "$file" || { echo "Review existing agent before replacing it"; exit 1; }
mkdir -p "$state" "$HOME/Library/LaunchAgents"
install -m 700 mac-sync.sh "$dir/mac-sync.sh"
plutil -create xml1 "$file"
plutil -insert Label -string "$label" "$file"
plutil -insert ProgramArguments -xml '<array><string>/bin/bash</string></array>' "$file"
plutil -insert ProgramArguments.1 -string "$dir/mac-sync.sh" "$file"
test -z "$name" || plutil -insert ProgramArguments.2 -string "$name" "$file"
plutil -insert StartInterval -integer 300 "$file"
plutil -insert StandardErrorPath -string "$state/sync.err" "$file"
plutil -lint "$file"
launchctl bootstrap "gui/$(id -u)" "$file"
