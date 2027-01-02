# nodejs-mobile-reborn

Run Node.js inside an Android or iOS app. Your script runs on its own thread in the app's process, with npm packages, `fetch`, `http`, `crypto`, SQLite, worker threads and the rest of Node.js, and exchanges messages with your Kotlin, Java or Swift code.

**Documentation: [nodejs-mobile-reborn.github.io](https://nodejs-mobile-reborn.github.io/)**, also for [React Native](https://nodejs-mobile-reborn.github.io/react-native/).

The library follows Node.js LTS. A new LTS version is picked up, built, tested and released automatically, under a new version of this library. Versions that are already out never change.

| | Android | iOS |
|---|---|---|
| Oldest system | 7.0 (API 24) | 16.5 |
| Processors | arm64-v8a, armeabi-v7a, x86_64 | arm64 devices, arm64 simulator |

[CHANGELOG.md](CHANGELOG.md) lists what changed in each version. In the examples below, replace `1.5.0` with the version you want.

## Your JavaScript

Create a folder named `nodejs-project` with your script, and run `npm install` in it if you use packages. If you write TypeScript, or use a library that is written in it, follow [these steps](docs/guides.md#typescript).

```js
// nodejs-project/main.js
const app = require('nodejs-mobile-reborn');

app.on('name', (name) => {
  app.send('greeting', `Hello ${name}, this is Node.js ${process.version}`);
});
```

`require('nodejs-mobile-reborn')` is built in, so there is nothing to install. It has three functions:

- `on(channel, listener)` calls the listener with each message the app sends on that channel. Node.js keeps running while there is a listener.
- `off(channel, listener)` removes it.
- `send(channel, message)` sends a message to the app.

Messages are strings. Use `JSON.stringify` and `JSON.parse` for anything else.

## Android

The library is on Maven Central. Add it in the app's `build.gradle.kts`:

```kotlin
android {
    androidResources {
        // By default Android leaves out files that start with "." and folders
        // that start with "_", and some npm packages have those.
        ignoreAssetsPattern = "!.git"
    }
}

dependencies {
    implementation("io.github.unofficialmohit:nodejs-mobile-reborn:1.5.0")
}
```

Gradle finds it if `settings.gradle.kts` has `mavenCentral()` in its `repositories`, as every new project does. You can also [take it from GitHub](docs/guides.md#android-without-maven-central).

Put `nodejs-project` in `src/main/assets/`, and start it:

```kotlin
import nodejs.mobile.reborn.NodeRuntime

NodeRuntime.on("greeting") { message -> textView.text = message }
NodeRuntime.start(context, "main.js")
NodeRuntime.send("name", "Android")
```

`console.log` goes to Logcat under the tag `node`.

## iOS

Add the library with the Swift Package Manager **or** with CocoaPods. You get the same framework and write the same code. Do not use both in one app, or it contains Node.js twice.

**Swift Package Manager.** In Xcode, choose **File > Add Package Dependencies**, enter `https://github.com/unofficialmohit/nodejs-mobile-reborn`, and set the rule to **Exact Version**.

**CocoaPods.** Add the library to your `Podfile`, run `pod install`, and open the `.xcworkspace`:

```ruby
platform :ios, '16.5'

target 'YourApp' do
  use_frameworks! # optional: it also works without, and with linkage: :static
  pod 'nodejs-mobile-reborn',
      :git => 'https://github.com/unofficialmohit/nodejs-mobile-reborn.git', :tag => '1.5.0'
end
```

The address is needed because the directory of CocoaPods takes no new libraries since December 2026. To update, change the tag and run `pod update nodejs-mobile-reborn`.

Then add `nodejs-project` to the app target as a folder reference (a blue folder in Xcode), so that it is copied with its structure. In the built app the script has to be at `nodejs-project/main.js`.

```swift
import NodejsMobileReborn

NodeRuntime.on("greeting") { message in label.text = message }
try NodeRuntime.start(script: "main.js")
NodeRuntime.send("name", "iOS")
```

`console.log` goes to the Xcode console.

There is no build for simulators on Intel processors. If Xcode builds your app for those too, it reports `Undefined symbols for architecture x86_64`. Then add `x86_64` for the simulator under **Build Settings > Excluded Architectures**. With CocoaPods this is already set.

## Good to know

- **Listeners in the app run on the main thread.** Add them before `start`. A message to the app that nobody listens for is dropped. A message to JavaScript waits for its listener.
- **Node.js can start once per process.** `NodeRuntime.stop()`, `process.exit()` and uncaught errors stop Node.js and leave the app running. `onExit` tells you the exit code, but to run a script again the app has to restart.
- **Store files in the working directory** (`process.cwd()`), which the library sets to a writable place. The folder with your script is read-only on iOS and is replaced by app updates on Android. Read files that belong to your script through `__dirname`.
- **iOS does not allow a JIT compiler**, so heavy computation is much slower than on a computer. [WebAssembly](docs/guides.md#webassembly-on-ios) works through a JavaScript replacement, with limits.
- **Packages with native code** (`.node` files) have to be [compiled for the phone](docs/guides.md#packages-with-native-code). Packages in plain JavaScript work as they are.
- **Starting other programs** is not possible on iOS, and `child_process.fork` and `cluster` work on neither, because there is no `node` program to start. Use `worker_threads`.
- **In the background** the system pauses or ends your app, and Node.js with it. On iOS, a server has to [listen again](docs/guides.md#keep-a-server-working-after-the-app-was-in-the-background) afterwards.
- **`.ts` files do not run as they are**, unlike with Node.js on a computer. [Compile them first](docs/guides.md#typescript).
- **`Intl` knows 16 languages** with all their regions, from Arabic to Chinese, and the names of countries and languages in each of them. You can [add the others](docs/guides.md#languages).
- **Node.js options** go in the `NODE_OPTIONS` environment variable, before `start`. For example, to limit memory: `Os.setenv("NODE_OPTIONS", "--max-old-space-size=256", true)` on Android, `setenv("NODE_OPTIONS", "--max-old-space-size=256", 1)` on iOS.
- **App Store privacy manifest:** the library brings its own, for file dates, timers and free disk space. It declares no tracking and no data collection. What your script collects belongs in your app's manifest.
- The library adds two Android permissions, `INTERNET` and `ACCESS_NETWORK_STATE`. Neither asks the user anything.
- `process.versions.mobile` is the version of this library, and is undefined in ordinary Node.js.

[Guides](docs/guides.md) has the details, and also covers debugging, DNS, certificates and local networks.

## Versions

Every Node.js LTS update raises the minor version by one, for example from 1.5.0 to 1.6.0. So does a larger change to the library itself. A smaller one raises the last number. A new LTS line, such as Node.js 27 after 26, is also only a minor version, although it can remove things your script uses. Name an exact version, as above, and change it when you are ready to test.

The [React Native package](https://nodejs-mobile-reborn.github.io/react-native/) always has the same version as the library inside it.

## Building it yourself

Node.js takes hours to compile. To change the Java or Swift code only, take the binaries from a release instead.

| To build | You need | Command |
|---|---|---|
| The source | git, Python 3 | `tools/engine/get-source.sh` |
| Android | Linux, clang 19, NDK r29, Rust with the Android target | `cd build/node-source && tools/mobile/build-android.sh <ndk> arm64-v8a ../android` |
| iOS | Apple Silicon Mac, Xcode 16.3 or newer, Rust with the iOS targets | `cd build/node-source && tools/mobile/build-ios.sh simulator ../ios` |

[build-and-test.yml](.github/workflows/build-and-test.yml) has the exact setup, including how the parts are packaged. Then test with `tests/run-android.sh`, `tests/run-ios.sh` or `tests/run-cocoapods.sh`. `tests/run-computer.sh` runs the same JavaScript tests on the Node.js of your computer, without building anything. `tests/run-official.sh` runs the tests that Node.js itself has.

- [How it is built, step by step](docs/how-it-works.md)
- [How updates work, and what to do when one fails](docs/updates-and-releases.md)

## License

MIT, see [LICENSE](LICENSE). The changes to Node.js are based on [nodejs-mobile](https://github.com/nodejs-mobile/nodejs-mobile). Every release includes the licenses of Node.js and the libraries inside it. Your app has to include them too.
