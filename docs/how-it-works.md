# How the library is built, step by step

Node.js does not support Android as a library or iOS at all. This project takes the official source, changes a few files, compiles it as a library, and wraps that library for each platform. It does not keep a copy of Node.js: only what differs is in this repository, which is what makes it practical to follow every LTS release.

```
Node.js at the version in engine/node-version.txt
   + engine/changes/      patches to Node.js files
   + engine/additions/    files that Node.js does not have
   = the source, checked against engine/source-hash.txt
        → libnode.so               → platforms/android/  → nodejs-mobile-reborn-X.Y.Z.aar
        → NodeMobile.xcframework   → platforms/ios/      → Swift package and pod at tag X.Y.Z
```

## Where things are

| Folder | What is in it |
|---|---|
| `engine/` | Which Node.js this is, and everything we change in it |
| `platforms/` | The Android and iOS libraries that apps use |
| `tools/engine/` | Get the source, apply the changes, save them, move to another Node.js |
| `tools/release/` | Find a new LTS version, raise our version, write the release notes, get a Mac at GitHub, go on after a failure |
| `tests/` | The JavaScript tests, the commands that run them on a phone or a computer, the iOS test, and tests of the tools |
| `build/` | The downloaded source and all results. Not in git, safe to delete |

`Package.swift` and `nodejs-mobile-reborn.podspec` have to stay in the top folder, because Xcode and CocoaPods look for them there.

## Step 1: Pin the Node.js version

[node-version.txt](../engine/node-version.txt) names the release. `VERSION` holds the version of this library, which is separate.

## Step 2: Patch Node.js

[engine/changes/](../engine/changes) holds 19 patches to 23 files, applied in the order of their numbers. No file is in two patches. Each one says why it exists. They come from nodejs-mobile, were moved from Node.js 24 to 26, and were cut down: whatever Node.js 26 can do itself is gone. In short:

| Area | Change |
|---|---|
| Build files | Compiler and linker settings for iOS, and a few for Android. Node.js knows that the library for iOS has a snapshot |
| Process exit | `process.exit()` and uncaught errors stop Node.js instead of closing the app |
| Signals | Node.js leaves the app's blocked signals alone, so Android can still report a hang |
| V8 | No crash-signal handler for WebAssembly, and no instructions that older iPads lack |
| Android | No user switching, workers survive environment variables that Android hides, `os.cpus()` counts the processors, and errors go to stderr like on a computer |
| iOS | Reads the system's certificates, and gets a JavaScript replacement for WebAssembly, which `fetch` needs |
| Language data | Keeps the rules for splitting text, without which `Intl.Segmenter` would crash the app, and the names of countries and languages |
| Version | `process.versions.mobile` |

`tools/engine/get-source.sh` downloads Node.js, applies everything, and compares the result with the hash in [source-hash.txt](../engine/source-hash.txt). A build can therefore only ever compile what this repository describes.

## Step 3: Compile it for phones

[build-android.sh](../engine/additions/tools/mobile/build-android.sh) makes `libnode.so` for one processor type. [build-ios.sh](../engine/additions/tools/mobile/build-ios.sh) makes `NodeMobile.framework` for devices or for the simulator. Decisions worth knowing:

- **NDK r29.** Node.js 26 needs a C++ library that older NDKs do not have.
- **16 KB pages on Android**, which Google Play requires.
- **The C++ library is inside `libnode.so`.** A separate `libc++_shared.so` would clash with the one that React Native and others bring.
- **V8 without a JIT on iOS**, because Apple does not allow one.
- **A snapshot on iOS**, from which Node.js starts 40% faster. It has the memory that Node.js needs at the start, and its own JavaScript in compiled form, and takes up 7 MB. Node.js normally makes it with a program for the computer, and has none when it is built for another system. But a Mac has the same kind of processor as an iPhone. So `build-ios.sh` links the library, runs a copy of it on the Mac to make the snapshot, and links it again with that inside. The library for Android has no snapshot.
- **Rust** is needed for `Temporal`, which Node.js 26 has on by default.
- **16 languages for `Intl`**, listed in [languages.txt](../engine/additions/tools/mobile/languages.txt). All of them would add 25 MB.
- **Left out:** single-executable apps and FFI, which have no use in an app, and Amaro, which runs `.ts` files. It takes 3 MB, and [compiling them first](guides.md#typescript) does more.
- **Only the public functions are exported**, those in [exports.txt](../engine/additions/tools/mobile/exports.txt): Node-API, libuv, and what V8 and Node.js mark as public. Native addons need no others.

## Step 4: Connect the app and the script

[bridge.cc](../engine/additions/src/mobile/bridge.cc) starts Node.js and carries messages both ways. It is the same for both platforms. It also contains the JavaScript module `nodejs-mobile-reborn`.

## Step 5: Wrap it for each platform

- Android: [NodeRuntime.java](../platforms/android/library/src/main/java/nodejs/mobile/reborn/NodeRuntime.java) copies the script out of the app package, starts the thread and delivers messages on the main thread. Output goes to Logcat.
- iOS: [NodeRuntime.swift](../platforms/ios/Sources/NodeRuntime.swift) does the same, and runs the script straight from the app bundle. Two files offer it to apps: [Package.swift](../Package.swift) for the Swift Package Manager and [nodejs-mobile-reborn.podspec](../nodejs-mobile-reborn.podspec) for CocoaPods. The second reads the address and the checksum of the framework from the first, so both always give an app the same binary.

## Step 6: Test on a phone

There are two sets of tests: those of this library, and those of Node.js itself.

### The tests of this library

A test app on each platform runs the [JavaScript tests](../tests/on-device/nodejs-project/tests), over 100 of them, inside the app. Together they cover what a script expects from any Node.js:

| File | What it tests |
|---|---|
| `basics.js` | The language, timers, errors, warnings, the process, global functions, deep recursion, memory |
| `modules.js` | `require`, `import`, packages in `node_modules`, hooks, the compile cache |
| `files.js` | Files, folders, copying, searching, streams, watching for changes, paths |
| `data.js` | Buffers, streams, compression, events, URLs, dates, `Temporal`, `Intl`, `repl`, `diagnostics_channel` |
| `crypto.js` | Hashes, encryption, signatures and keys, checked against the values in the standards |
| `network.js` | HTTP, HTTPS, HTTP/2, `fetch`, WebSocket, TCP, UDP, DNS, and a request to the internet |
| `workers.js` | Worker threads, shared memory, message channels |
| `database.js` | SQLite |
| `webassembly.js` | WebAssembly, and WASI on Android |
| `system.js` | Device information, measuring, the debugger, profiling, reports, `node:test`, starting programs |
| `phone.js` | What only an app has: messages, writable folders, the time zone and the DNS servers of the phone |

Then the app checks that it goes on after Node.js ends, once through `stop()` and once through an uncaught error. [When a test fails](updates-and-releases.md#when-a-test-fails) explains how to read the results.

### The tests of Node.js itself

Node.js comes with more than 7,500 tests of its own. [run-official.sh](../tests/run-official.sh) builds a small `node` program around the library and runs them with it, also on the emulator and the simulator. These tests are written for computers, so some cannot pass on a phone. That is why the rule is: **a test that passed in the last release has to pass again.** The lists of those are `tests/official/passed-android.txt` and `passed-ios.txt`, and every release updates them. If the first run finds that more than a third fail, it is an error too.

No test is left out silently. These folders do not run:

| Folder | Why |
|---|---|
| `addons` | They need the C++ interface of V8, which this library does not offer. `node-api` and `js-native-api`, which test the one that it does, run |
| `ffi`, `sea` | Those parts are not in this library |
| `embedding`, `cctest`, `fuzzers` | They are C++ programs of their own |
| `benchmark`, `doctool`, `tick-processor`, `tools`, `v8-updates` | They are about programs for the developers of Node.js |
| `system-ca` | They need changes to the certificates of the system |

If Node.js adds a folder, it runs by itself, or the build stops and asks for a decision. The summary of each run lists the folders above, the few single tests that Node.js switches off, and every test that did not pass.

### The two ways to install it on iOS

The tests above use the Swift package. [run-cocoapods.sh](../tests/run-cocoapods.sh) then installs the library with CocoaPods, from a repository with a tag and a download as in a real release. It does that for all three ways to link a pod (static library, dynamic framework, static framework), builds a small app for devices and simulators each time, and checks that the script in it answers.

### What this does not cover

The tests run on an Android emulator with an x86_64 processor and on an iPhone simulator. The builds for real phones come from the same source, but nothing runs them automatically, so try a new version on a real phone before you ship it.

## Step 7: Build and release on GitHub

- [build-and-test.yml](../.github/workflows/build-and-test.yml) first runs the JavaScript tests on ordinary Node.js, which takes seconds and finds a test that does not fit a new version. Then it compiles the three Android and two iOS variants, packages them, and runs both sets of tests from step 6. All its jobs run on Linux. Those for iOS only wait there for the next workflow.
- [mac.yml](../.github/workflows/mac.yml) does the work that needs a Mac. GitHub often has none, and then cancels the job after 15 minutes. So [run-on-mac.py](../tools/release/run-on-mac.py) starts it and asks again until there is one, while the release waits.
- [release.yml](../.github/workflows/release.yml) looks for a new Node.js LTS every six hours and does everything above for it. If a job fails, [retry.yml](../.github/workflows/retry.yml) runs it once more. [maven.yml](../.github/workflows/maven.yml) then publishes the AAR on Maven Central. [updates-and-releases.md](updates-and-releases.md) describes that.

## Names

The library is `nodejs-mobile-reborn` everywhere a hyphen is allowed: the repository, the Android artifact, the Swift package, the pod and the JavaScript module. Java and Swift do not allow hyphens in names, so the Java package is `nodejs.mobile.reborn` and the Swift module is `NodejsMobileReborn`, with both package managers.
