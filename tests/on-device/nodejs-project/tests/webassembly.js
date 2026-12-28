// WebAssembly. On iOS a replacement written in JavaScript runs it.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const scratch = require('../lib/scratch.js');

// (func (export "add") (param i32 i32) (result i32) local.get 0 local.get 1 i32.add)
const add = Buffer.from('AGFzbQEAAAABBwFgAn9/AX8DAgEABwcBA2FkZAAACgkBBwAgACABags=', 'base64');

// (import "app" "log" (func (param i32)))
// (memory (export "memory") 1 3)
// (func (export "store") (param i32 i32)
//   local.get 0 local.get 1 i32.store   local.get 1 call 0)
const store = Buffer.from([
  0, 0x61, 0x73, 0x6d, 1, 0, 0, 0,
  1, 10, 2, 0x60, 1, 0x7f, 0, 0x60, 2, 0x7f, 0x7f, 0,
  2, 11, 1, 3, 0x61, 0x70, 0x70, 3, 0x6c, 0x6f, 0x67, 0, 0,
  3, 2, 1, 1,
  5, 4, 1, 1, 1, 3,
  7, 18, 2, 6, 0x6d, 0x65, 0x6d, 0x6f, 0x72, 0x79, 2, 0, 5, 0x73, 0x74, 0x6f, 0x72, 0x65, 0, 1,
  10, 15, 1, 13, 0, 0x20, 0, 0x20, 1, 0x36, 2, 0, 0x20, 1, 0x10, 0, 0x0b,
]);

module.exports = {
  async 'Compile and call'() {
    assert.ok(WebAssembly.validate(add));
    assert.ok(!WebAssembly.validate(Buffer.from('not wasm')));
    const { instance, module } = await WebAssembly.instantiate(add);
    assert.equal(instance.exports.add(2, 40), 42);
    assert.equal(instance.exports.add(0x7fffffff, 1), -0x80000000);
    assert.deepEqual(WebAssembly.Module.exports(module), [{ name: 'add', kind: 'function' }]);
    assert.equal(new WebAssembly.Instance(new WebAssembly.Module(add)).exports.add(1, 2), 3);
    await assert.rejects(WebAssembly.compile(Buffer.from('not wasm')), WebAssembly.CompileError);
  },

  async 'Memory and calls back to JavaScript'() {
    const seen = [];
    const { instance } = await WebAssembly.instantiate(store, { app: { log: (n) => seen.push(n) } });
    const { memory } = instance.exports;
    instance.exports.store(8, 1234);
    assert.deepEqual(seen, [1234]);
    assert.equal(new DataView(memory.buffer).getInt32(8, true), 1234);
    assert.equal(memory.grow(1), 1);
    assert.equal(memory.buffer.byteLength, 2 * 65536);
    assert.equal(new DataView(memory.buffer).getInt32(8, true), 1234);
    assert.throws(() => instance.exports.store(3 * 65536, 1), /bounds/);
    await assert.rejects(WebAssembly.instantiate(store, {}), TypeError);
  },

  async 'import of a .wasm file'() {
    const dir = scratch();
    fs.writeFileSync(path.join(dir, 'add.wasm'), add);
    assert.equal((await import(pathToFileURL(path.join(dir, 'add.wasm')))).add(2, 40), 42);
    fs.rmSync(dir, { recursive: true });
  },

  // (import "wasi_snapshot_preview1" "proc_exit" (func (param i32)))
  // (memory (export "memory") 1)
  // (func (export "_start") i32.const 7 call 0)
  async 'WASI'() {
    if (!`${WebAssembly.Memory}`.includes('native code')) return 'needs the real WebAssembly';
    const { WASI } = require('node:wasi');
    const name = (text) => [text.length, ...Buffer.from(text)];
    const section = (id, ...bytes) => [id, bytes.length, ...bytes];
    const program = new Uint8Array([
      0, 0x61, 0x73, 0x6d, 1, 0, 0, 0,
      ...section(1, 2, 0x60, 1, 0x7f, 0, 0x60, 0, 0),
      ...section(2, 1, ...name('wasi_snapshot_preview1'), ...name('proc_exit'), 0, 0),
      ...section(3, 1, 1),
      ...section(5, 1, 0, 1),
      ...section(7, 2, ...name('memory'), 2, 0, ...name('_start'), 0, 1),
      ...section(10, 1, 6, 0, 0x41, 7, 0x10, 0, 0x0b),
    ]);
    const wasi = new WASI({ version: 'preview1', returnOnExit: true });
    const { instance } = await WebAssembly.instantiate(program, wasi.getImportObject());
    assert.equal(wasi.start(instance), 7);
  },
};
