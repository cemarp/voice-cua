#!/bin/bash
# Builds build/VoiceCUA.app. Does nothing when the sources are unchanged, because a
# rebuild changes the binary and may cost the user the macOS permission grants.
# --force rebuilds anyway.
set -euo pipefail
cd "$(dirname "$0")"
ID=local.voicecua.helper
APP=build/VoiceCUA.app
STAMP=build/.sources.sha256
HASH=$(cat Sources/*.swift Info.plist build.sh | shasum -a 256 | cut -d' ' -f1)

if [[ "${1:-}" != "--force" && -f $STAMP && "$(cat $STAMP)" == "$HASH" ]] \
   && codesign --verify --strict "$APP" 2>/dev/null; then
  echo "unchanged: $PWD/$APP"
  exit 0
fi

TMP=build/tmp.$$
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/VoiceCUA.app/Contents/MacOS"
cp Info.plist "$TMP/VoiceCUA.app/Contents/Info.plist"
swiftc -O -whole-module-optimization -swift-version 5 -target arm64-apple-macos26.0 \
  Sources/*.swift -o "$TMP/VoiceCUA.app/Contents/MacOS/VoiceCUA"
codesign --force --sign - --identifier "$ID" \
  -r="designated => identifier \"$ID\"" "$TMP/VoiceCUA.app"
codesign --verify --strict "$TMP/VoiceCUA.app"
# The bundle path stays fixed; the old bundle goes away only once the new one is complete.
rm -rf "$APP"
mv "$TMP/VoiceCUA.app" "$APP"
echo "$HASH" > "$STAMP"
echo "built: $PWD/$APP"
