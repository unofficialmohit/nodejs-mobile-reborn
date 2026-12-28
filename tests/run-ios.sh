#!/usr/bin/env bash
# Run the library's test on an iPhone simulator.
# Needs build/ios/NodeMobile.xcframework, see README.md. Logs go to
# build/test-results/.
#
# Environment: SIMULATOR=<udid> to choose one (default: a new one, removed after)
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."

# Test the framework built here, not the one released last. Put back afterwards.
saved=$(mktemp)
cp Package.swift "$saved"
created=
cleanup() {
  cp "$saved" Package.swift
  rm -f "$saved" "${started:-}"
  [ -z "$created" ] || xcrun simctl delete "$created" || true
}
trap cleanup EXIT
tools/release/set-swift-download.py local

if [ -z "${SIMULATOR:-}" ]; then
  # The newest iOS, on any iPhone that it supports.
  read -r runtime device <<< "$(xcrun simctl list -j runtimes | python3 -c '
import json, sys
runtimes = [r for r in json.load(sys.stdin)["runtimes"]
            if r["isAvailable"] and r.get("platform") == "iOS"]
newest = max(runtimes, key=lambda r: [int(n) for n in r["version"].split(".")])
phones = [d for d in newest["supportedDeviceTypes"] if d["productFamily"] == "iPhone"]
print(newest["identifier"], phones[0]["identifier"])')"
  created=$(xcrun simctl create node-js-mobile-reborn "$device" "$runtime")
  SIMULATOR=$created
fi
xcrun simctl bootstatus "$SIMULATOR" -b > /dev/null

mkdir -p build/test-results
started=$(mktemp)
# xcodebuild hands variables that start with TEST_RUNNER_ to the test.
export TEST_RUNNER_NODE_VERSION TEST_RUNNER_LIBRARY_VERSION TEST_RUNNER_RESULTS_FILE TEST_RUNNER_ENDING
TEST_RUNNER_NODE_VERSION=$(cat engine/node-version.txt)
TEST_RUNNER_LIBRARY_VERSION=$(cat VERSION)
failed=
# Twice, because Node.js can only end once in a process.
for TEST_RUNNER_ENDING in stop error; do
  echo "--- Node.js ends with: $TEST_RUNNER_ENDING"
  TEST_RUNNER_RESULTS_FILE=$PWD/build/test-results/ios-$TEST_RUNNER_ENDING.log
  rm -f "$TEST_RUNNER_RESULTS_FILE"
  passed=true
  xcodebuild test -scheme node-js-mobile-reborn \
    -destination "platform=iOS Simulator,id=$SIMULATOR" -derivedDataPath build/ios/DerivedData || passed=

  # The first run is the one with the JavaScript tests.
  if [ "$TEST_RUNNER_ENDING" = stop ]; then
    tests/report.py iOS "$TEST_RUNNER_RESULTS_FILE" || passed=
  fi
  if [ -z "$passed" ]; then
    failed=true
    echo "::error title=iOS library::The test failed when Node.js ended with: $TEST_RUNNER_ENDING"
  fi
done

if [ -n "$failed" ]; then
  sleep 10 # macOS takes a moment to write down why a program crashed
  find ~/Library/Logs/DiagnosticReports -name '*.ips' -newer "$started" \
    -exec cp {} build/test-results/ \; || true
  exit 1
fi
