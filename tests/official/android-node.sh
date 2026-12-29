#!/usr/bin/env bash
# Stands in for `node` on the computer: starts the real one on the connected
# Android device, in the same folder. run-official.sh has put the files there.
#
# Environment: ANDROID_NODE=<folder on the device with node and libnode.so>
set -euo pipefail

# The settings of a test are in variables, which adb does not pass on.
settings=
while IFS= read -r name; do
  printf -v one '%s=%q ' "$name" "${!name}"
  settings+=$one
done < <(compgen -e | grep -E '^(TEST|NODE|A_SET|B_SET)_')
printf -v folder '%q' "$PWD"
printf -v arguments '%q ' "$@"
# tools/test.py can only stop adb when a test takes too long, so the device has to
# stop the test itself.
limit=70
case "$*" in */test/wpt/*|*/test/pummel/*) limit=800 ;; esac
# adb sets TERM, but run-official.sh wants it gone.
exec adb shell -n "cd $folder && unset TERM && exec env HOME=$ANDROID_NODE/home TMPDIR=$ANDROID_NODE/tmp \
$settings timeout -s KILL $limit $ANDROID_NODE/node $arguments"
