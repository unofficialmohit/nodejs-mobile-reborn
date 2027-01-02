#!/usr/bin/env bash
# Build NodeMobile.framework for one iOS slice.
#
# Run it from the root of a tree made by tools/engine/get-source.sh, on an Apple Silicon
# Mac with Xcode 16.3 or newer.
#
# Usage: tools/mobile/build-ios.sh <slice> <output-dir>
#   slice: device | simulator
#
# Needs Rust with the iOS target installed, for Temporal.
#
# Writes <output-dir>/<slice>/NodeMobile.framework, and the names of its functions
# for crash reports in NodeMobile.framework.dSYM next to it. CONFIGURE_ONLY=1 stops
# after generating the makefiles.
set -euo pipefail

SLICE=${1:?slice} OUT=${2:?output directory}
MIN_IOS=16.5 # keep in step with IPHONEOS_DEPLOYMENT_TARGET in common.gypi

case "$SLICE" in
  device)    sim=false sdk=iphoneos        rust=aarch64-apple-ios     target=arm64-apple-ios$MIN_IOS ;;
  simulator) sim=true  sdk=iphonesimulator rust=aarch64-apple-ios-sim target=arm64-apple-ios$MIN_IOS-simulator ;;
  *) echo "error: unknown slice $SLICE" >&2; exit 1 ;;
esac

# gyp adds the SDK and deployment target for each toolset, so the same clang
# serves both the phone and the tools that run during the build.
export CC=clang CXX=clang++ CC_host=clang CXX_host=clang++
export CARGO_BUILD_TARGET=$rust
# v8_postmortem_support adds symbols for debuggers that read core dumps, which iOS
# does not have. The script that writes them does not see #if, so it also names
# fields that V8 only has with WebAssembly, and that does not compile here.
export GYP_DEFINES="host_os=mac target_arch=arm64 iossim=$sim v8_postmortem_support=0"

# The sources mark what is public, and the compiler hides everything else. The linker
# then leaves out what nobody can use. See also exports.txt.
public="-fvisibility=hidden -DBUILDING_V8_SHARED -DBUILDING_V8_PLATFORM_SHARED"
export CFLAGS="${CFLAGS:-} $public"
export CXXFLAGS="${CXXFLAGS:-} $public -fvisibility-inlines-hidden"

# Every language, and every region as language_REGION.
languages=$(awk '!/^#/ { printf ",%s", $1; for (i = 2; i <= NF; i++) printf ",%s_%s", $1, $i }' \
  tools/mobile/languages.txt)

# Apple does not let apps generate machine code, so V8 runs jitless. Lite mode
# leaves the JIT compilers and V8's WebAssembly engine out of the binary;
# deps/polywasm stands in for the latter.
# LIEF (single-executable apps) and FFI have no use inside a sandboxed app. Amaro runs
# .ts files as they are. It takes 3 MB, and a bundler does more, see docs/guides.md.
./configure \
  --dest-os=ios \
  --dest-cpu=arm64 \
  --cross-compiling \
  --openssl-no-asm \
  --with-intl=small-icu \
  --with-icu-locales="root$languages" \
  --v8-options=--jitless \
  --v8-lite-mode \
  --v8-disable-maglev \
  --v8-enable-temporal-support \
  --without-amaro \
  --without-lief \
  --without-ffi

[ -z "${CONFIGURE_ONLY:-}" ] || exit 0

jobs=${JOBS:-$(getconf _NPROCESSORS_ONLN)}
list=$(python3 tools/mobile/list-archives.py out/node.target.mk)
archives=()
# shellcheck disable=SC2016 # $(builddir) is a make variable
while IFS= read -r lib; do
  archives+=("${lib/#'$(builddir)'/out/Release}")
done <<< "$list"
# Build the archives themselves, not the `node` program that would link them.
root=$(pwd -P) # gyp writes resolved paths into the makefiles
build_archives() { make -C out BUILDTYPE=Release -j"$jobs" "${archives[@]/#/$root/}"; }
git checkout -q src/node_snapshot_stub.cc # an earlier build replaced it, see below
build_archives

# Rust code is not a gyp library, so it is not in the list above.
rust_lib=$(find out/Release/obj/gen/cargo/target -name 'libnode_crates.a' -path "*/$rust/*" | head -n1)
[ -n "$rust_lib" ] || { echo "error: the Temporal library was not built" >&2; exit 1; }

framework="$OUT/$SLICE/NodeMobile.framework"
rm -rf "$framework"
mkdir -p "$framework/Headers" "$framework/Modules"

xcrun -sdk "$sdk" clang++ -target "$target" -std=gnu++20 -O2 -fvisibility=default \
  -fno-exceptions -fno-rtti -I src -c src/mobile/bridge.cc -o "$OUT/$SLICE/bridge.o"

# -force_load takes everything from the archives, and -dead_strip then leaves out what
# neither this library nor exports.txt refers to. Without -force_load, the Node-API
# functions that native addons look up at runtime would be missing. V8's compiler and
# builtin generators are the exception: they only matter while building, so the
# linker takes just the parts something refers to.
inputs=()
for lib in "${archives[@]}"; do
  case "$lib" in
    */libv8_initializers*.a | */libv8_compiler*.a) inputs+=("$lib") ;;
    *) inputs+=("-Wl,-force_load,$lib") ;;
  esac
done
exports=out/exports.list
{
  sed -E '/^(#|$)/d; s/^/_/' tools/mobile/exports.txt
  echo '_node_mobile_*'
} > "$exports"
link() {
  xcrun -sdk "$sdk" clang++ -target "$target" -dynamiclib \
    -Wl,-exported_symbols_list,"$exports" -Wl,-dead_strip \
    -install_name @rpath/NodeMobile.framework/NodeMobile \
    "$OUT/$SLICE/bridge.o" "${inputs[@]}" "$rust_lib" \
    -framework CoreFoundation -framework Security \
    -o "$1"
}

# Node.js starts 40% faster from a snapshot, which has the memory it needs at the
# start and its own JavaScript in compiled form. V8 only takes one that was made by the
# same version with the same settings, so the library makes its own. This Mac can run
# it, because its processor is of the same kind. Only the name of the system in the
# file has to change. The result is C++ code, and replaces the file which says that
# there is no snapshot.
maker=out/snapshot
rm -rf "$maker"
mkdir -p "$maker"
link "$maker/phone.dylib"
xcrun vtool -set-build-version macos 13.3 13.3 -replace \
  -output "$maker/libnode.dylib" "$maker/phone.dylib"
xcrun install_name_tool -id @executable_path/libnode.dylib "$maker/libnode.dylib"
codesign --force --sign - "$maker/libnode.dylib"
cat > "$maker/node.cc" <<'CC'
namespace node { int Start(int argc, char* argv[]); }
int main(int argc, char* argv[]) { return node::Start(argc, argv); }
CC
xcrun -sdk macosx clang++ -target arm64-apple-macos13.3 \
  "$maker/node.cc" "$maker/libnode.dylib" -o "$maker/node"
(cd "$maker" && env -u NODE_OPTIONS ./node --build-snapshot node:generate_default_snapshot_source)
cp "$maker/snapshot.cc" src/node_snapshot_stub.cc
build_archives
link "$framework/NodeMobile"
# The names of the functions, for crash reports. It warns that there is no debug
# information, which is right: lines of source code would take gigabytes.
rm -rf "$framework.dSYM"
xcrun dsymutil "$framework/NodeMobile" -o "$framework.dSYM"
xcrun strip -x "$framework/NodeMobile"
rm "$OUT/$SLICE/bridge.o"

cp src/mobile/bridge.h "$framework/Headers/NodeMobile.h"
cat LICENSE deps/polywasm/LICENSE.md > "$framework/LICENSE.txt"
cp tools/mobile/PrivacyInfo.xcprivacy "$framework/"
cat > "$framework/Modules/module.modulemap" <<'MAP'
framework module NodeMobile {
  header "NodeMobile.h"
  export *
}
MAP
version=$(sed -nE 's/^#define NODE_MOBILE_(MAJOR|MINOR|PATCH)_VERSION ([0-9]+)$/\2/p' \
  src/mobile/version.h | paste -sd. -)
platform=$([ "$SLICE" = device ] && echo iPhoneOS || echo iPhoneSimulator)
cat > "$framework/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleExecutable</key><string>NodeMobile</string>
  <key>CFBundleIdentifier</key><string>nodejs-mobile-reborn.NodeMobile</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleName</key><string>NodeMobile</string>
  <key>CFBundlePackageType</key><string>FMWK</string>
  <key>CFBundleShortVersionString</key><string>$version</string>
  <key>CFBundleVersion</key><string>$version</string>
  <key>CFBundleSupportedPlatforms</key><array><string>$platform</string></array>
  <key>MinimumOSVersion</key><string>$MIN_IOS</string>
</dict>
</plist>
PLIST
ls -l "$framework/NodeMobile"
