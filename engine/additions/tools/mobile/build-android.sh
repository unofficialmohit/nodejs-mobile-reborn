#!/usr/bin/env bash
# Build libnode.so for one Android ABI.
#
# Run it from the root of a tree made by tools/engine/get-source.sh. Linux only: gyp
# links the tools that run during the build with GNU linker options that the
# macOS linker does not have.
#
# Usage: tools/mobile/build-android.sh <ndk-dir> <abi> <output-dir>
#   abi: arm64-v8a | armeabi-v7a | x86_64
#
# Needs clang 19.1+ on PATH as $HOST_CC/$HOST_CXX (default clang-19/clang++-19),
# and Rust with the Android target installed, for Temporal.
#
# Writes <output-dir>/<abi>/libnode.so, the same with function names for crash
# reports in <output-dir>/symbols/<abi>/, the Node-API headers in
# <output-dir>/include, and <output-dir>/LICENSE.txt. CONFIGURE_ONLY=1 stops
# after generating the makefiles.
set -euo pipefail

NDK=${1:?ndk directory} ABI=${2:?abi} OUT=${3:?output directory}
API=24 # Android 7.0, the oldest version Node.js supports

case "$ABI" in
  arm64-v8a)   cpu=arm64 triple=aarch64-linux-android    rust=aarch64-linux-android   host_flag= ;;
  armeabi-v7a) cpu=arm   triple=armv7a-linux-androideabi rust=armv7-linux-androideabi host_flag=" -m32" ;;
  x86_64)      cpu=x64   triple=x86_64-linux-android     rust=x86_64-linux-android    host_flag= ;;
  *) echo "error: unknown ABI $ABI" >&2; exit 1 ;;
esac

toolchain=$(echo "$NDK"/toolchains/llvm/prebuilt/*)
[ -x "$toolchain/bin/clang" ] || { echo "error: no toolchain in $NDK" >&2; exit 1; }

export CC="$toolchain/bin/$triple$API-clang"
export CXX="$toolchain/bin/$triple$API-clang++"
# V8 runs its snapshot tool on the build machine, and that tool must have the
# same pointer size as the phone. Hence -m32 for the 32-bit ABI.
export CC_host="${HOST_CC:-clang-19}$host_flag"
export CXX_host="${HOST_CXX:-clang++-19}$host_flag"
# As 32-bit programs, these tools need libatomic, but gyp links it to V8 only.
# --no-as-needed, because gyp puts these options in front of the object files.
if [ -n "$host_flag" ]; then
  export LDFLAGS_host="-Wl,--push-state,--no-as-needed -latomic -Wl,--pop-state"
fi
export CARGO_BUILD_TARGET=$rust
export PATH="$PATH:$toolchain/bin"
# 16 KB pages: required by Google Play and by new 64-bit devices.
# The C++ library goes into libnode.so and stays hidden there. As a separate
# libc++_shared.so it would clash with the copy of another library in the app,
# which may come from an older NDK and lack functions that this one needs.
# Only the functions in exports.txt can be used from outside. The list hides those of
# the other libraries in here. For V8 and Node.js that is not enough, because their
# internal functions are in the same namespaces, so the compiler hides what the
# sources do not mark as public. An addon may use two more: c-ares gets the DNS
# servers through ares_library_init*, and the compiler calls __emutls_get_address for
# thread_local variables.
mkdir -p out
exports=$PWD/out/exports.version
{
  echo '{ global:'
  sed -E '/^(#|$)/d; s/$/;/' tools/mobile/exports.txt
  echo 'ares_library_init*; __emutls_get_address;'
  echo 'local: *; };'
} > "$exports"
public="-fvisibility=hidden -DBUILDING_V8_SHARED -DBUILDING_V8_PLATFORM_SHARED"
# -faddrsig tells the linker which functions nobody compares by address. Of those it
# keeps only one when several are the same (--icf=safe).
export CFLAGS="${CFLAGS:-} $public -faddrsig"
export CXXFLAGS="${CXXFLAGS:-} $public -fvisibility-inlines-hidden -faddrsig"
# The packed form of the relocations, which Android understands since version 6.
export LDFLAGS="${LDFLAGS:-} -Wl,-z,max-page-size=16384 \
-static-libstdc++ -Wl,--exclude-libs,libc++_static.a:libc++abi.a \
-Wl,--version-script=$exports -Wl,--icf=safe -Wl,--pack-dyn-relocs=android"
export GYP_DEFINES="OS=android host_os=linux target_arch=$cpu v8_target_arch=$cpu \
android_target_arch=$cpu android_ndk_path=$NDK android_ndk_sysroot=$toolchain/sysroot"

# Every language, and every region as language_REGION.
languages=$(awk '!/^#/ { printf ",%s", $1; for (i = 2; i <= NF; i++) printf ",%s_%s", $1, $i }' \
  tools/mobile/languages.txt)

# LIEF (single-executable apps) and FFI have no use inside a sandboxed app. Amaro runs
# .ts files as they are. It takes 3 MB, and a bundler does more, see docs/guides.md.
./configure \
  --dest-os=android \
  --dest-cpu="$cpu" \
  --cross-compiling \
  --shared \
  --openssl-no-asm \
  --with-intl=small-icu \
  --with-icu-locales="root$languages" \
  --v8-enable-temporal-support \
  --without-amaro \
  --without-lief \
  --without-ffi

[ -z "${CONFIGURE_ONLY:-}" ] || exit 0

make -C out BUILDTYPE=Release -j"${JOBS:-$(getconf _NPROCESSORS_ONLN)}" libnode

lib=$(find out/Release -name libnode.so -not -path '*/obj.host/*' | head -n1)
[ -n "$lib" ] || { echo "error: the build finished without a libnode.so" >&2; exit 1; }
mkdir -p "$OUT/$ABI" "$OUT/symbols/$ABI"
"$toolchain/bin/llvm-strip" --strip-unneeded -o "$OUT/$ABI/libnode.so" "$lib"
"$toolchain/bin/llvm-objcopy" --only-keep-debug "$lib" "$OUT/symbols/$ABI/libnode.so"
# For the JNI library in platforms/android/, and for apps that build their own addons.
mkdir -p "$OUT/include"
cp src/{node_api,node_api_types,js_native_api,js_native_api_types}.h "$OUT/include/"
cat LICENSE deps/polywasm/LICENSE.md > "$OUT/LICENSE.txt"
ls -l "$OUT/$ABI/libnode.so"
