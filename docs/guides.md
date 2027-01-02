# Guides

Things that work differently in an app than on a computer, and what to do about them. [README.md](../README.md) covers the setup.

## Stop Node.js

`NodeRuntime.stop()` ends Node.js as if the script had called `process.exit()`. Messages sent before it are delivered first, and `process.on('exit')` runs. `onExit` then gives the exit code. Work that takes time to finish, such as closing a database, needs a message of your own that the script answers with `process.exit()`.

Node.js cannot start a second time in the same process. If you only want to pause, send a message and have the script stop its timers and servers.

A script that never returns to the event loop, such as `while (true) {}`, cannot be stopped this way. Run code like that in a `Worker`, which has `terminate()`.

## Keep a server working after the app was in the background

When an iPhone is locked while the app is in the background, iOS takes the listening ports of the app away. Node.js is not told: when the app comes back, the server looks fine to the script, but every connection is refused. Open it again:

```js
const app = require('nodejs-mobile-reborn');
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

To test it, open your app, go to the home screen, and lock the phone for at least a minute. Then return to the app and send a request. Without locking the phone, the port stays open, even after some minutes in another app.

Android may freeze an app in the background or end its process. To keep running there, use a foreground service.

## TypeScript

Turn TypeScript into JavaScript on your computer, and put only the result in the app: one file with your code and every package it uses. The phone needs no compiler and no `node_modules`.

Packages written in TypeScript need nothing special. Nearly all are published as JavaScript. If one contains only `.ts` files, such as a library of your own, these steps are the way to use it, because Node.js refuses `.ts` files in `node_modules`.

The example is a server with Express.

**Step 1: Make a folder for the TypeScript.** It stays outside `nodejs-project`, so that it does not end up in the app.

```
my-server/            your TypeScript
  package.json
  tsconfig.json
  src/main.ts
nodejs-project/       goes into the app
  main.js             made in step 5
```

**Step 2: Install the packages and the tools.** For a library of your own, add `npm install ../my-library`.

```sh
mkdir -p my-server/src nodejs-project && cd my-server
npm init -y
npm install express
npm install --save-dev typescript esbuild @types/node @types/express
```

**Step 3: Describe the project to TypeScript.** This is `tsconfig.json`:

```json
{
  "compilerOptions": {
    "target": "esnext",
    "module": "esnext",
    "moduleResolution": "bundler",
    "types": ["node"],
    "strict": true,
    "skipLibCheck": true
  },
  "include": ["src"]
}
```

And this is `src/nodejs-mobile-reborn.d.ts`, for the module that is built into this library:

```ts
declare module 'nodejs-mobile-reborn' {
  export function on(channel: string, listener: (message: string) => void): void;
  export function off(channel: string, listener: (message: string) => void): void;
  export function send(channel: string, message: string): void;
}
```

**Step 4: Write the script,** `src/main.ts`:

```ts
import express from 'express';
import * as app from 'nodejs-mobile-reborn';

const server = express();
server.get('/', (request, response) => {
  response.json({ text: 'Hello from the phone' });
});
server.listen(3000, '127.0.0.1', () => app.send('ready', 'http://127.0.0.1:3000'));
```

**Step 5: Build it.** The first command is needed only once:

```sh
npm pkg set scripts.build="tsc --noEmit && esbuild src/main.ts --bundle --platform=node --target=node26 --external:nodejs-mobile-reborn --outfile=../nodejs-project/main.js"
npm run build
```

`tsc` finds mistakes in the types and stops the build. `esbuild` makes the file and does not check anything.

**Step 6: Start `main.js`** from your app, as [README.md](../README.md) shows. Run `npm run build` again after each change, before you build the app. On a computer, `main.js` does not start, because `nodejs-mobile-reborn` exists only in the app.

Some projects need more:

- **Files that the script reads,** such as `public` or `views`, are not in `main.js`. Copy them to `nodejs-project` and open them with `path.join(__dirname, 'public')`.
- **Packages with native code** cannot be in `main.js` either. Add `--external:<package>` for each one, install it in `nodejs-project`, and read [the next section](#packages-with-native-code).
- **Decorators that need the types,** as in NestJS and TypeORM. `esbuild` leaves the types out, so let `tsc` compile first. Add `"experimentalDecorators": true`, `"emitDecoratorMetadata": true`, `"rootDir": "src"` and `"outDir": "build"` to `tsconfig.json`. In the build command, replace `tsc --noEmit` with `tsc` and `src/main.ts` with `build/main.js`.
- **Errors that name the line in the TypeScript.** Add `--sourcemap` to `esbuild`, and set `NODE_OPTIONS` to `--enable-source-maps` before `start`.

### `.ts` files do not run on the phone

Node.js on a computer can run a `.ts` file as it is, by ignoring the types. Since version 1.1.0 of this library, it cannot do so on a phone. The part that does it, Amaro, took 3 MB in every app, and the build above makes it unnecessary. You see one of these errors:

- `ERR_UNKNOWN_FILE_EXTENSION` from `import`
- `SyntaxError` from `require`, or if the `.ts` file is the script that you start
- `ERR_NO_TYPESCRIPT` from `module.stripTypeScriptTypes()`

`process.features.typescript` is `false`. Versions up to 1.0.1 run `.ts` files.

## Packages with native code

A `.node` file made on a computer does not load on a phone. The package has to be compiled for each platform, and it has to use Node-API, which most native packages do. The headers are in the npm package `node-api-headers`.

The library exports Node-API, libuv, and the public functions of V8 and Node.js. What else is inside, such as OpenSSL, SQLite and zlib, cannot be used from outside since version 1.1.0. A package that needs one of them has to bring its own.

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

## Android without Maven Central

Each release on GitHub has the same AAR as a file. To let Gradle take it from there, add this to the `repositories` in `settings.gradle.kts`:

```kotlin
ivy {
    url = uri("https://github.com/unofficialmohit/nodejs-mobile-reborn/releases/download")
    patternLayout { artifact("[revision]/[module]-[revision].[ext]") }
    metadataSources { artifact() }
    content { includeModule("nodejs.mobile.reborn", "nodejs-mobile-reborn") }
}
```

The library has another name there. In the app's `build.gradle.kts`:

```kotlin
implementation("nodejs.mobile.reborn:nodejs-mobile-reborn:1.5.0@aar")
```

Both names stand for the same library, so use only one of them in an app.

## Debug and measure

Set `NODE_OPTIONS` before `start`: `Os.setenv("NODE_OPTIONS", "--inspect", true)` on Android, `setenv("NODE_OPTIONS", "--inspect", 1)` on iOS. Then open `chrome://inspect` in Chrome on the computer.

- Android: run `adb forward tcp:9229 tcp:9229` first.
- iOS simulator: nothing more to do.
- iPhone: use `--inspect=0.0.0.0:9229`, and add the phone's address under **Configure** in Chrome. Anyone in the same network can then control your script, so never ship this.

**Find slow code.** iOS does not allow apps to create machine code, so calculations in JavaScript take much longer there. One hash of `bcryptjs` with cost 10 takes 1.2 seconds on an iPhone 15. Do not calculate like that while the script loads, because until then Node.js receives no messages and answers no requests. What Node.js has built in is not written in JavaScript and much faster, such as `crypto.scrypt()` for passwords.

A CPU profile shows what takes long. Put this at the top of the script:

```js
const fs = require('node:fs');
const { Session } = require('node:inspector');

const session = new Session();
session.connect();
session.post('Profiler.enable');
session.post('Profiler.start');

setTimeout(() => {
  session.post('Profiler.stop', (error, { profile }) => {
    fs.writeFileSync('start.cpuprofile', JSON.stringify(profile));
  });
}, 10_000);
```

Ten seconds after the start, the file is in the working directory. Copy it to the computer, and open it in Visual Studio Code or in the **Performance** panel of Chrome:

```sh
# iOS, with the name of your iPhone
xcrun devicectl device copy from --device 'My iPhone' --domain-type appDataContainer \
  --domain-identifier com.example.app --destination start.cpuprofile \
  --source 'Library/Application Support/start.cpuprofile'

# Android, with a debug build
adb exec-out run-as com.example.app cat files/start.cpuprofile > start.cpuprofile
```

In an ES module, `import` runs before all other lines. To see your imports in the profile, load them with `await import()` below these lines instead.

If Node.js stops by itself, the option `--cpu-prof` is enough. It writes the profile to the working directory at the end.

**Crash reports.** To see function names when an app crashes inside Node.js, take the symbols from the release on GitHub:

- Android: upload `android-symbols-<version>.zip` to Play Console. If your app has symbols of its own, put both in one zip file.
- iOS: unpack `ios-symbols-<version>.zip`, which exists since version 1.1.0. Put the `.dSYM` folder in `dSYMs` of the archive of your app, before you upload it. In Xcode's Organizer, **Show in Finder** and then **Show Package Contents** open the archive.

## DNS

`fetch`, `http` and `dns.lookup()` ask the system and always work. `dns.resolve()` and similar functions, which `mongodb+srv://` addresses also need, ask the phone's DNS servers directly. Node.js reads that list once. After a change of network, make a new one with `new dns.Resolver()`.

## Languages

`Intl` formats dates, numbers and lists in Arabic, Bengali, Chinese, English, French, German, Hindi, Indonesian, Italian, Japanese, Korean, Portuguese, Russian, Spanish, Turkish and Urdu, with all their regions, such as `en-IN`, `es-MX` and `zh-TW`. Any other language gives English. Time zones are complete, and `Intl.Segmenter` splits text of any language. `Intl.DisplayNames` has the names of countries, languages, scripts and currencies in the languages above, since version 1.1.0:

```js
new Intl.DisplayNames('en', { type: 'region' }).of('IN'); // India
new Intl.DisplayNames('hi', { type: 'region' }).of('IN'); // भारत
new Intl.DisplayNames('de', { type: 'language' }).of('pt-BR'); // Brasilianisches Portugiesisch
```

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
