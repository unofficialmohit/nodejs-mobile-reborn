// Buffers, text, streams, compression, events, dates and small helpers.
'use strict';
const assert = require('node:assert/strict');
const { once, EventEmitter, on } = require('node:events');
const { Readable, Transform, Writable, PassThrough, finished } = require('node:stream');
const { pipeline } = require('node:stream/promises');
const util = require('node:util');
const zlib = require('node:zlib');

const text = 'The quick brown fox. Grüße, 你好 😀\n'.repeat(3000);

module.exports = {
  'Buffer turns text into bytes and back'() {
    const encoded = {
      utf8: '68c3a920f09f9880', utf16le: '6800e90020003dd800de',
    };
    for (const [encoding, hex] of Object.entries(encoded)) {
      assert.equal(Buffer.from('hé 😀', encoding).toString('hex'), hex);
      assert.equal(Buffer.from(hex, 'hex').toString(encoding), 'hé 😀');
    }
    assert.equal(Buffer.from('hé').toString('base64'), 'aMOp');
    assert.equal(Buffer.from('fb_-', 'base64url').toString('base64'), 'fb/+');
    assert.equal(Buffer.from('é', 'latin1').toString('hex'), 'e9');
    assert.equal(Buffer.byteLength('😀'), 4);
    assert.equal(atob(btoa('node')), 'node');
    assert.equal(Buffer.from('zz', 'hex').length, 0);
  },

  'Buffer reads and writes numbers'() {
    const buffer = Buffer.alloc(24);
    buffer.writeUInt32BE(0xdeadbeef, 0);
    buffer.writeInt16LE(-2, 4);
    buffer.writeDoubleBE(Math.PI, 8);
    buffer.writeBigInt64LE(-5n, 16);
    assert.equal(buffer.readUInt32BE(0), 0xdeadbeef);
    assert.equal(buffer.readUInt32LE(0), 0xefbeadde);
    assert.equal(buffer.readInt16LE(4), -2);
    assert.equal(buffer.readDoubleBE(8), Math.PI);
    assert.equal(buffer.readBigInt64LE(16), -5n);
    assert.throws(() => buffer.readUInt8(24), { code: 'ERR_OUT_OF_RANGE' });
  },

  'Buffer compares, joins and searches'() {
    const joined = Buffer.concat([Buffer.from('ab'), Buffer.from('cd')]);
    assert.ok(joined.equals(Buffer.from('abcd')));
    assert.equal(Buffer.compare(Buffer.from('a'), Buffer.from('b')), -1);
    assert.equal(joined.indexOf('cd'), 2);
    assert.equal(joined.subarray(1, 3).toString(), 'bc');
    joined.subarray(0, 1)[0] = 0x78;
    assert.equal(joined.toString(), 'xbcd');
    assert.deepEqual(joined.toJSON(), { type: 'Buffer', data: [120, 98, 99, 100] });
  },

  'Text that arrives in pieces'() {
    const { StringDecoder } = require('node:string_decoder');
    const bytes = Buffer.from('€😀');
    const decoder = new StringDecoder('utf8');
    const streaming = new TextDecoder();
    let [one, two] = ['', ''];
    for (const byte of bytes) {
      one += decoder.write(Buffer.from([byte]));
      two += streaming.decode(Uint8Array.of(byte), { stream: true });
    }
    assert.deepEqual([one + decoder.end(), two + streaming.decode()], ['€😀', '€😀']);
    assert.equal(new TextDecoder('latin1').decode(Uint8Array.of(0xe9)), 'é');
    assert.equal(new TextDecoder('utf-16le').decode(Uint8Array.of(0xe9, 0)), 'é');
    assert.throws(() => new TextDecoder('utf-8', { fatal: true }).decode(Uint8Array.of(0xff)),
                  TypeError);
    assert.deepEqual([...new TextEncoder().encode('é')], [0xc3, 0xa9]);
  },

  async 'Streams pass data on, slow down and end'() {
    const seen = [];
    const upper = new Transform({
      transform(chunk, encoding, done) { done(null, chunk.toString().toUpperCase()); },
    });
    const slow = new Writable({
      highWaterMark: 1,
      write(chunk, encoding, done) { seen.push(chunk.toString()); setImmediate(done); },
    });
    await pipeline(Readable.from(['a', 'b', 'c']), upper, slow);
    assert.deepEqual(seen, ['A', 'B', 'C']);
    assert.deepEqual(await Readable.from([1, 2, 3]).map((n) => n * 2).toArray(), [2, 4, 6]);
  },

  async 'An error in a stream reaches the end of the pipeline'() {
    const broken = new Transform({ transform(chunk, encoding, done) { done(new Error('broken')); } });
    const source = new PassThrough();
    source.write('x');
    await assert.rejects(pipeline(source, broken, new PassThrough()), { message: 'broken' });
    assert.ok(source.destroyed);
    const closed = util.promisify(finished)(new PassThrough().destroy());
    await assert.rejects(closed, { code: 'ERR_STREAM_PREMATURE_CLOSE' });
  },

  async 'Web streams'() {
    const source = new ReadableStream({
      start(controller) { controller.enqueue('a'); controller.enqueue('b'); controller.close(); },
    });
    const double = new TransformStream({
      transform(chunk, controller) { controller.enqueue(chunk + chunk); },
    });
    assert.deepEqual(await Array.fromAsync(source.pipeThrough(double)), ['aa', 'bb']);
    const zipped = new Blob([text]).stream().pipeThrough(new CompressionStream('gzip'));
    const back = await new Response(zipped.pipeThrough(new DecompressionStream('gzip'))).text();
    assert.equal(back, text);
  },

  async 'gzip, deflate, Brotli and Zstandard'() {
    for (const [pack, unpack] of [['gzip', 'gunzip'], ['deflate', 'inflate'],
                                  ['deflateRaw', 'inflateRaw'],
                                  ['brotliCompress', 'brotliDecompress'],
                                  ['zstdCompress', 'zstdDecompress']]) {
      const small = zlib[`${pack}Sync`](text);
      assert.ok(small.length < text.length / 20, `${pack} made ${small.length} bytes`);
      assert.equal(zlib[`${unpack}Sync`](small).toString(), text, unpack);
      const again = await util.promisify(zlib[unpack])(await util.promisify(zlib[pack])(text));
      assert.equal(again.toString(), text, `${unpack} with a callback`);
    }
    // Made by another program: `printf node | gzip -n`
    assert.equal(zlib.gunzipSync(Buffer.from('H4sIAAAAAAAAA8vLT0kFAEXof4UEAAAA', 'base64')).toString(),
                 'node');
    assert.equal(zlib.crc32('123456789'), 0xcbf43926);
    assert.throws(() => zlib.gunzipSync('not gzip'), { code: 'Z_DATA_ERROR' });
    const parts = [];
    await pipeline(Readable.from([text]), zlib.createGzip(), zlib.createGunzip(),
                   async (source) => { for await (const part of source) parts.push(part); });
    assert.equal(Buffer.concat(parts).toString(), text);
  },

  async 'EventEmitter'() {
    const emitter = new EventEmitter();
    const seen = [];
    emitter.on('x', (value) => seen.push(value));
    emitter.once('x', (value) => seen.push(`once ${value}`));
    assert.equal(emitter.emit('x', 1), true);
    emitter.emit('x', 2);
    assert.deepEqual(seen, [1, 'once 1', 2]);
    assert.equal(emitter.emit('nobody listens'), false);
    assert.throws(() => emitter.emit('error', new Error('unhandled')), { message: 'unhandled' });
    setImmediate(() => emitter.emit('later', 'a', 'b'));
    assert.deepEqual(await once(emitter, 'later'), ['a', 'b']);
    setImmediate(() => { emitter.emit('many', 1); emitter.emit('many', 2); });
    for await (const [value] of on(emitter, 'many')) if (value === 2) break;
  },

  'URL and query strings'() {
    const url = new URL('../b?q=ü&q=2#top', 'https://user:pw@example.com:8080/a/x/y');
    assert.equal(url.href, 'https://user:pw@example.com:8080/a/b?q=%C3%BC&q=2#top');
    assert.deepEqual([url.host, url.pathname, url.hash], ['example.com:8080', '/a/b', '#top']);
    assert.deepEqual(url.searchParams.getAll('q'), ['ü', '2']);
    url.searchParams.append('a b', '&');
    assert.equal(url.search, '?q=%C3%BC&q=2&a+b=%26');
    assert.equal(new URL('https://münchen.example').hostname, 'xn--mnchen-3ya.example');
    assert.equal(URL.canParse('no url'), false);
    assert.equal(new URLPattern({ pathname: '/users/:id' })
      .exec('https://example.com/users/7').pathname.groups.id, '7');
    assert.deepEqual({ ...require('node:querystring').parse('a=1&b=2&a=3') }, { a: ['1', '3'], b: '2' });
  },

  async 'Helpers in util'() {
    const failing = (value, callback) => callback(value ? null : new Error('no'), value);
    assert.equal(await util.promisify(failing)(5), 5);
    await assert.rejects(util.promisify(failing)(0), { message: 'no' });
    assert.equal(util.inspect({ a: { b: { c: { d: 1 } } } }), '{ a: { b: { c: [Object] } } }');
    assert.equal(util.format('%s %i %j', 'a', '12px', { b: 1 }), 'a 12 {"b":1}');
    assert.ok(util.isDeepStrictEqual({ a: [1] }, { a: [1] }));
    assert.ok(util.types.isPromise(Promise.resolve()));
    const { values, positionals } = util.parseArgs({
      args: ['--name=x', '-v', 'file'], allowPositionals: true,
      options: { name: { type: 'string' }, verbose: { type: 'boolean', short: 'v' } },
    });
    assert.deepEqual([{ ...values }, positionals], [{ name: 'x', verbose: true }, ['file']]);
    assert.equal(util.stripVTControlCharacters(util.styleText('red', 'x', { validateStream: false })),
                 'x');
  },

  'assert finds differences'() {
    assert.throws(() => assert.deepStrictEqual({ a: 1 }, { a: '1' }), assert.AssertionError);
    assert.throws(() => assert.equal(1, 2), { code: 'ERR_ASSERTION', actual: 1, expected: 2 });
  },

  async 'AsyncLocalStorage keeps its value across callbacks'() {
    const { AsyncLocalStorage } = require('node:async_hooks');
    const storage = new AsyncLocalStorage();
    const seen = await Promise.all(['a', 'b'].map((id) => storage.run(id, async () => {
      await new Promise((resolve) => setTimeout(resolve, 2));
      return new Promise((resolve) => setImmediate(() => resolve(storage.getStore())));
    })));
    assert.deepEqual(seen, ['a', 'b']);
    assert.equal(storage.getStore(), undefined);
  },

  async 'readline'() {
    const lines = [];
    const input = Readable.from(['one\ntw', 'o\r\nthree']);
    for await (const line of require('node:readline').createInterface({ input })) lines.push(line);
    assert.deepEqual(lines, ['one', 'two', 'three']);
  },

  'vm runs code in a context of its own'() {
    const vm = require('node:vm');
    const context = vm.createContext({ x: 2 });
    assert.equal(vm.runInContext('var y = x * 21; y', context), 42);
    assert.equal(context.y, 42);
    assert.equal(typeof y, 'undefined');
    assert.throws(() => vm.runInNewContext('for (;;);', {}, { timeout: 50 }),
                  { code: 'ERR_SCRIPT_EXECUTION_TIMEOUT' });
  },

  'v8.serialize'() {
    const v8 = require('node:v8');
    const value = { list: [1, 2n, 'é'], map: new Map([['k', new Date(5)]]) };
    assert.deepEqual(v8.deserialize(v8.serialize(value)), value);
    assert.ok(v8.getHeapStatistics().heap_size_limit > 50_000_000);
  },

  'Dates'() {
    const date = new Date(Date.UTC(2026, 1, 28, 12, 30));
    assert.equal(date.toISOString(), '2026-02-28T12:30:00.000Z');
    assert.equal(Date.parse('2026-02-28T12:30:00+05:30'), date.getTime() - 5.5 * 3_600_000);
    assert.equal(new Date(2026, 0, 31, 9).getHours(), 9);
    assert.ok(Date.now() > Date.UTC(2026, 0, 1), 'the clock of the phone is wrong');
  },

  'Temporal'() {
    assert.equal(Temporal.PlainDate.from('2028-02-28').add({ days: 2 }).toString(), '2028-03-01');
    const start = Temporal.ZonedDateTime.from('2026-03-29T01:30[Europe/Berlin]');
    assert.equal(start.add({ hours: 1 }).toString(), '2026-03-29T03:30:00+02:00[Europe/Berlin]');
    assert.equal(Temporal.Duration.from({ minutes: 90 }).round({ largestUnit: 'hours' }).toString(),
                 'PT1H30M');
  },

  'Intl in English, with all time zones'() {
    assert.equal(new Intl.NumberFormat('en-US').format(1234567.891), '1,234,567.891');
    assert.equal(new Intl.NumberFormat('en-US', { style: 'currency', currency: 'EUR' }).format(5),
                 '€5.00');
    const clock = (timeZone) => new Date(Date.UTC(2026, 6, 1, 12))
      .toLocaleTimeString('en-US', { timeZone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
    assert.deepEqual(['UTC', 'Asia/Kolkata', 'America/New_York', 'Europe/London'].map(clock),
                     ['12:00', '17:30', '08:00', '13:00']);
    assert.equal(new Date(0).toLocaleDateString('en-US', { timeZone: 'UTC', dateStyle: 'full' }),
                 'Thursday, January 1, 1970');
    assert.equal(new Intl.PluralRules('en', { type: 'ordinal' }).select(2), 'two');
    assert.equal(new Intl.ListFormat('en').format(['a', 'b', 'c']), 'a, b, and c');
    assert.equal(new Intl.RelativeTimeFormat('en').format(-3, 'day'), '3 days ago');
    assert.deepEqual(['b', 'ä', 'a'].sort(new Intl.Collator('en').compare), ['a', 'ä', 'b']);
  },

  // The library brings the languages in engine/additions/tools/mobile/languages.txt.
  'Intl in other languages and regions'() {
    const months = {
      ar: 'مارس', bn: 'মার্চ', de: 'März', en: 'March', es: 'marzo', fr: 'mars', hi: 'मार्च',
      id: 'Maret', it: 'marzo', ja: '3月', ko: '3월', pt: 'março', ru: 'март', tr: 'Mart',
      ur: 'مارچ', zh: '三月',
    };
    for (const [language, month] of Object.entries(months)) {
      assert.equal(new Date(2026, 2, 1).toLocaleDateString(language, { month: 'long' }), month);
    }
    const date = (locale) => new Date(2026, 1, 3).toLocaleDateString(locale);
    assert.deepEqual([date('en-US'), date('en-GB'), date('de')], ['2/3/2026', '03/02/2026', '3.2.2026']);
    assert.equal((1234567.5).toLocaleString('en-IN'), '12,34,567.5');
    assert.equal((1234567.5).toLocaleString('de'), '1.234.567,5');
    assert.equal(new Intl.DateTimeFormat('zh-TW').resolvedOptions().locale, 'zh-TW');
    assert.deepEqual(['z', 'ö', 'o'].sort(new Intl.Collator('tr').compare), ['o', 'ö', 'z']);
  },

  'Intl knows the names of countries and languages'() {
    const name = (language, type, code) => new Intl.DisplayNames(language, { type }).of(code);
    assert.equal(name('en', 'region', 'IN'), 'India');
    assert.equal(name('en', 'language', 'pt-BR'), 'Brazilian Portuguese');
    assert.equal(name('en', 'script', 'Deva'), 'Devanagari');
    assert.equal(name('en', 'currency', 'EUR'), 'Euro');
    const germany = {
      ar: 'ألمانيا', bn: 'জার্মানি', de: 'Deutschland', en: 'Germany', es: 'Alemania', fr: 'Allemagne',
      hi: 'जर्मनी', id: 'Jerman', it: 'Germania', ja: 'ドイツ', ko: '독일', pt: 'Alemanha',
      ru: 'Германия', tr: 'Almanya', ur: 'جرمنی', zh: '德国',
    };
    for (const [language, country] of Object.entries(germany)) {
      assert.equal(name(language, 'region', 'DE'), country);
    }
  },

  // Without its rules this does not fail, it ends the process.
  'Intl.Segmenter splits text of any language'() {
    const split = (granularity, value) =>
      [...new Intl.Segmenter('en', { granularity }).segment(value)].map(({ segment }) => segment);
    assert.deepEqual(split('grapheme', 'a👨‍👩‍👧é'), ['a', '👨‍👩‍👧', 'é']);
    assert.deepEqual(split('word', 'Hi, you'), ['Hi', ',', ' ', 'you']);
    assert.deepEqual(split('word', 'สวัสดีครับ'), ['สวัสดี', 'ครับ']);
    assert.deepEqual(split('sentence', 'One. Two!'), ['One. ', 'Two!']);
  },

  'Upper case, lower case and accents'() {
    assert.equal('straße ÉCOLE'.toUpperCase(), 'STRASSE ÉCOLE');
    assert.equal('İ'.toLocaleLowerCase('tr'), 'i');
    assert.equal('é'.normalize('NFD').length, 2);
    assert.equal('e\u0301'.normalize('NFC'), 'é');
    assert.ok('a'.localeCompare('b') < 0);
  },

  'Domain names and encodings that need the language data'() {
    const url = require('node:url');
    assert.equal(new URL('https://münchen.example/ä').href, 'https://xn--mnchen-3ya.example/%C3%A4');
    assert.equal(url.domainToASCII('español.com'), 'xn--espaol-zwa.com');
    assert.equal(url.domainToUnicode('xn--fiq228c.com'), '中文.com');
    const { transcode, isUtf8, isAscii } = require('node:buffer');
    assert.equal(transcode(Buffer.from('é€'), 'utf8', 'latin1').toString('latin1'), 'é?');
    assert.equal(transcode(Buffer.from('é'), 'utf8', 'utf16le').toString('utf16le'), 'é');
    assert.deepEqual([isUtf8(Buffer.from([0xc3])), isAscii(Buffer.from('a'))], [false, true]);
    assert.equal(new TextDecoder('utf-16be').decode(new Uint8Array([0, 104, 0, 105])), 'hi');
  },

  'diagnostics_channel'() {
    const diagnostics = require('node:diagnostics_channel');
    const got = [];
    const listen = (message, name) => got.push([name, message]);
    diagnostics.subscribe('test:one', listen);
    diagnostics.channel('test:one').publish({ a: 1 });
    diagnostics.unsubscribe('test:one', listen);
    diagnostics.channel('test:one').publish({ a: 2 });
    assert.deepEqual(got, [['test:one', { a: 1 }]]);
  },

  async 'A console that runs what it is given'() {
    const input = new PassThrough();
    const output = new PassThrough();
    const server = require('node:repl').start({ prompt: '', input, output, terminal: false });
    server.context.six = 6;
    input.write('const seven = 7\nsix * seven\n');
    let answer = '';
    for await (const part of output) {
      answer += part;
      if (answer.includes('42')) break;
    }
    server.close();
    assert.equal(answer, 'undefined\n42\n');
  },
};
