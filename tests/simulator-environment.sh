#!/usr/bin/env bash
# Print the variables with which macOS runs a program for the iOS simulator like
# any other, without starting a simulator. It gets the newest iOS that is installed.
#
# Usage: eval "$(tests/simulator-environment.sh FOLDER)"
#   FOLDER exists and is empty. The system expects one that all simulators share.
set -euo pipefail

root=$(xcrun simctl list -j runtimes | python3 -c '
import json, sys
found = [r for r in json.load(sys.stdin)["runtimes"] if r["isAvailable"] and r.get("platform") == "iOS"]
print(max(found, key=lambda r: [int(n) for n in r["version"].split(".")])["runtimeRoot"])')
# The first is for the linker. Without the others, a program that uses
# CoreFoundation is killed when it starts.
printf 'export DYLD_ROOT_PATH=%q SIMULATOR_ROOT=%q SIMULATOR_SHARED_RESOURCES_DIRECTORY=%q\n' \
  "$root" "$root" "${1:?folder}"
