#!/usr/bin/env bash
# Run the library's test on the connected Android device or emulator.
# Needs build/android/, see README.md. Logs go to build/test-results/.
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."

node=$(cat engine/node-version.txt)
library=$(cat VERSION)
mkdir -p build/test-results
failed=
# Twice, because Node.js can only end once in a process.
for ending in stop error; do
  echo "--- Node.js ends with: $ending"
  log=build/test-results/android-$ending.log
  adb logcat -c || true
  adb logcat -v threadtime > "$log" &
  logcat=$!
  passed=true
  (cd platforms/android && ./gradlew :library:connectedDebugAndroidTest \
    -Pandroid.testInstrumentationRunnerArguments.nodeVersion="$node" \
    -Pandroid.testInstrumentationRunnerArguments.libraryVersion="$library" \
    -Pandroid.testInstrumentationRunnerArguments.ending="$ending" "$@") || passed=
  sleep 2 # until the last lines have arrived
  kill "$logcat" || true
  wait "$logcat" || true

  # The first run is the one with the JavaScript tests.
  if [ "$ending" = stop ]; then
    tests/report.py Android "$log" || passed=
  fi
  if [ -z "$passed" ]; then
    failed=true
    echo "--- What Node.js and Android said, from $log"
    grep -aE ' [VDIWEF] (node|NodeRuntime|AndroidRuntime|DEBUG|libc|TestRunner) *:' "$log" | tail -n 300 || true
    echo "::error title=Android library::The test failed when Node.js ended with: $ending"
  fi
done
[ -z "$failed" ]
