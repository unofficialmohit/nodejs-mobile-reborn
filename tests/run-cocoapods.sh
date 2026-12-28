#!/usr/bin/env bash
# Install the library with CocoaPods as an app does, and run a small app with it.
# Needs build/ios/NodeMobile.xcframework, see README.md, and CocoaPods.
#
# This is about node-js-mobile-reborn.podspec: the download, and every way to link
# a pod. run-ios.sh tests the library itself, through the Swift package.
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."

work=$PWD/build/cocoapods
rm -rf "$work"
mkdir -p "$work/library"

# Pretend that this is a release: a repository with a tag, and a download.
zip=$work/NodeMobile.xcframework.zip
ditto -c -k --keepParent build/ios/NodeMobile.xcframework "$zip"
git ls-files -z --cached --others --exclude-standard | tar -cf - --null -T - | tar -C "$work/library" -xf -
(
  cd "$work/library"
  tools/release/set-swift-download.py "file://$zip" "$(shasum -a 256 "$zip" | cut -d' ' -f1)"
  git init -q
  git add -A
  git -c user.name=test -c user.email=test@invalid commit -qm Test
  git tag "$(cat VERSION)"
)

export COCOAPODS_DISABLE_STATS=true LANG=en_US.UTF-8
export LIBRARY=file://$work/library VERSION
VERSION=$(cat VERSION)
expected="Hello CocoaPods, this is Node.js $(cat engine/node-version.txt)"
mkdir "$work/shared"
simulator=$(tests/simulator-environment.sh "$work/shared")

# Installs, builds and runs the app in the current folder.
try() {
  # In folders of its own, because CocoaPods would keep this download for later.
  export CP_HOME_DIR=$PWD/cocoapods CP_CACHE_DIR=$PWD/cache
  pod install
  # For every phone and every simulator, as for the App Store.
  xcodebuild -quiet -workspace App.xcworkspace -scheme App -configuration Release \
    -destination generic/platform=iOS -derivedDataPath build CODE_SIGNING_ALLOWED=NO build
  xcodebuild -quiet -workspace App.xcworkspace -scheme App -configuration Release \
    -destination 'generic/platform=iOS Simulator' -derivedDataPath build build
  mkdir home
  local code=0 answer
  answer=$(eval "$simulator"
           HOME=$PWD/home exec build/Build/Products/Release-iphonesimulator/App.app/App) || code=$?
  echo "The app printed \"$answer\" and ended with code $code."
  [ "$answer" = "$expected" ] && [ "$code" = 42 ]
}

kinds=(static-library dynamic-framework static-framework)
jobs=()
for kind in "${kinds[@]}"; do
  cp -R tests/cocoapods "$work/$kind"
  (cd "$work/$kind"; export LINKAGE=$kind; try) > "$work/$kind.log" 2>&1 &
  jobs+=($!)
done
failed=
for number in "${!kinds[@]}"; do
  kind=${kinds[$number]}
  if wait "${jobs[$number]}"; then
    echo "✅ CocoaPods, $kind"
  else
    failed=true
    echo "❌ CocoaPods, $kind"
    cat "$work/$kind.log"
    echo "::error title=CocoaPods, $kind::The app did not install, build or run. The log says why."
  fi
done
[ -z "$failed" ] || exit 1
rm -rf "$work"
