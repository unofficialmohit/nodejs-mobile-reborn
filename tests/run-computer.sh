#!/usr/bin/env bash
# Run the JavaScript tests with the Node.js installed on this computer. It takes
# seconds, and shows whether a test itself is right before a phone has to run it.
#
# Usage: tests/run-computer.sh [area]      an area is a file in nodejs-project/tests,
#                                          such as crypto
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."

mkdir -p build/test-results
node tests/on-device/nodejs-project/run.js "$@" |
  tee build/test-results/computer.log |
  tests/report.py Computer -
