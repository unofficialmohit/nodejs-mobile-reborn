// What Node.js knows about the device, measuring, debugging and other programs.
'use strict';
const assert = require('node:assert/strict');
const os = require('node:os');
const { promisify } = require('node:util');

module.exports = {
  'Information about the device'() {
    assert.equal(os.EOL, '\n');
    assert.equal(os.platform(), process.platform);
    assert.equal(os.arch(), process.arch);
    for (const name of ['hostname', 'release', 'type', 'version', 'machine', 'homedir', 'tmpdir']) {
      assert.ok(typeof os[name]() === 'string' && os[name]() !== '', `os.${name}() is empty`);
    }
    assert.ok(os.totalmem() > 100_000_000);
    assert.ok(os.freemem() > 0);
    assert.ok(os.uptime() > 0);
    assert.equal(os.loadavg().length, 3);
  },

  // Packages start one worker for each. Android hides what the list is made from.
  'Number of processors'() {
    assert.ok(os.availableParallelism() > 0);
    assert.ok(os.cpus().length > 0);
    assert.equal(typeof os.cpus()[0].times.user, 'number');
    assert.ok(navigator.hardwareConcurrency > 0);
  },

  'Network addresses and the user'() {
    for (const addresses of Object.values(os.networkInterfaces())) {
      for (const { address, family } of addresses) {
        assert.equal(require('node:net').isIP(address), family === 'IPv4' ? 4 : 6);
      }
    }
    assert.equal(typeof process.getgid(), 'number');
    // The iOS simulator does not know the user of the Mac, and os.userInfo() throws.
    if (!process.env.SIMULATOR_ROOT) assert.equal(os.userInfo().uid, process.getuid());
  },

  async 'Measuring time'() {
    const { performance, PerformanceObserver, monitorEventLoopDelay } = require('node:perf_hooks');
    const seen = new Promise((resolve) => {
      new PerformanceObserver((list, observer) => {
        observer.disconnect();
        resolve(list.getEntries()[0]);
      }).observe({ entryTypes: ['measure'] });
    });
    performance.mark('begin');
    await new Promise((resolve) => setTimeout(resolve, 10));
    performance.measure('wait', 'begin');
    const entry = await seen;
    assert.equal(entry.name, 'wait');
    assert.ok(entry.duration >= 9 && entry.duration < 30_000);
    assert.ok(Math.abs(performance.timeOrigin + performance.now() - Date.now()) < 5000);
    const delay = monitorEventLoopDelay({ resolution: 1 });
    delay.enable();
    await new Promise((resolve) => setTimeout(resolve, 30));
    delay.disable();
    assert.ok(delay.count > 0);
  },

  'The debugger answers'() {
    const session = new (require('node:inspector').Session)();
    session.connect();
    let value;
    session.post('Runtime.evaluate', { expression: '6 * 7' }, (error, answer) => {
      value = error ?? answer.result.value;
    });
    session.disconnect();
    assert.equal(value, 42);
  },

  async 'Starting another program'() {
    if (process.platform === 'ios') return 'iOS does not allow it';
    const { execFile, execFileSync, spawn } = require('node:child_process');
    const { stdout } = await promisify(execFile)('sh', ['-c', 'echo "$WORD"; echo bad >&2'],
                                                 { env: { ...process.env, WORD: 'héllo' } });
    assert.equal(stdout, 'héllo\n');
    assert.throws(() => execFileSync('sh', ['-c', 'exit 3'], { stdio: 'pipe' }), { status: 3 });
    const cat = spawn('cat');
    cat.stdin.end('through a pipe');
    assert.equal(await require('node:stream/consumers').text(cat.stdout), 'through a pipe');
    const [error] = await require('node:events').once(spawn('no-such-program'), 'error');
    // Android may not look into every folder where programs can be.
    assert.match(error.code, /^(ENOENT|EACCES)$/);
  },

  'A report about the process'() {
    const report = process.report.getReport();
    assert.equal(report.header.nodejsVersion, process.version);
    assert.equal(report.header.processId, process.pid);
    assert.ok(report.javascriptStack.stack.length > 0);
    assert.ok(report.libuv.length > 0);
  },

  async 'Recording speed and memory'() {
    const { performance: timing, PerformanceObserver, monitorEventLoopDelay } = require('node:perf_hooks');
    const entry = new Promise((resolve) => {
      const observer = new PerformanceObserver((list) => {
        observer.disconnect();
        resolve(list.getEntriesByName('test')[0]);
      });
      observer.observe({ entryTypes: ['measure'] });
    });
    timing.mark('before');
    timing.measure('test', 'before');
    assert.ok((await entry).duration >= 0);

    const delay = monitorEventLoopDelay({ resolution: 10 });
    delay.enable();
    await promisify(setTimeout)(100);
    delay.disable();
    assert.ok(delay.max > 0);

    const { Session } = require('node:inspector/promises');
    const session = new Session();
    session.connect();
    await session.post('Profiler.enable');
    await session.post('Profiler.start');
    for (let n = 0; n < 1e6; n++) Math.sqrt(n);
    assert.ok((await session.post('Profiler.stop')).profile.nodes.length > 0);
    session.disconnect();

    // Of a worker, because Node.js can crash when fs.openAsBlob was used in the same thread before.
    const { Worker } = require('node:worker_threads');
    const worker = new Worker('setInterval(() => {}, 1000)', { eval: true });
    await require('node:events').once(worker, 'online');
    const memory = await require('node:stream/consumers').json(await worker.getHeapSnapshot());
    assert.ok(memory.snapshot.node_count > 1000);
    await worker.terminate();
  },

  async 'The test tools of Node.js'() {
    const { mock } = require('node:test');
    const target = { add: (a, b) => a + b };
    const spy = mock.method(target, 'add', () => 'replaced');
    assert.equal(target.add(1, 2), 'replaced');
    assert.deepEqual(spy.mock.calls[0].arguments, [1, 2]);
    mock.restoreAll();
    assert.equal(target.add(1, 2), 3);
    mock.timers.enable({ apis: ['setTimeout'] });
    let fired = false;
    setTimeout(() => { fired = true; }, 1e6);
    mock.timers.tick(1e6);
    mock.timers.reset();
    assert.equal(fired, true);
  },
};
