# polywasm

WebAssembly written in JavaScript, by Evan Wallace. The iOS build uses it, because Apple does not let apps generate machine code and V8 has no WebAssembly without that. Most scripts need it without knowing: `fetch()` reads HTTP with a small WebAssembly program. On Android it is in the library too, but V8's own is used.

`lib/internal/process/pre_execution.js` loads it when a script first uses `WebAssembly`. It turns each function into JavaScript, which is allowed, and which is much slower.

It cannot do SIMD, threads, exceptions or garbage-collected types, does not work with `node:wasi`, and its modules cannot be sent to a worker.

## Where it comes from

- Package: [polywasm 0.2.0](https://www.npmjs.com/package/polywasm/v/0.2.0), [source](https://github.com/evanw/polywasm)
- License: MIT, in [LICENSE.md](LICENSE.md)
- SHA-256 of `https://registry.npmjs.org/polywasm/-/polywasm-0.2.0.tgz`: `810a536198bf07671fb9ff95f26efbed7dd4e07907e8434c1048275ec0abf7b3`
- SHA-256 of `package/index.js` in it: `b52d3e02376f2da1317e7652c584ea6c7cb6dc09cc8238bf7f216bc9ff5021c0`

`polywasm.js` is that `index.js`. Only the export at the end is different, because Node.js wraps its internal files as CommonJS:

```diff
-export {
-  wasmAPI as WebAssembly
-};
+module.exports = { WebAssembly: wasmAPI, moduleMap };
```

`moduleMap` is there for three functions that polywasm lacks and `pre_execution.js` adds: `WebAssembly.Module.imports()`, `exports()` and `customSections()`.

This shows the difference, which should be nothing else:

```sh
npm pack polywasm@0.2.0
shasum -a 256 polywasm-0.2.0.tgz
diff <(tar xzOf polywasm-0.2.0.tgz package/index.js) engine/additions/deps/polywasm/polywasm.js
```

## Moving to a newer version

1. Replace `polywasm.js`, change its export as above, and update this file. Look whether the license changed.
2. `loadWebAssemblyPolyfill()` in `pre_execution.js` reads the properties `na`, `la` and `ta`. polywasm's build shortens such names, so they may be others now. The function `parse` returns them.
3. Check that the file is plain ASCII. One other character doubles its size in the library.
4. Save with `tools/engine/save-changes.py`.
