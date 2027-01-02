# Changelog

The minor number goes up by one with every Node.js LTS update, and with larger changes to the library itself.

## 1.1.0 (2027-01-02)

- **A quarter smaller**, still on Node.js v26.15.1. On arm64 phones Node.js takes up 61 instead of 80 MB on Android, and 55 instead of 75 MB on iOS. Compressed, as in the download of an app, it is 23 instead of 28 MB, and 20 instead of 26 MB. It starts about 5% faster on a Galaxy S24, and uses less memory.
- **`.ts` files no longer run as they are.** [Compile them](docs/guides.md#typescript) before you build the app.
- `Intl.DisplayNames` has the names of countries, languages, scripts and currencies in all [16 languages](docs/guides.md#languages). Before, it only gave back the codes.
- The library exports only Node-API, libuv, and the public functions of V8 and Node.js. [Packages with native code](docs/guides.md#packages-with-native-code) that used the OpenSSL, SQLite or zlib inside it have to bring their own.
- For crash reports of iOS, each release has the file `ios-symbols-<version>.zip`. [Guides](docs/guides.md#debug-and-measure) says what to do with it.

## 1.0.1 (2026-12-31)

- Rebuild on Node.js v26.15.1.

## 1.0.0

- First release, on Node.js v26.15.1.
