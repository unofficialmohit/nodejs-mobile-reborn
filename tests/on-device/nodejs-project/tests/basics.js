// The language, timers, errors, the process and the global functions.
'use strict';
const assert = require('node:assert/strict');
const { setTimeout: sleep } = require('node:timers/promises');

module.exports = {
  'Node.js says what it is'() {
    assert.match(process.version, /^v\d+\.\d+\.\d+$/);
    assert.equal(process.release.name, 'node');
    for (const part of ['v8', 'uv', 'openssl', 'zlib', 'modules', 'napi', 'icu', 'sqlite']) {
      assert.ok(process.versions[part], `process.versions.${part} is missing`);
    }
  },

  'Every built-in module loads'() {
    const failed = [];
    const { builtinModules } = require('node:module');
    // The names with a "_" are old and only there for old packages.
    for (const name of builtinModules.filter((name) => !name.startsWith('_'))) {
      try {
        require(name);
      } catch (error) {
        failed.push(`${name}: ${error.message}`);
      }
    }
    assert.deepEqual(failed, []);
    for (const name of ['fs', 'http', 'crypto', 'worker_threads', 'node:sqlite']) {
      assert.ok(builtinModules.includes(name), `there is no ${name}`);
    }
  },

  'Global functions and classes exist'() {
    const names = `AbortController AbortSignal Atomics Blob BroadcastChannel Buffer
      CompressionStream CryptoKey CustomEvent DOMException DecompressionStream Event EventTarget
      File FinalizationRegistry FormData Headers Intl MessageChannel PerformanceObserver
      ReadableStream Request Response SharedArrayBuffer Temporal TextDecoder TextDecoderStream
      TextEncoder TransformStream URL URLPattern URLSearchParams WeakRef WebAssembly WebSocket
      WritableStream atob btoa clearImmediate clearInterval clearTimeout console crypto fetch
      navigator performance process queueMicrotask setImmediate setInterval setTimeout
      structuredClone`.split(/\s+/);
    assert.deepEqual(names.filter((name) => globalThis[name] === undefined), []);
  },

  'Classes, private fields, generators and destructuring'() {
    class Counter {
      static made = 0;
      #value = 0;
      constructor() { Counter.made++; }
      get value() { return this.#value; }
      add(n = 1) { this.#value += n; return this; }
      * [Symbol.iterator]() { for (let i = 1; i <= this.#value; i++) yield i; }
    }
    const counter = new Counter().add().add(2);
    const [first, ...rest] = counter;
    assert.deepEqual([first, rest, Counter.made], [1, [2, 3], 1]);
    const { a: { b = 5 } = {}, ...others } = { c: 1, d: 2 };
    assert.deepEqual([b, others], [5, { c: 1, d: 2 }]);
    assert.equal(undefined?.x ?? 'none', 'none');
    assert.equal(2n ** 64n, 18446744073709551616n);
  },

  'Newer array, set, map and iterator methods'() {
    assert.deepEqual([3, 1, 2].toSorted(), [1, 2, 3]);
    assert.equal([1, 2, 3].findLast((n) => n < 3), 2);
    assert.deepEqual({ ...Object.groupBy([1, 2, 3], (n) => (n % 2 ? 'odd' : 'even')) },
                     { odd: [1, 3], even: [2] });
    assert.deepEqual([...new Set([1, 2, 3]).intersection(new Set([2, 3, 4]))], [2, 3]);
    assert.deepEqual([1, 2, 3, 4].values().filter((n) => n % 2 === 0).map((n) => n * 10).toArray(),
                     [20, 40]);
  },

  'Regular expressions'() {
    assert.deepEqual({ .../(?<year>\d{4})-(?<month>\d\d)/.exec('on 2026-12-28').groups },
                     { year: '2026', month: '12' });
    assert.equal('price: $42'.match(/(?<=\$)\d+/)[0], '42');
    assert.deepEqual('Zoë, Łukasz & 太郎'.match(/\p{Letter}+/gu), ['Zoë', 'Łukasz', '太郎']);
    assert.equal('a-b-c'.replaceAll('-', '+'), 'a+b+c');
  },

  'eval and new Function'() {
    assert.equal(eval('6 * 7'), 42);
    assert.equal(new Function('a', 'b', 'return a * b')(6, 7), 42);
  },

  'async, await and promises'() {
    const later = (value) => new Promise((resolve) => setImmediate(resolve, value));
    return (async () => {
      assert.deepEqual(await Promise.all([later(1), 2, later(3)]), [1, 2, 3]);
      assert.equal(await Promise.race([sleep(1000, 'slow', { ref: false }), later('fast')]), 'fast');
      assert.equal(await Promise.any([Promise.reject(new Error('no')), later('yes')]), 'yes');
      const settled = await Promise.allSettled([later('ok'), Promise.reject(new Error('no'))]);
      assert.deepEqual(settled.map(({ status }) => status), ['fulfilled', 'rejected']);
      const seen = [];
      for await (const n of (async function* () { yield later(1); yield 2; })()) seen.push(n);
      assert.deepEqual(seen, [1, 2]);
    })();
  },

  async 'Callbacks run in the right order'() {
    const order = [];
    await new Promise((resolve) => setImmediate(() => {
      setImmediate(() => order.push('setImmediate'));
      setImmediate(resolve);
      Promise.resolve().then(() => order.push('promise'));
      process.nextTick(() => order.push('nextTick'));
      queueMicrotask(() => order.push('queueMicrotask'));
      order.push('now');
    }));
    assert.deepEqual(order, ['now', 'nextTick', 'promise', 'queueMicrotask', 'setImmediate']);
  },

  async 'Timers fire, in order, and can be cancelled'() {
    const fired = [];
    const cancelled = setTimeout(() => fired.push('cancelled'), 5);
    clearTimeout(cancelled);
    setTimeout(() => fired.push('second'), 60);
    setTimeout((name) => fired.push(name), 1, 'first');
    const began = performance.now();
    await sleep(150);
    // A timer may be a fraction of a millisecond early.
    assert.ok(performance.now() - began >= 149);
    assert.deepEqual(fired, ['first', 'second']);

    let count = 0;
    await new Promise((resolve) => {
      const interval = setInterval(() => {
        if (++count === 3) resolve(clearInterval(interval));
      }, 2);
    });
    await sleep(20);
    assert.equal(count, 3);
    await assert.rejects(sleep(1000, null, { signal: AbortSignal.abort() }), { name: 'AbortError' });
  },

  'Errors keep their stack, cause and type'() {
    const cause = new TypeError('inner');
    const error = new Error('outer', { cause });
    assert.equal(error.cause, cause);
    assert.match(error.stack, /^Error: outer\n +at .*basics\.js:\d+:\d+/);
    assert.throws(() => null.x, { name: 'TypeError', message: /Cannot read properties of null/ });
    assert.throws(() => JSON.parse('{'), SyntaxError);
    assert.throws(() => missing, ReferenceError);
    assert.equal(new AggregateError([error, cause]).errors.length, 2);
  },

  async 'A rejected promise that nobody handles is reported'() {
    const reported = new Promise((resolve) => process.once('unhandledRejection', resolve));
    Promise.reject(new Error('on purpose'));
    assert.equal((await reported).message, 'on purpose');
  },

  // V8 has to know how much stack the thread has. If it expects too much, the
  // app dies here.
  'Endless recursion is an error and not a crash'() {
    const endless = (n) => 1 + endless(n + 1);
    assert.throws(() => endless(0), RangeError);
    const nested = [];
    nested.push(nested);
    assert.throws(() => JSON.stringify(nested), TypeError);
    assert.throws(() => 'x'.replace(/x/, function again() { return 'x'.replace(/x/, again); }),
                  RangeError);
  },

  'Large amounts of memory can be used and given back'() {
    for (let i = 0; i < 8; i++) {
      const block = Buffer.alloc(32 * 1024 * 1024, i + 1);
      assert.equal(block.at(-1), i + 1);
    }
    let objects = Array.from({ length: 300_000 }, (_, i) => ({ i, text: `number ${i}` }));
    assert.equal(objects.at(-1).text, 'number 299999');
    objects = null;
  },

  'Information about the process'() {
    assert.ok(process.pid > 0);
    assert.ok(process.argv.length >= 2);
    assert.equal(typeof process.execPath, 'string');
    assert.ok(process.uptime() > 0);
    assert.ok(process.memoryUsage().rss > 1_000_000);
    assert.ok(process.memoryUsage().heapUsed > 1_000_000);
    assert.ok(process.memoryUsage.rss() > 1_000_000);
    assert.ok(process.cpuUsage().user > 0);
    assert.ok(process.resourceUsage().maxRSS > 0);
    const before = process.hrtime.bigint();
    assert.ok(process.hrtime.bigint() >= before);
  },

  'The working directory can be changed'() {
    const fs = require('node:fs');
    const before = process.cwd();
    const dir = fs.realpathSync(require('../lib/scratch.js')());
    try {
      process.chdir(dir);
      assert.equal(process.cwd(), dir);
      fs.writeFileSync('relative.txt', 'here');
      assert.deepEqual(fs.readdirSync(dir), ['relative.txt']);
    } finally {
      process.chdir(before);
      fs.rmSync(dir, { recursive: true });
    }
    assert.equal(process.cwd(), before);
  },

  'Environment variables can be set, read and removed'() {
    const name = 'NODE_TEST_VARIABLE';
    assert.equal(process.env[name], undefined);
    process.env[name] = 'grüße';
    assert.equal(process.env[name], 'grüße');
    assert.ok(name in process.env && Object.keys(process.env).includes(name));
    assert.equal({ ...process.env }[name], 'grüße');
    delete process.env[name];
    assert.ok(!(name in process.env));
  },

  'console formats what it prints'() {
    const { PassThrough } = require('node:stream');
    const stdout = new PassThrough({ encoding: 'utf8' });
    const stderr = new PassThrough({ encoding: 'utf8' });
    const output = new console.Console({ stdout, stderr });
    output.log('%s is %d', 'x', 42, { a: [1, 'b'] });
    output.group();
    output.log(new Map([['k', 1n]]));
    output.error('bad');
    assert.equal(stdout.read(), "x is 42 { a: [ 1, 'b' ] }\n  Map(1) { 'k' => 1n }\n");
    assert.equal(stderr.read(), '  bad\n');
    console.log('console.log works, with text of any language: héllo, 你好, 😀');
    console.error('console.error works');
  },

  'structuredClone'() {
    const value = { date: new Date(0), map: new Map([[1, new Set([2])]]), bytes: new Uint8Array(3) };
    value.self = value;
    const copy = structuredClone(value);
    assert.notEqual(copy, value);
    assert.equal(copy.self, copy);
    assert.deepEqual(copy.map, value.map);
    assert.equal(copy.date.getTime(), 0);
    const buffer = new ArrayBuffer(8);
    assert.equal(structuredClone(buffer, { transfer: [buffer] }).byteLength, 8);
    assert.equal(buffer.byteLength, 0);
  },

  async 'AbortController, events and Blob'() {
    const controller = new AbortController();
    const reasons = [];
    AbortSignal.any([controller.signal, new AbortController().signal])
      .addEventListener('abort', (event) => reasons.push(event.target.reason));
    controller.abort('enough');
    assert.deepEqual(reasons, ['enough']);

    const target = new EventTarget();
    let detail;
    target.addEventListener('note', (event) => { detail = event.detail; }, { once: true });
    target.dispatchEvent(new CustomEvent('note', { detail: 7 }));
    assert.equal(detail, 7);

    const file = new File(['héllo ', new Uint8Array([119, 111])], 'a.txt', { type: 'text/plain' });
    assert.deepEqual([file.name, file.size, file.type], ['a.txt', 9, 'text/plain']);
    assert.equal(await file.text(), 'héllo wo');
    assert.equal(await file.slice(0, 1).text(), 'h');
  },

  'Proxy, Reflect, weak references and typed arrays'() {
    const seen = [];
    const spy = new Proxy({ a: 1 }, {
      get(target, key, receiver) { seen.push(key); return Reflect.get(target, key, receiver); },
    });
    assert.equal(spy.a, 1);
    assert.deepEqual(seen, ['a']);
    const key = {};
    assert.equal(new WeakMap([[key, 'value']]).get(key), 'value');
    assert.equal(new WeakRef(key).deref(), key);
    for (const Type of [Int8Array, Uint8ClampedArray, Int16Array, Uint32Array, Float16Array,
                        Float32Array, Float64Array]) {
      assert.deepEqual([...new Type([1, 2]).map((n) => n * 2)], [2, 4], Type.name);
    }
    assert.equal(new BigUint64Array([2n ** 64n - 1n])[0], 18446744073709551615n);
    assert.equal(decodeURIComponent(encodeURIComponent('ü/ &')), 'ü/ &');
  },

  'Resources are closed at the end of a block'() {
    const closed = [];
    {
      using first = { [Symbol.dispose]: () => closed.push('first') };
      using second = { [Symbol.dispose]: () => closed.push('second') };
      assert.ok(first && second);
    }
    assert.deepEqual(closed, ['second', 'first']);
  },

  async 'Warnings can be received'() {
    const warning = require('node:events').once(process, 'warning');
    process.emitWarning('only a test', { type: 'TestWarning', code: 'TEST_1' });
    const [{ name, message, code }] = await warning;
    assert.deepEqual([name, message, code], ['TestWarning', 'only a test', 'TEST_1']);
  },
};
