# Changelog

What changed in each version. The [releases on GitHub](https://github.com/unofficialmohit/nodejs-mobile-reborn/releases) name the Node.js that each one contains.

## 1.5.0 (2027-01-02)

- **The [React Native package](https://nodejs-mobile-reborn.github.io/react-native/) now has the same version.** Until now, each had versions of its own. There is no 1.2.0, 1.3.0 or 1.4.0.
- **Starts 40% faster on iOS**. On an iPhone 15, Node.js is ready after 38 instead of 64 ms, and after 50 instead of 96 ms if the script loads 20 built-in modules, such as `http` and `crypto`. It uses 3 MB less memory. The library now contains a [snapshot](docs/how-it-works.md#step-3-compile-it-for-phones) of Node.js after the first part of its start. For that, it takes up 62 instead of 55 MB, and 23 instead of 20 MB in the download of an app.
- The guides explain why [a server stops answering](docs/guides.md#keep-a-server-working-after-the-app-was-in-the-background) after an iPhone was locked, and how to [find slow code](docs/guides.md#debug-and-measure) with a CPU profile.

## 1.1.0 (2027-01-02)

- **A quarter smaller.** On arm64 phones Node.js takes up 61 instead of 80 MB on Android, and 55 instead of 75 MB on iOS. Compressed, as in the download of an app, it is 23 instead of 28 MB, and 20 instead of 26 MB. It starts about 5% faster on a Galaxy S24, and uses less memory.
- **`.ts` files no longer run as they are.** [Compile them](docs/guides.md#typescript) before you build the app.
- `Intl.DisplayNames` has the names of countries, languages, scripts and currencies in all [16 languages](docs/guides.md#languages). Before, it only gave back the codes.
- The library exports only Node-API, libuv, and the public functions of V8 and Node.js. [Packages with native code](docs/guides.md#packages-with-native-code) that used the OpenSSL, SQLite or zlib inside it have to bring their own.
- For crash reports of iOS, each release has the file `ios-symbols-<version>.zip`. [Guides](docs/guides.md#debug-and-measure) says what to do with it.

## 1.0.1 (2026-12-31)

- **Android apps get the library from Maven Central**, with one line in `build.gradle.kts`. Before, they needed a repository of their own in the settings of Gradle. You can still [take it from GitHub](docs/guides.md#android-without-maven-central).
- The library itself is the same as in 1.0.0.

## 1.0.0 (2026-12-30)

The first release, with Node.js 26.

- Runs your script and its npm packages inside an app, on a thread of its own. Needs Android 7.0 or iOS 16.5, or newer.
- The script and the app send each other messages, with `on`, `off` and `send` in JavaScript, and `NodeRuntime` in Kotlin, Java and Swift.
- The app keeps running when Node.js ends, also after `process.exit()` or an uncaught error. `onExit` tells it the exit code.
- For iOS, the library comes with the Swift Package Manager or CocoaPods, and brings its own privacy manifest for the App Store.
- [Packages with native code](docs/guides.md#packages-with-native-code) work after you have compiled them for the phone.
- `Intl` knows [16 languages](docs/guides.md#languages) with all their regions.
- [WebAssembly on iOS](docs/guides.md#webassembly-on-ios) runs through a replacement in JavaScript, with limits.
- New LTS versions of Node.js are built, tested and released automatically.
