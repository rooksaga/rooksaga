#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
dir="$HOME/Library/Application Support/Rooksaga"
mkdir -p "$dir" "$HOME/Library/LaunchAgents"
install -m 700 mac-sync.sh "$dir/mac-sync.sh"
file="$HOME/Library/LaunchAgents/com.rooksaga.sync.plist"
test ! -e "$file" || { echo "Review existing agent before replacing it"; exit 1; }
plutil -create xml1 "$file"
plutil -insert Label -string com.rooksaga.sync "$file"
plutil -insert ProgramArguments -xml '<array><string>/bin/bash</string></array>' "$file"
plutil -insert ProgramArguments.1 -string "$dir/mac-sync.sh" "$file"
plutil -insert StartInterval -integer 300 "$file"
plutil -insert StandardErrorPath -string "$dir/sync.err" "$file"
plutil -lint "$file"
launchctl bootstrap "gui/$(id -u)" "$file"
