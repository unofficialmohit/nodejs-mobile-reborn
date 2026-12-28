# Guides

Things that work differently in an app than on a computer, and what to do about them. [README.md](../README.md) covers the setup.

## Stop Node.js

`NodeRuntime.stop()` ends Node.js as if the script had called `process.exit()`. Messages sent before it are delivered first, and `process.on('exit')` runs. `onExit` then gives the exit code. Work that takes time to finish, such as closing a database, needs a message of your own that the script answers with `process.exit()`.

Node.js cannot start a second time in the same process. If you only want to pause, send a message and have the script stop its timers and servers.

A script that never returns to the event loop, such as `while (true) {}`, cannot be stopped this way. Run code like that in a `Worker`, which has `terminate()`.

## Keep a server working after the app was in the background

iOS suspends an app in the background and may close its listening sockets. When the app comes back, the server looks fine to the script but nobody can connect. Open it again:

```js
const app = require('node-js-mobile-reborn');
const server = require('node:http').createServer(handler);
server.listen(3000, '127.0.0.1');

app.on('foreground', () => {
  server.close(() => server.listen(3000, '127.0.0.1'));
  server.closeAllConnections();
});
```

```swift
NotificationCenter.default.addObserver(
    forName: UIApplication.willEnterForegroundNotification, object: nil, queue: .main
) { _ in NodeRuntime.send("foreground", "") }
```

Android may freeze an app in the background or end its process. To keep running there, use a foreground service.

## Packages with native code

A `.node` file made on a computer does not load on a phone. The package has to be compiled for each platform, and it has to use Node-API, which most native packages do. The headers are in the npm package `node-api-headers`.

**Android.** Take `libnode.so` from the `jni` folder of the AAR, which is a zip file, and link to it. Without `-lnode` the package compiles but fails to load.

```sh
$NDK/toolchains/llvm/prebuilt/*/bin/aarch64-linux-android24-clang++ -shared -fPIC \
  -I node_modules/node-api-headers/include addon.cc \
  -L aar/jni/arm64-v8a -lnode -static-libstdc++ -Wl,-z,max-page-size=16384 -o addon.node
```

Put the result where the package looks for it. A 32-bit phone needs its own file, made with `armv7a-linux-androideabi24-clang++`.

**iOS.** Native code has to be a signed framework in the app, not a file in `nodejs-project`:

```sh
xcrun -sdk iphoneos clang++ -target arm64-apple-ios16.5 -dynamiclib -undefined dynamic_lookup \
  -install_name @rpath/Addon.framework/Addon \
  -I node_modules/node-api-headers/include addon.cc -o Addon.framework/Addon
```

Give the framework an `Info.plist`, add it to the app with **Embed & Sign**, and load it by path:

```js
const addon = { exports: {} };
process.dlopen(addon, path.join(__dirname, '../Frameworks/Addon.framework/Addon'));
```

If there is a version of the package in plain JavaScript or WebAssembly, that is less work. SQLite is part of Node.js: `require('node:sqlite')`.

## Debug and measure

Set `NODE_OPTIONS` before `start`: `Os.setenv("NODE_OPTIONS", "--inspect", true)` on Android, `setenv("NODE_OPTIONS", "--inspect", 1)` on iOS. Then open `chrome://inspect` in Chrome on the computer.

- Android: run `adb forward tcp:9229 tcp:9229` first.
- iOS simulator: nothing more to do.
- iPhone: use `--inspect=0.0.0.0:9229`, and add the phone's address under **Configure** in Chrome. Anyone in the same network can then control your script, so never ship this.

`--cpu-prof` writes a profile to the working directory when Node.js stops.

To see function names when Android reports a crash inside Node.js, upload `android-symbols-<version>.zip` from the release to Play Console. If your app has symbols of its own, put both in one zip file.

## DNS

`fetch`, `http` and `dns.lookup()` ask the system and always work. `dns.resolve()` and similar functions, which `mongodb+srv://` addresses also need, ask the phone's DNS servers directly. Node.js reads that list once. After a change of network, make a new one with `new dns.Resolver()`.

## Languages

`Intl` formats dates, numbers and lists in Arabic, Bengali, Chinese, English, French, German, Hindi, Indonesian, Italian, Japanese, Korean, Portuguese, Russian, Spanish, Turkish and Urdu, with all their regions, such as `en-IN`, `es-MX` and `zh-TW`. Any other language gives English. Time zones are complete, and `Intl.Segmenter` splits text of any language. `Intl.DisplayNames` has the names of currencies, but not of languages and countries.

Without a language, `Intl` and `toLocaleString()` use US English, because Node.js does not know which language the phone is set to. Send it to your script and name it there:

```kotlin
NodeRuntime.send("language", Locale.getDefault().toLanguageTag()) // Android
```

```swift
NodeRuntime.send("language", Locale.preferredLanguages[0]) // iOS
```

```js
app.on('language', (language) => {
  console.log(new Date().toLocaleDateString(language, { dateStyle: 'full' }));
});
```

All other languages would add 25 MB to every app. If yours needs them, find the release for the version in `process.versions.icu` on the [ICU page](https://github.com/unicode-org/icu/releases), and take the `.dat` file out of `icu4c-<version>-data-bin-l.zip`. Put it in a folder on the phone, and name that folder in the environment variable `NODE_ICU_DATA` before `start`. The file has to match the version exactly: with a different one Node.js does not start, so replace it when you update this library.

Unicode itself, such as `\p{Letter}` in a regular expression, works for every language.

`TextDecoder` does not know the older Asian encodings, such as `shift_jis` and `gbk`. The npm package `iconv-lite` does.

On Android, `process.env.TZ` has no effect: local time always follows the time zone of the phone.

## Certificates and local networks

- **A certificate of your own**, or one that a company installed on the phone, is not trusted by itself. Name its file in `NODE_EXTRA_CA_CERTS` before `start`.
- **iOS asks the user** before an app may reach other devices in the local network. Say why in `NSLocalNetworkUsageDescription` in the app's `Info.plist`. Multicast, which mDNS packages use, also needs an entitlement from Apple.

## WebAssembly on iOS

Apple does not allow a JIT compiler, and WebAssembly needs one, so a replacement written in JavaScript runs it. Loading, importing `.wasm` files and calling functions all work, but slowly. These do not: SIMD, threads, exceptions, promise integration, `node:wasi`, WebAssembly inside a `vm` context, and sending a compiled `WebAssembly.Module` to a worker. For the last one, send the bytes and compile them there. Android has the real thing.
