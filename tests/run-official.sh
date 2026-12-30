#!/usr/bin/env bash
# Run the tests that Node.js itself has, about 7000, with the library built here.
# tests/official/run.py explains what counts as a failure.
#
# Usage: tests/run-official.sh android|ios|computer [test...]
#   A test is written like parallel/test-fs-read or parallel/test-fs-*.
#
#   android   needs Linux, a connected x86_64 emulator, build/android/x86_64/ and
#             the NDK
#   ios       needs an Apple Silicon Mac, an iOS simulator and build/ios/simulator/
#   computer  uses the Node.js installed here, to try this script. It should have
#             the version in engine/node-version.txt.
#
# Environment: JOBS=<number of tests at the same time>
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."

where=${1:-}
[ $# -eq 0 ] || shift
unset TERM # some tests of the REPL fail with "dumb", which build machines have
tree=$PWD/build/official-tests
case "$where" in
  # The device has no build folder. With the same path on both sides, the tests
  # need no translation.
  android) name=Android tree=/data/local/tmp/node-tests ;;
  ios)     name=iOS ;;
  computer) name=Computer ;;
  *) sed -n '5,15s/^# \{0,1\}//p' "${BASH_SOURCE[0]}" >&2; exit 1 ;;
esac

# This replaces files on the device, so it must never be somebody's phone.
if [ "$where" = android ] && [ "$(adb shell getprop ro.hardware) $(adb shell uname -m)" != "ranchu x86_64" ]; then
  echo "error: adb is not connected to exactly one emulator with an x86_64 processor" >&2
  exit 1
fi

hash=$(cat engine/source-hash.txt)
if [ -e "$tree" ] && [ "$(cat "$tree/out/source-hash.txt")" != "$hash" ]; then
  echo "error: $tree has another version of Node.js; remove it" >&2
  exit 1
fi
if [ ! -e "$tree" ]; then
  mkdir -p "$(dirname -- "$tree")" 2> /dev/null || {
    echo "error: run this first: sudo mkdir -p -m 777 $(dirname -- "$tree")" >&2; exit 1; }
  tools/engine/get-source.sh --light "$tree"
  # What the tests read besides their own files.
  git -C "$tree" sparse-checkout add /test/ /tools/ /lib/ /src/ /doc/ /benchmark/ '/*.*' \
    /deps/{acorn,amaro,cjs-module-lexer,minimatch,npm,undici}/ '/deps/sqlite/*.h' /deps/uv/include/ \
    /deps/corepack/package.json /deps/v8/src/objects/intl-objects.h
fi

# Always new, so that no compiler ever writes into a node that is linked here.
program=$tree/out/Release
rm -rf "$program"
mkdir -p "$program"
echo "$hash" > "$tree/out/source-hash.txt"
case "$where" in
  android)
    version=$(sed -n 's/^ *ndkVersion.*"\(.*\)".*/\1/p' platforms/android/library/build.gradle.kts)
    # The device has no C++ library to share.
    compiler=("$(echo "${ANDROID_HOME:?}/ndk/$version"/toolchains/llvm/prebuilt/*/bin/x86_64-linux-android24-clang++)"
              -static-libstdc++)
    cp build/android/x86_64/libnode.so "$program/"
    "${compiler[@]}" tests/official/node.cc -L "$program" -lnode -Wl,-rpath,"\$ORIGIN" -o "$program/node"
    # Android looks for the functions of Node.js only in libraries that the addon
    # names itself. docs/guides.md says the same to the authors of addons.
    native=("${compiler[@]}" -shared -fPIC -L "$program" -lnode)
    ;;
  ios)
    compiler=(xcrun -sdk iphonesimulator clang++ -target arm64-apple-ios16.5-simulator)
    cp -R build/ios/simulator/NodeMobile.framework "$program/"
    "${compiler[@]}" tests/official/node.cc -F "$program" -framework NodeMobile \
      -Wl,-rpath,@executable_path -o "$program/node"
    native=("${compiler[@]}" -bundle -undefined dynamic_lookup)
    mkdir "$program/shared"
    {
      echo '#!/bin/bash'
      tests/simulator-environment.sh "$program/shared"
      printf 'exec %q "$@"\n' "$program/node"
    } > "$program/start"
    ;;
  computer)
    ln -sf "$(node -p process.execPath)" "$program/node"
    native=(c++ -fPIC)
    if [ "$(uname)" = Darwin ]; then native+=(-bundle -undefined dynamic_lookup); else native+=(-shared); fi
    ;;
esac
tests/official/run.py --compile "$tree" "${native[@]}"

start=$program/node
if [ "$where" = ios ]; then
  chmod +x "$program/start"
  start=$program/start
elif [ "$where" = android ]; then
  echo "Copying the tests to the device..."
  tar -C "$tree" --exclude=.git -cf "$tree.tar" .
  adb push "$tree.tar" "$tree.tar" > /dev/null
  adb shell "rm -rf $tree && mkdir -p $tree && tar -C $tree -xf $tree.tar && rm $tree.tar && mkdir -p $program/home $program/tmp"
  rm "$tree.tar"
  # The system is stricter with this folder than with the folders of an app. The
  # images of the emulator without Google Play allow to turn that off.
  adb shell su 0 setenforce 0 || echo "Local socket files may not work in these tests."
  export ANDROID_NODE=$program
  start=$PWD/tests/official/android-node.sh
fi

# From a folder that is also on the device.
echo "The $name version is $(cd "$tree" && "$start" -p 'process.version + " on " + process.platform + " " + process.arch')"
exec tests/official/run.py "$name" "$tree" "$start" --passed "tests/official/passed-$where.txt" \
  --ordinary "$(command -v node || true)" ${JOBS:+--jobs "$JOBS"} "$@"
