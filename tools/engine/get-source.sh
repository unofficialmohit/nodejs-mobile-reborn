#!/usr/bin/env bash
# Make the Node.js source this library is built from: download the release in
# engine/node-version.txt, then add everything in engine/ to it.
#
# Usage:
#   tools/engine/get-source.sh [--light] [folder]      # default build/node-source
#
# --light downloads only the files the patches touch, a few MB instead of
# 250 MB. That is enough to check or update the patches, but not to build.
#
# Environment:
#   NODE_REPO    where to download from (default: nodejs/node on GitHub)
#   See apply-changes.sh for the others.
#
# If a patch conflicts, the message says how to carry on.
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
LIGHT=
if [ "${1:-}" = "--light" ]; then LIGHT=1; shift; fi
SOURCE=${1:-"$ROOT/build/node-source"}
NODE_REPO=${NODE_REPO:-https://github.com/nodejs/node.git}
NODE=$(cat "$ROOT/engine/node-version.txt")

if [ -e "$SOURCE" ]; then
  echo "error: $SOURCE already exists; remove it or choose another folder" >&2
  exit 1
fi
mkdir -p "$(dirname -- "$SOURCE")"

echo "Downloading Node.js $NODE from $NODE_REPO..."
clone=(git clone -q -c advice.detachedHead=false --depth 1 --branch "$NODE")
if [ -n "$LIGHT" ]; then
  "${clone[@]}" --filter=blob:none --no-checkout "$NODE_REPO" "$SOURCE"
  # The leading slash makes git match from the top folder only.
  sed -n 's#^diff --git a/.* b/#/#p' "$ROOT"/engine/changes/*.patch | sort -u \
    | git -C "$SOURCE" sparse-checkout set --no-cone --stdin
  git -C "$SOURCE" checkout -q HEAD
else
  "${clone[@]}" "$NODE_REPO" "$SOURCE"
fi
git -C "$SOURCE" config user.name node-js-mobile-reborn
git -C "$SOURCE" config user.email node-js-mobile-reborn@invalid

"$ROOT/tools/engine/apply-changes.sh" "$SOURCE"
