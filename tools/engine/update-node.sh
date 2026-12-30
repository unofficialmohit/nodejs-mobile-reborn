#!/usr/bin/env bash
# Move the library to another Node.js release: sets the new version, raises the
# library's minor version by one, and carries the patches over to the new
# source. With the Node.js it already has, only the last number of the library's
# version goes up. Nothing is committed.
#
# Usage: tools/engine/update-node.sh v26.16.0 [folder]      # default build/node-source
#
# When a patch no longer fits, this stops and says which files to fix and how to
# carry on. After the last patch, run tools/engine/save-changes.py. Then commit
# and push, and the release workflow does the rest.
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
NODE=${1:?usage: tools/engine/update-node.sh <version> [folder]}
SOURCE=${2:-"$ROOT/build/node-source"}

# Checked before anything is changed.
if [ -e "$SOURCE" ]; then
  echo "error: $SOURCE already exists; remove it or choose another folder" >&2
  exit 1
fi

read -r -a taken <<< "$(git -C "$ROOT" tag --list | tr '\n' ' ')"
part=minor
[ "$NODE" != "$(cat "$ROOT/engine/node-version.txt")" ] || part="patch"
version=$("$ROOT/tools/release/bump-version.py" "$part" --node "$NODE" ${taken[0]:+--taken "${taken[@]}"})
echo "Version $version, on Node.js $NODE"

ANY_HASH=1 "$ROOT/tools/engine/get-source.sh" --light "$SOURCE"
"$ROOT/tools/engine/save-changes.py" "$SOURCE"
